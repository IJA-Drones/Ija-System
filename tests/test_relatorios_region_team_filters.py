from datetime import date, time
from types import SimpleNamespace

from flask import Flask
from werkzeug.datastructures import MultiDict

from app import db
from app.models import Equipe, OrdemServico, Prefeitura, Solicitacao, Usuario
from app.modules.relatorios.exporters import _build_pdf_export_data, _pdf_solicitacoes_status_label
from app.modules.relatorios.service import (
    build_coleta_imagens_uvis_ids_com_registro,
    build_relatorio_coleta_imagens_export_data,
    build_relatorio_os_export_data,
    build_relatorios_coleta_imagens_context,
    build_relatorios_os_context,
    build_relatorios_solicitacoes_context,
)


def _make_app():
    app = Flask(__name__)
    app.config.update(
        TESTING=True,
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )
    db.init_app(app)
    return app


def _seed_relatorio_rows():
    prefeitura = Prefeitura(nome="Prefeitura Teste", slug="prefeitura-teste")
    db.session.add(prefeitura)
    db.session.flush()

    uvis_norte = Usuario(
        nome_uvis="UVIS Norte",
        regiao="NORTE",
        login="uvis_norte_rel",
        senha_hash="hash",
        tipo_usuario="uvis",
        prefeitura_id=prefeitura.id,
    )
    uvis_sul = Usuario(
        nome_uvis="UVIS Sul",
        regiao="SUL",
        login="uvis_sul_rel",
        senha_hash="hash",
        tipo_usuario="uvis",
        prefeitura_id=prefeitura.id,
    )
    equipe_norte = Equipe(
        nome_equipe="Equipe Norte",
        regiao="NORTE",
        prefeitura_id=prefeitura.id,
        ativa=True,
    )
    equipe_sul = Equipe(
        nome_equipe="Equipe Sul",
        regiao="SUL",
        prefeitura_id=prefeitura.id,
        ativa=True,
    )
    db.session.add_all([uvis_norte, uvis_sul, equipe_norte, equipe_sul])
    db.session.flush()

    solicitacao_norte = Solicitacao(
        data_agendamento=date(2026, 7, 10),
        hora_agendamento=time(9, 0),
        foco="Foco A",
        cep="01000-000",
        logradouro="Rua Norte",
        bairro="Centro",
        cidade="Sao Paulo",
        uf="SP",
        status="CONCLUIDO",
        usuario_id=uvis_norte.id,
        prefeitura_id=prefeitura.id,
        equipe_id=equipe_norte.id,
    )
    solicitacao_sul = Solicitacao(
        data_agendamento=date(2026, 7, 10),
        hora_agendamento=time(9, 0),
        foco="Foco A",
        cep="02000-000",
        logradouro="Rua Sul",
        bairro="Centro",
        cidade="Sao Paulo",
        uf="SP",
        status="CONCLUIDO",
        usuario_id=uvis_sul.id,
        prefeitura_id=prefeitura.id,
        equipe_id=equipe_sul.id,
    )
    db.session.add_all([solicitacao_norte, solicitacao_sul])
    db.session.flush()

    db.session.add_all(
        [
            OrdemServico(
                solicitacao_id=solicitacao_norte.id,
                equipe_id=equipe_norte.id,
                data_aplicacao=date(2026, 7, 11),
                tipo_aplicacao="Pulverizacao de area (liq)",
                larva_visualizada="SIM",
                imagem_principal="os/norte.jpg",
            ),
            OrdemServico(
                solicitacao_id=solicitacao_sul.id,
                equipe_id=equipe_sul.id,
                data_aplicacao=date(2026, 7, 11),
                tipo_aplicacao="Selecione...",
                larva_visualizada="NAO",
                imagem_principal="os/sul.jpg",
            ),
        ]
    )
    db.session.commit()

    admin = SimpleNamespace(tipo_usuario="prefeitura_admin", prefeitura_id=prefeitura.id)
    return admin, equipe_norte, equipe_sul


def test_relatorios_solicitacoes_filters_by_region_and_team():
    app = _make_app()
    with app.app_context():
        db.create_all()
        admin, equipe_norte, equipe_sul = _seed_relatorio_rows()

        context = build_relatorios_solicitacoes_context(
            admin,
            MultiDict(
                {
                    "mes": "7",
                    "ano": "2026",
                    "regiao": "NORTE",
                    "equipe_id": str(equipe_norte.id),
                }
            ),
        )

        assert context["total_solicitacoes"] == 1
        assert context["regiao_selecionada"] == "NORTE"
        assert context["equipe_id_selecionado"] == equipe_norte.id
        assert context["filtros_exportacao"]["equipe_id"] == equipe_norte.id
        assert equipe_sul.id not in [equipe.id for equipe in context["equipes_disponiveis"]]

        db.session.remove()
        db.drop_all()


def test_relatorio_solicitacoes_pdf_merges_approved_and_completed_statuses():
    app = _make_app()
    with app.app_context():
        db.create_all()
        admin, equipe_norte, _equipe_sul = _seed_relatorio_rows()
        uvis_norte = Usuario.query.filter_by(login="uvis_norte_rel").one()

        db.session.add_all(
            [
                Solicitacao(
                    data_agendamento=date(2026, 7, 12),
                    hora_agendamento=time(10, 0),
                    foco="Foco B",
                    cep="03000-000",
                    logradouro="Rua Aprovada",
                    bairro="Centro",
                    cidade="Sao Paulo",
                    uf="SP",
                    status="APROVADO",
                    usuario_id=uvis_norte.id,
                    prefeitura_id=admin.prefeitura_id,
                    equipe_id=equipe_norte.id,
                ),
                Solicitacao(
                    data_agendamento=date(2026, 7, 13),
                    hora_agendamento=time(11, 0),
                    foco="Foco C",
                    cep="04000-000",
                    logradouro="Rua Pendente",
                    bairro="Centro",
                    cidade="Sao Paulo",
                    uf="SP",
                    status="PENDENTE",
                    usuario_id=uvis_norte.id,
                    prefeitura_id=admin.prefeitura_id,
                    equipe_id=equipe_norte.id,
                ),
            ]
        )
        db.session.commit()

        data = _build_pdf_export_data(admin, MultiDict({"mes": "7", "ano": "2026"}))
        dados_status = dict(data["dados_status"])

        assert data["total_aprovadas"] == 3
        assert dados_status["Aprovadas/Concluidas"] == 3
        assert "APROVADO" not in dados_status
        assert "CONCLUIDO" not in dados_status
        assert dados_status["PENDENTE"] == 1
        assert _pdf_solicitacoes_status_label("APROVADO") == "Aprovadas/Concluidas"
        assert _pdf_solicitacoes_status_label("CONCLUÍDO") == "Aprovadas/Concluidas"

        db.session.remove()
        db.drop_all()


def test_relatorios_os_filters_by_region_and_team():
    app = _make_app()
    with app.app_context():
        db.create_all()
        admin, equipe_norte, _equipe_sul = _seed_relatorio_rows()

        context = build_relatorios_os_context(
            admin,
            MultiDict(
                {
                    "mes": "7",
                    "ano": "2026",
                    "regiao": "NORTE",
                    "equipe_id": str(equipe_norte.id),
                }
            ),
        )

        assert context["total_os"] == 1
        assert context["total_larva_sim"] == 1
        assert context["regiao_selecionada"] == "NORTE"
        assert context["equipe_id_selecionado"] == equipe_norte.id
        assert context["filtros_exportacao"]["equipe_id"] == equipe_norte.id
        assert context["dados_tipo_aplicacao"] == [("Pulverizacao de area (liq)", 1)]

        db.session.remove()
        db.drop_all()


def test_relatorios_os_tipo_aplicacao_ignores_placeholder_values():
    app = _make_app()
    with app.app_context():
        db.create_all()
        admin, _equipe_norte, _equipe_sul = _seed_relatorio_rows()

        context = build_relatorios_os_context(
            admin,
            MultiDict(
                {
                    "mes": "7",
                    "ano": "2026",
                }
            ),
        )

        tipos = [label for label, _total in context["dados_tipo_aplicacao"]]
        assert context["dados_tipo_aplicacao"] == [("Pulverizacao de area (liq)", 1)]
        assert "Nao informado" not in tipos
        assert "Selecione..." not in tipos

        export_data = build_relatorio_os_export_data(
            admin,
            MultiDict(
                {
                    "mes": "7",
                    "ano": "2026",
                }
            ),
        )
        assert export_data["dados_tipo_aplicacao"] == [("Pulverizacao de area (liq)", 1)]

        db.session.remove()
        db.drop_all()


def test_relatorios_coleta_imagens_filters_by_team():
    app = _make_app()
    with app.app_context():
        db.create_all()
        admin, equipe_norte, _equipe_sul = _seed_relatorio_rows()

        context = build_relatorios_coleta_imagens_context(
            admin,
            MultiDict(
                {
                    "mes": "7",
                    "ano": "2026",
                    "regiao": "NORTE",
                    "equipe_id": str(equipe_norte.id),
                }
            ),
        )

        assert context["total_levantamentos"] == 1
        assert context["regiao_selecionada"] == "NORTE"
        assert context["equipe_id_selecionado"] == equipe_norte.id
        assert context["filtros_exportacao"]["equipe_id"] == equipe_norte.id

        db.session.remove()
        db.drop_all()


def test_coleta_imagens_filters_rows_pagination_and_exports_by_pilot_answer():
    app = _make_app()
    with app.app_context():
        db.create_all()
        admin, equipe_norte, equipe_sul = _seed_relatorio_rows()
        norte = OrdemServico.query.filter_by(equipe_id=equipe_norte.id).one()
        sul = OrdemServico.query.filter_by(equipe_id=equipe_sul.id).one()
        sul.larva_visualizada = " não "
        db.session.flush()

        for answer, order in (("SIM", norte), ("NAO", sul)):
            args = MultiDict({"larva_visualizada": answer})
            report = build_relatorios_coleta_imagens_context(admin, args)
            export = build_relatorio_coleta_imagens_export_data(admin, args)
            for data in (report, export):
                assert data["total_levantamentos"] == 1
                assert [row["solicitacao_id"] for row in data["levantamentos"]] == [order.solicitacao_id]
                assert data["pagination_args"]["larva_visualizada"] == answer
                assert data["filtros_exportacao"]["larva_visualizada"] == answer
            assert build_coleta_imagens_uvis_ids_com_registro(admin, args) == [order.solicitacao.usuario_id]

        sul.larva_visualizada = "Selecione..."
        report = build_relatorios_coleta_imagens_context(admin, MultiDict({"larva_visualizada": "NAO_INFORMADO"}))
        assert [row["solicitacao_id"] for row in report["levantamentos"]] == [sul.solicitacao_id]
