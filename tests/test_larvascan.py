from base64 import b64encode
from datetime import date, time
from hashlib import sha256
from io import BytesIO
import json
from time import time as now
from types import SimpleNamespace
from uuid import uuid4

import pytest
from PIL import Image

from app import create_app
from app.extensions import db
from app.models import Equipe, LarvascanExemploTreino, OrdemServico, OsAnaliseLarvascan, Prefeitura, Solicitacao, Usuario
from app.modules.larvascan.routes import MODEL_FILES, VERSIONS
from app.modules.larvascan import openai_vision, routes as larvascan_routes
from config import Config


@pytest.fixture()
def application(monkeypatch):
    monkeypatch.setattr(Config, "SQLALCHEMY_DATABASE_URI", "sqlite:///:memory:")
    monkeypatch.setattr(Config, "SECRET_KEY", "larvascan-isolated-validation-secret")
    monkeypatch.setattr(Config, "AUDIT_SKYBOX_ENABLED", False)
    monkeypatch.setenv("FLASK_DEBUG", "1")
    app = create_app()
    app.config.update(TESTING=True, CSRF_PROTECTION_ENABLED=True)
    with app.app_context():
        db.create_all()
        db.session.add_all([Prefeitura(id=10, nome="Cidade A", slug="cidade-a"),
                            Prefeitura(id=11, nome="Cidade B", slug="cidade-b")])
        db.session.flush()
        db.session.add_all([
            Usuario(id=101, login="uvis-a", nome_uvis="UVIS A", tipo_usuario="uvis", senha_hash="hash", prefeitura_id=10),
            Usuario(id=102, login="uvis-b", nome_uvis="UVIS B", tipo_usuario="uvis", senha_hash="hash", prefeitura_id=11),
            Equipe(id=103, nome_equipe="Equipe A", prefeitura_id=10, ativa=True),
            Usuario(id=106, login="dev-teste", nome_uvis="Dev Teste", tipo_usuario="dev", senha_hash="hash"),
            Usuario(id=107, login="admin-teste", nome_uvis="Admin Teste", tipo_usuario="admin", senha_hash="hash"),
        ])
        db.session.flush()
        db.session.add(Solicitacao(id=104, prefeitura_id=10, usuario_id=101, equipe_id=103,
                                   data_agendamento=date(2026, 11, 24), hora_agendamento=time(9, 0),
                                   foco="Piscina", status="CONCLUÍDO", cep="05335120", logradouro="Rua Teste",
                                   bairro="Bairro Teste", cidade="Cidade A", uf="SP"))
        db.session.flush()
        db.session.add(OrdemServico(id=105, solicitacao_id=104, equipe_id=103,
                                   video="webdav://os/104/trecho.mp4", imagem_principal="webdav://os/104/foto.jpg"))
        db.session.commit()
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


def _browser(app, user_id):
    client = app.test_client()
    with client.session_transaction() as session:
        session["_user_id"] = str(user_id)
        session["_fresh"] = True
        session["_ija_csrf"] = "larvascan-test-csrf"
        instant = now()
        session["_ija_security"] = {"created_at": instant, "last_activity": instant,
                                    "csrf": "session-test-csrf", "login_endpoint": "auth.login"}
    return client


def _data():
    return {"id": str(uuid4()), "fonte": "video", "referencia": sha256(b"webdav://os/104/trecho.mp4").hexdigest(),
            "tempo_ms": 1500, "modelos": VERSIONS, "busca_larvas": False,
            "marcacoes": [{"classe": "agua_visivel", "caixa": [.2, .3, .4, .3], "confianca": .85, "movimento": False}]}


BASE = "/relatorios-coleta-imagens"
CENTRAL = "/larvascan"
PAGE = BASE + "/os/104/larvascan"
SAVE = PAGE + "/marcacoes"
REVIEW_OS = PAGE + "/treino/revisoes"
REVIEW_LOCAL = CENTRAL + "/treino/revisoes"
CSRF = {"X-CSRFToken": "larvascan-test-csrf"}


def test_only_dev_can_open_larvascan_and_its_models(application):
    anon = application.test_client()
    model = BASE + "/larvascan/recursos/" + sorted(MODEL_FILES)[0]
    status = BASE + "/larvascan/modelos"
    assert anon.get(PAGE).status_code == 302
    assert anon.get(CENTRAL).status_code == 302
    assert anon.get(model).status_code == 302
    assert anon.post(REVIEW_LOCAL).status_code == 302
    for user_id in (101, 102, 107):
        other = _browser(application, user_id)
        report = other.get(BASE)
        assert report.status_code == 200 and b"Analisar com IA" not in report.data
        assert b"Central LarvaScan" not in report.data
        assert other.get(CENTRAL).status_code == 403
        assert other.get(PAGE).status_code == 403
        assert other.get(status).status_code == 403
        assert other.head(model).status_code == 403
        assert other.post(SAVE, json=_data(), headers=CSRF).status_code == 403
        assert other.post(REVIEW_LOCAL, json={}, headers=CSRF).status_code == 403
        assert other.post(REVIEW_OS, json={}, headers=CSRF).status_code == 403

    dev = _browser(application, 106)
    page = dev.get(PAGE)
    assert page.status_code == 200
    assert b"/os/104/video" in page.data and b"webdav://" not in page.data
    assert b"Ordem de servi" in page.data and b"#104" in page.data and b"workspace.js" in page.data
    assert b"Revisar para treino" in page.data and b"local-os104" in page.data
    report = dev.get(BASE)
    assert b"Analisar com IA" in report.data and b'href="/larvascan"' in report.data
    assert dev.get(status).json["versao"] == VERSIONS["versao"]
    assert dev.head(model).content_length > 1_000_000
    assert dev.get(BASE + "/larvascan/recursos/models/current.json").status_code == 404


def test_openai_live_analysis_checks_access_and_returns_boxes_on_the_sample(application, monkeypatch):
    application.config.update(OPENAI_API_KEY="test-api-key", OPENAI_LARVASCAN_MODEL="gpt-6.1-terra")
    sink = BytesIO()
    Image.new("RGB", (30, 24), "#397d80").save(sink, format="JPEG")
    jpeg = b64encode(sink.getvalue()).decode()
    frames = [{"tempo_ms": ms, "jpeg": jpeg} for ms in (1000, 1210, 1420)]
    calls = []

    class FakeOpenAI:
        def __init__(self, **options):
            assert options["api_key"] == "test-api-key"
            self.responses = SimpleNamespace(create=self.create)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def create(self, **payload):
            calls.append(payload)
            return SimpleNamespace(status="completed", output_text=json.dumps({
                "agua": "agua_visivel", "larvas": "inconclusivo", "observacao": "Água no recipiente.",
                "marcacoes": [
                    {"classe": "agua_visivel", "x": 100, "y": 200, "largura": 500, "altura": 400},
                    {"classe": "larva", "x": 100, "y": 500, "largura": 30, "altura": 20},
                ],
            }))

    monkeypatch.setattr(openai_vision, "OpenAI", FakeOpenAI)
    url = CENTRAL + "/openai"
    assert _browser(application, 101).post(url, json={"quadros": frames}, headers=CSRF).status_code == 403
    dev = _browser(application, 106)
    assert dev.post(url, json={"quadros": frames}).status_code == 403
    assert dev.post(url, json={"quadros": frames[::-1]}, headers=CSRF).status_code == 400
    assert calls == []
    assert b'id="larvascan-openai-toggle"' in dev.get(CENTRAL).data
    assert b'id="larvascan-openai-toggle"' in dev.get(PAGE).data
    ok = dev.post(url, json={"quadros": frames}, headers=CSRF)
    assert ok.status_code == 200 and ok.cache_control.no_store
    assert ok.json["tempo_ms"] == 1420
    assert ok.json["marcacoes"] == [{"caixa": [.1, .2, .5, .4], "classe": "agua_visivel"}]
    assert calls[0]["store"] is False and calls[0]["model"] == "gpt-6.1-terra"
    content = calls[0]["input"][0]["content"]
    assert [item["type"] for item in content] == ["input_text", "input_image"] * 3


def _second_look_data():
    sheet = BytesIO()
    Image.new("RGB", (160, 64), "#397d80").save(sheet, format="JPEG")
    return {"modo": "video_segunda_leitura", "regioes": [3, 1],
            "quadros": [{"tempo_ms": 1000, "jpeg": b64encode(sheet.getvalue()).decode()}]}


def test_second_look_uses_one_contact_sheet_and_returns_only_candidate_ids(application, monkeypatch):
    application.config.update(OPENAI_API_KEY="server-key", OPENAI_LARVASCAN_SECOND_LOOK_ENABLED=True,
                              OPENAI_LARVASCAN_VIDEO_MODEL="video-test-model")
    calls = []

    class FakeOpenAI:
        def __init__(self, **options):
            assert options["api_key"] == "server-key"
            self.responses = SimpleNamespace(create=self.create)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def create(self, **payload):
            calls.append(payload)
            return SimpleNamespace(status="completed", output_text=json.dumps({
                "regioes": [2, 1, "3", True, 3, 1],
            }))

    monkeypatch.setattr(openai_vision, "OpenAI", FakeOpenAI)
    dev = _browser(application, 106)
    url = CENTRAL + "/openai"
    payload = _second_look_data()
    assert _browser(application, 101).post(url, json=payload, headers=CSRF).status_code == 403
    assert dev.post(url, json=payload).status_code == 403
    assert calls == []

    response = dev.post(url, json=payload, headers=CSRF)
    assert response.status_code == 200 and response.cache_control.no_store
    assert response.json == {"regioes": [1, 3], "modelo": "video-test-model"}
    assert len(calls) == 1 and calls[0]["store"] is False
    assert calls[0]["model"] == "video-test-model"
    format = calls[0]["text"]["format"]
    assert format["strict"] and format["schema"]["additionalProperties"] is False
    assert format["schema"]["properties"] == {
        "regioes": {"type": "array", "maxItems": 2, "items": {"type": "integer", "enum": [3, 1]}},
    }
    content = calls[0]["input"][0]["content"]
    assert [part["type"] for part in content] == ["input_text", "input_image"]
    assert content[0]["text"] == "Linhas disponíveis, de cima para baixo: 3, 1."
    assert content[1]["image_url"] == "data:image/jpeg;base64," + payload["quadros"][0]["jpeg"]


def test_sequence_second_look_classifies_all_regions_in_sheet_order(application, monkeypatch):
    application.config.update(OPENAI_API_KEY="server-key", OPENAI_LARVASCAN_SECOND_LOOK_ENABLED=True,
                              OPENAI_LARVASCAN_VIDEO_MODEL="video-test-model")
    sheet = BytesIO()
    Image.effect_noise((650, 955), 48).convert("RGB").save(sheet, format="JPEG", quality=86)
    jpeg = b64encode(sheet.getvalue()).decode()
    calls = []

    def answer(key, model, content, instructions, schema, name):
        calls.append(name)
        assert key == "server-key" and model == "video-test-model"
        assert schema["additionalProperties"] is False and schema["required"] == ["avaliacoes"]
        assessments = schema["properties"]["avaliacoes"]
        assert assessments["minItems"] == assessments["maxItems"] == 3
        assert assessments["items"]["additionalProperties"] is False
        assert assessments["items"]["properties"] == {
            "regiao": {"type": "integer", "enum": [3, 1, 2]},
            "classe": {"type": "string", "enum": ["possivel_larva", "detrito", "inconclusivo"]},
        }
        assert [item["type"] for item in content] == ["input_text", "input_image"]
        assert content[1]["image_url"] == "data:image/jpeg;base64," + jpeg
        return json.dumps({"avaliacoes": [
            {"regiao": 2, "classe": "inconclusivo"},
            {"regiao": 1, "classe": "detrito"},
            {"regiao": 3, "classe": "possivel_larva"},
        ]})

    monkeypatch.setattr(openai_vision, "_request", answer)
    dev = _browser(application, 106)
    response = dev.post(CENTRAL + "/openai", json={
        "modo": "video_segunda_leitura", "formato": "sequencia", "regioes": [3, 1, 2],
        "quadros": [{"tempo_ms": 1000, "jpeg": jpeg}],
    }, headers=CSRF)
    assert response.status_code == 200 and response.cache_control.no_store
    assert response.json == {"regioes": [3], "modelo": "video-test-model", "avaliacoes": [
        {"regiao": 3, "classe": "possivel_larva"},
        {"regiao": 1, "classe": "detrito"},
        {"regiao": 2, "classe": "inconclusivo"},
    ]}
    assert calls == ["larvascan_classificacao_sequencia"]


def test_sequence_second_look_rejects_invalid_model_classifications(application, monkeypatch):
    application.config.update(OPENAI_API_KEY="server-key", OPENAI_LARVASCAN_SECOND_LOOK_ENABLED=True)
    dev = _browser(application, 106)
    payload = {**_second_look_data(), "formato": "sequencia"}
    positive = {"regiao": 3, "classe": "possivel_larva"}
    uncertain = {"regiao": 1, "classe": "inconclusivo"}
    invalid = (
        {"avaliacoes": [positive]},
        {"avaliacoes": [positive, positive]},
        {"avaliacoes": [positive, {**uncertain, "regiao": 2}]},
        {"avaliacoes": [positive, {**uncertain, "regiao": True}]},
        {"avaliacoes": [positive, {**uncertain, "classe": "larva"}]},
        {"avaliacoes": [positive, {**uncertain, "motivo": "texto livre"}]},
    )
    for result in invalid:
        monkeypatch.setattr(openai_vision, "_request", lambda *args: json.dumps(result))
        response = dev.post(CENTRAL + "/openai", json=payload, headers=CSRF)
        assert response.status_code == 502
        assert set(response.json) == {"erro"}


def test_second_look_status_requires_flag_key_and_post_permission(application, monkeypatch):
    application.config.update(OPENAI_API_KEY="server-key", OPENAI_LARVASCAN_SECOND_LOOK_ENABLED=False)
    monkeypatch.setattr(openai_vision, "OpenAI", lambda **_: pytest.fail("A chamada deve ficar indisponível."))
    dev = _browser(application, 106)
    url = CENTRAL + "/openai"
    status = BASE + "/larvascan/modelos"
    assert dev.get(status).json["segundaLeituraOpenAI"] is False
    assert dev.post(url, json=_second_look_data(), headers=CSRF).status_code == 403

    application.config["OPENAI_LARVASCAN_SECOND_LOOK_ENABLED"] = True
    assert dev.get(status).json["segundaLeituraOpenAI"] is True
    application.config["OPENAI_API_KEY"] = " "
    assert dev.get(status).json["segundaLeituraOpenAI"] is False
    assert dev.post(url, json=_second_look_data(), headers=CSRF).status_code == 503

    application.config["OPENAI_API_KEY"] = "server-key"
    allowed = larvascan_routes.ui_url_allowed
    monkeypatch.setattr(larvascan_routes, "ui_url_allowed",
                        lambda user, target, method: (target, method) != (url, "POST") and allowed(user, target, method))
    assert dev.get(status).json["segundaLeituraOpenAI"] is False


def test_second_look_rejects_invalid_input_before_calling_openai(application, monkeypatch):
    application.config.update(OPENAI_API_KEY="server-key", OPENAI_LARVASCAN_SECOND_LOOK_ENABLED=True)
    monkeypatch.setattr(openai_vision, "OpenAI", lambda **_: pytest.fail("O payload inválido fez uma chamada."))
    dev = _browser(application, 106)
    payload = _second_look_data()
    frame = payload["quadros"][0]
    invalid = [{"regioes": regions} for regions in ([], [1, 1], [1, 4], [True], [1.0], [1, 2, 3, 4], "1")]
    invalid += [{"quadros": frames} for frames in ([], [frame, frame], [{**frame, "tempo_ms": -1}],
                                                    [{**frame, "jpeg": "data:image/jpeg;base64,AAAA"}])]
    invalid += [{"formato": formato} for formato in (None, False, "unica")]
    for override in invalid:
        response = dev.post(CENTRAL + "/openai", json={**payload, **override}, headers=CSRF)
        assert response.status_code == 400


def test_recorded_openai_analysis_uses_motion_boxes_and_preserves_water(application, monkeypatch):
    from app.modules.larvascan import motion_crops

    application.config.update(OPENAI_API_KEY="test-api-key", OPENAI_LARVASCAN_MODEL="gpt-6.1-terra",
                              OPENAI_LARVASCAN_VIDEO_MODEL="")
    sink = BytesIO()
    Image.new("RGB", (96, 72), "#397d80").save(sink, format="JPEG")
    jpeg = b64encode(sink.getvalue()).decode()
    frames = [{"tempo_ms": ms, "jpeg": jpeg} for ms in (580, 710, 840, 970, 1100)]
    calls = []

    aligned = 3

    def crops(images, seconds):
        assert len(images) == 5 and images[-1].shape == (72, 96, 3)
        assert seconds == 1.1
        return motion_crops.MotionCrops([
            {"id": "R01", "box": [.58, .42, .02, .03]},
            {"id": "G01", "box": [.5, .35, .2, .25], "group": True},
        ], [sink.getvalue(), sink.getvalue()], [images[-1]] * aligned)

    def answer(key, model, content, instructions, schema, name):
        calls.append((name, model))
        if name == "larvas_por_movimento":
            assert schema["properties"]["confirmadas"]["items"]["enum"] == ["R01", "G01"]
            return '{"confirmadas":["R01","R01","G01"]}'
        assert [part["type"] for part in content] == ["input_text", "input_image"] * 3
        return json.dumps({
            "agua": "agua_visivel", "larvas": "inconclusivo", "observacao": "Água visível.",
            "marcacoes": [
                {"classe": "agua_visivel", "x": 100, "y": 200, "largura": 500, "altura": 400},
                {"classe": "possivel_acumulo", "x": 1, "y": 20, "largura": 5, "altura": 40},
            ],
        })

    monkeypatch.setattr(motion_crops, "motion_crops", crops)
    monkeypatch.setattr(openai_vision, "_request", answer)
    browser = _browser(application, 106)
    url = CENTRAL + "/openai"

    assert browser.post(url, json={"quadros": frames}, headers=CSRF).status_code == 400
    distant = [*frames[:-1], {"tempo_ms": 3000, "jpeg": jpeg}]
    assert browser.post(url, json={"modo": "video", "quadros": distant}, headers=CSRF).status_code == 400
    result = browser.post(url, json={"modo": "video", "quadros": frames}, headers=CSRF)

    assert result.status_code == 200
    assert result.json["tempo_ms"] == 1100
    assert result.json["agua"] == "agua_visivel" and result.json["larvas"] == "possivel"
    assert result.json["marcacoes"] == [
        {"classe": "agua_visivel", "caixa": [.1, .2, .5, .4]},
        {"classe": "possivel_acumulo", "caixa": [.001, .02, .005, .04]},
        {"classe": "larva", "caixa": [.58, .42, .02, .03]},
        {"classe": "foco_larvas", "caixa": [.5, .35, .2, .25]},
    ]
    assert result.json["modelo"] == result.json["modelo_movimento"] == "gpt-6.2-sol"
    assert calls == [("larvascan", "gpt-6.2-sol"), ("larvas_por_movimento", "gpt-6.2-sol")]

    calls.clear()
    assert browser.post(url, json={"modo": "video_movimento", "quadros": distant}, headers=CSRF).status_code == 400
    motion = browser.post(url, json={"modo": "video_movimento", "quadros": frames}, headers=CSRF)
    assert motion.status_code == 200 and motion.json["tempo_ms"] == 1100
    assert motion.json["marcacoes"] == result.json["marcacoes"][2:]
    assert motion.json["modelo"] == "gpt-6.2-sol"
    assert calls == [("larvas_por_movimento", "gpt-6.2-sol")]

    aligned = 2
    calls.clear()
    uncertain = browser.post(url, json={"modo": "video_movimento", "quadros": frames}, headers=CSRF)
    assert uncertain.status_code == 200 and uncertain.json["marcacoes"] == []
    assert calls == []
    assert b'Analisar v\xc3\xaddeo com OpenAI' in browser.get(CENTRAL).data


def test_recorded_motion_crops_include_a_small_displaced_body(monkeypatch):
    import cv2
    import numpy as np

    from app.modules.larvascan import motion_crops

    region = np.float32([[0, 0], [1, 0], [1, 1], [0, 1]])
    monkeypatch.setattr(motion_crops, "registration",
                        lambda earlier, current: motion_crops.RegisteredFrame(earlier, region))
    frames = []
    for offset in (0, 12, 24):
        image = np.full((144, 192, 3), 150, dtype=np.uint8)
        cv2.line(image, (66 + offset, 68), (82 + offset, 74), (43, 43, 43), 3)
        frames.append(image)

    proposals, sheets, _ = motion_crops.motion_crops(frames, 1.1)
    assert sheets and proposals
    assert any(x <= .52 <= x + w and y <= .5 <= y + h for x, y, w, h in (p["box"] for p in proposals))


def test_recorded_analysis_keeps_water_and_hides_unconfirmed_larva_boxes(application, monkeypatch):
    from app.modules.larvascan import motion_crops

    image = BytesIO()
    Image.new("RGB", (96, 72), "#397d80").save(image, format="JPEG")
    jpeg = image.getvalue()
    water = {"classe": "agua_visivel", "caixa": [.1, .2, .5, .4]}
    larva = {"classe": "larva", "caixa": [.56, .4, .03, .02]}
    monkeypatch.setattr(openai_vision, "_full_frame", lambda *args: {
        "agua": "agua_visivel", "larvas": "possivel", "observacao": "Indício.", "marcacoes": [water, larva],
    })
    monkeypatch.setattr(motion_crops, "motion_crops",
                        lambda *args: motion_crops.MotionCrops([{"id": "R01", "box": larva["caixa"]}], [jpeg], []))
    monkeypatch.setattr(openai_vision, "_request", lambda *args: '{"confirmadas":[]}')

    with application.app_context():
        result = openai_vision.analyze([(0, jpeg), (200, jpeg)], "test-api-key", detailed=True)

    assert result["larvas"] == "inconclusivo"
    assert result["agua"] == "agua_visivel"
    assert result["marcacoes"] == [water]


def test_recorded_analysis_rechecks_many_individual_boxes(application, monkeypatch):
    from app.modules.larvascan import motion_crops

    image = BytesIO()
    Image.new("RGB", (96, 72), "#397d80").save(image, format="JPEG")
    jpeg = image.getvalue()
    water = {"classe": "agua_visivel", "caixa": [.1, .2, .5, .4]}
    group = {"id": "G01", "box": [.11, .21, .35, .3], "group": True}
    proposals = [{"id": f"R{i:02}", "box": [i/10, .25, .02, .03]} for i in range(6)] + [group]
    monkeypatch.setattr(openai_vision, "_full_frame", lambda *args: {
        "agua": "agua_visivel", "larvas": "inconclusivo", "observacao": "Água.", "marcacoes": [water],
    })
    monkeypatch.setattr(motion_crops, "motion_crops",
                        lambda *args: motion_crops.MotionCrops(proposals, [jpeg], []))
    sheets = []
    def make_sheet(items, _frames, _when, *, closeup):
        assert closeup
        sheets.append(len(items))
        return jpeg
    monkeypatch.setattr(motion_crops, "make_sheet", make_sheet)

    def answer(key, model, content, instructions, schema, name):
        boxes = schema["properties"]["confirmadas"]["items"]["enum"]
        if name == "larvas_por_movimento":
            return json.dumps({"confirmadas": boxes})
        assert name == "validacao_larva"
        assert len(content) == 2 and "G01" not in boxes
        return json.dumps({"confirmadas": ["R03", "R03"]})
    monkeypatch.setattr(openai_vision, "_request", answer)

    with application.app_context():
        result = openai_vision.analyze([(0, jpeg), (200, jpeg)], "test-api-key", detailed=True)

    assert sheets == [5, 1]
    assert result["marcacoes"] == [
        water, {"classe": "larva", "caixa": proposals[3]["box"]},
        {"classe": "foco_larvas", "caixa": group["box"]},
    ]


def test_recorded_motion_crops_ignore_the_extrapolated_border(monkeypatch):
    import cv2
    import numpy as np

    from app.modules.larvascan import motion_crops

    region = np.float32([[.40, 0], [1, 0], [1, 1], [.40, 1]])
    monkeypatch.setattr(motion_crops, "registration",
                        lambda earlier, current: motion_crops.RegisteredFrame(earlier, region))
    frames = []
    for offset in (0, 12, 24):
        image = np.full((144, 240, 3), 150, dtype=np.uint8)
        cv2.line(image, (26 + offset, 38), (42 + offset, 44), (43, 43, 43), 3)
        cv2.line(image, (146 + offset, 88), (162 + offset, 94), (43, 43, 43), 3)
        frames.append(image)

    proposals, _, _ = motion_crops.motion_crops(frames, 1.1)
    individual = [item for item in proposals if not item.get("group")]
    assert individual
    assert all(item["x"] > 96 for item in individual)
    assert any(x <= .74 <= x + w and y <= .63 <= y + h for x, y, w, h in (p["box"] for p in individual))


def test_central_lists_recent_media_and_opens_the_existing_workspace(application):
    with application.app_context():
        db.session.add_all([
            Solicitacao(id=os_id, prefeitura_id=10, usuario_id=101, equipe_id=103,
                        data_agendamento=date(2026, 11, 25), hora_agendamento=time(9, 0),
                        foco="Piscina", status="CONCLUÍDO", cep="05335120", logradouro="Rua Teste",
                        bairro="Bairro Teste", cidade="Cidade A", uf="SP")
            for os_id in (108, 109, 110)
        ])
        db.session.flush()
        db.session.get(OrdemServico, 105).larva_visualizada = " sim "
        db.session.add_all([
            OrdemServico(solicitacao_id=108, equipe_id=103, video="skybox://os/108/video.mp4", larva_visualizada="NÃO"),
            OrdemServico(solicitacao_id=109, equipe_id=103, outras_imagens="[]"),
            OrdemServico(solicitacao_id=110, equipe_id=103, imagem_principal="os/110/foto.jpg"),
        ])
        db.session.commit()

    dev = _browser(application, 106)
    central = dev.get(CENTRAL)
    assert central.status_code == 200 and b"Central LarvaScan" in central.data
    assert b'id="larvascan-file" type="file"' in central.data and b"Selecionar arquivo" in central.data
    assert b'id="larvascan-camera"' in central.data and b"workspace.js" in central.data
    assert b"Revisar para treino" in central.data
    assert b'id="larvascan-save"' not in central.data
    assert b"Analisar OS 108" in central.data and b"Analisar OS 104" in central.data
    assert b"Analisar OS 109" not in central.data and b"skybox://" not in central.data
    for answer, matching_os in (("SIM", 104), ("NAO", 108), ("NAO_INFORMADO", 110)):
        filtered = dev.get(CENTRAL, query_string={"larva_visualizada": answer})
        assert f'<option value="{answer}" selected>'.encode() in filtered.data
        assert filtered.data.count(b'aria-label="Analisar OS ') == 1
        assert f"Analisar OS {matching_os}".encode() in filtered.data

    report = dev.get(BASE, query_string={"larva_visualizada": "SIM"})
    assert report.status_code == 200
    assert b'<option value="SIM" selected>' in report.data
    assert report.data.count(b'type="hidden" name="larva_visualizada" value="SIM"') == 2

    lookup = dev.get(CENTRAL, query_string={"os_id": "OS #104"})
    assert lookup.status_code == 302 and lookup.location == PAGE
    assert b"Voltar" in dev.get(lookup.location).data
    assert dev.get(CENTRAL, query_string={"os_id": "109"}).status_code == 302
    assert b"indispon" in dev.get(CENTRAL, query_string={"os_id": "999"}).data
    assert b"Informe um n" in dev.get(CENTRAL, query_string={"os_id": "2147483648"}).data
    matching = dev.get(CENTRAL, query_string={"os_id": "104", "larva_visualizada": "SIM"})
    assert matching.status_code == 302 and matching.location == PAGE
    mismatch = dev.get(CENTRAL, query_string={"os_id": "104", "larva_visualizada": "NAO"})
    assert mismatch.status_code == 200 and b"corresponde ao filtro" in mismatch.data


def test_save_is_scoped_idempotent_and_keeps_field_verdict(application):
    dev = _browser(application, 106)
    payload = _data()
    assert dev.get(PAGE.replace("/104/", "/999/")).status_code == 404
    assert dev.post(SAVE.replace("/104/", "/999/"), json=payload, headers=CSRF).status_code == 404
    assert dev.post(SAVE, json=payload).status_code == 403
    assert dev.post(SAVE, json={**payload, "referencia": "mudou"}, headers=CSRF).status_code == 409
    assert dev.post(SAVE, json=payload, headers=CSRF).status_code == 201
    assert dev.post(SAVE, json=payload, headers=CSRF).status_code == 200
    assert dev.post(SAVE, json={**payload, "tempo_ms": 2000}, headers=CSRF).status_code == 409
    assert b"1500" in dev.get(PAGE).data
    with application.app_context():
        record = OsAnaliseLarvascan.query.one()
        assert record.ordem_servico_id == 105 and record.usuario_id == 106
        assert record.marcacoes == payload["marcacoes"]
        assert db.session.get(OrdemServico, 105).larva_visualizada is None


def test_older_worker_can_render_templates_without_review_configuration(application, monkeypatch):
    render = larvascan_routes.render_template

    def render_without_review_url(template, **context):
        context.pop("review_url", None)
        return render(template, **context)

    monkeypatch.setattr(larvascan_routes, "render_template", render_without_review_url)
    dev = _browser(application, 106)
    for path in (CENTRAL, PAGE):
        response = dev.get(path)
        assert response.status_code == 200
        assert b'"reviewUrl": null' in response.data
        assert b'id="larvascan-review"' not in response.data


def test_review_persists_corrected_boxes_and_exports_visibility_separately(application, tmp_path):
    dev = _browser(application, 106)
    image = BytesIO()
    Image.new("RGB", (200, 100), "#625a41").save(image, "JPEG")
    submitted = {
        "id": str(uuid4()),
        "fonte": "video",
        "referencia": _data()["referencia"],
        "tempo_ms": 1000,
        "grupo": " Local-OS104 ",
        "revisado": True,
        "larvas_avaliaveis": True,
        "caixas": [{"classe": "larva", "caixa": [.2, .3, .1, .2]}],
        "jpeg": b64encode(image.getvalue()).decode(),
    }
    assert dev.post(REVIEW_OS, json=submitted).status_code == 403
    assert dev.post(REVIEW_OS.replace("/104/", "/999/"), json=submitted, headers=CSRF).status_code == 404
    assert dev.post(REVIEW_OS, json={**submitted, "referencia": "mudou"}, headers=CSRF).status_code == 409
    assert dev.post(REVIEW_OS, json={**submitted, "revisado": False}, headers=CSRF).status_code == 400
    assert dev.post(REVIEW_OS, json={**submitted, "larvas_avaliaveis": False}, headers=CSRF).status_code == 400
    assert dev.post(REVIEW_OS, json={**submitted, "jpeg": "aW52YWxpZA=="}, headers=CSRF).status_code == 400
    assert dev.post(REVIEW_OS, json=submitted, headers=CSRF).status_code == 201
    assert dev.post(REVIEW_OS, json=submitted, headers=CSRF).status_code == 200
    assert dev.post(REVIEW_OS, json={**submitted, "caixas": []}, headers=CSRF).status_code == 409
    water = {**submitted, "id": str(uuid4()), "grupo": "Voo 22", "fonte": "foto_local", "referencia": None, "tempo_ms": None,
             "caixas": [{"classe": "agua_visivel", "caixa": [.1, .2, .8, .7]}], "larvas_avaliaveis": False}
    assert dev.post(REVIEW_LOCAL, json=water, headers=CSRF).status_code == 201
    with application.app_context():
        stored = db.session.get(LarvascanExemploTreino, submitted["id"])
        assert stored.ordem_servico_id == 105 and stored.usuario_id == 106 and stored.grupo == "local-os104"
        assert stored.caixas == [{"classe": "larva", "caixa": [40, 30, 20, 20]}]
        assert db.session.get(LarvascanExemploTreino, water["id"]).ordem_servico_id is None
        assert OsAnaliseLarvascan.query.count() == 0
        assert db.session.get(OrdemServico, 105).larva_visualizada is None

    result = application.test_cli_runner().invoke(args=["larvascan-exportar-revisoes", "--saida", str(tmp_path)])
    assert result.exit_code == 0, result.output
    review = json.loads(next((tmp_path / "revisados").glob("*.json")).read_text())
    assert review["grupo"] == "local-os104" and review["caixas"] == [{"classe": "larva", "caixa": [40, 30, 20, 20]}]
    area = next(tmp_path.glob("lote-ija-agua-*"))
    assert (area / "quadro.jpg").read_bytes() == image.getvalue()
    assert json.loads((area / "manifesto.json").read_text())["origens"][0]["grupo"] == "voo 22"
    assert not (area / "revisao_larvas.json").exists()
