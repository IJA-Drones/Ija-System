"""Treina somente o modelo de larvas e avalia um candidato sem ativá-lo no IJA."""

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
from importlib import import_module
from importlib.util import find_spec
import json
import math
import os
from pathlib import Path
from random import Random
import shutil
from subprocess import DEVNULL, TimeoutExpired, run
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace


SIZE = 640
STAGE = "larvas"
THRESHOLDS = (.18, .22, .27, .32, .38, .45)
TRAINING_PACKAGES = ("numpy", "onnx", "onnxruntime", "PIL", "torch", "torchvision", "cv2")


def load_training_modules(project):
    tools = project / "treinamento"
    for name in ("treinar_local", "avaliar_generalizacao"):
        if not (tools / f"{name}.py").is_file():
            raise SystemExit(f"O arquivo {name}.py não foi encontrado na pasta treinamento de --projeto.")

    missing = [name for name in TRAINING_PACKAGES if find_spec(name) is None]
    if missing:
        executable = Path("Scripts/python.exe" if os.name == "nt" else "bin/python")
        probe = ("from importlib.util import find_spec\n"
                 f"raise SystemExit(any(find_spec(name) is None for name in {TRAINING_PACKAGES!r}))")
        for environment in (tools / ".venv", project / "venv"):
            python = environment / executable
            if environment.resolve() == Path(sys.prefix).resolve() or not python.is_file():
                continue
            try:
                usable = run([str(python), "-c", probe], stdout=DEVNULL, stderr=DEVNULL, timeout=5).returncode == 0
            except (OSError, TimeoutExpired):
                continue
            if usable:
                print(f"Usando o ambiente de treinamento em {environment}.", flush=True)
                os.execv(str(python), [str(python), str(Path(__file__).resolve()), *sys.argv[1:]])
        packages = ", ".join(missing)
        raise SystemExit(f"Faltam {packages} no ambiente de treinamento do LarvaScan. "
                         "Instale treinamento/requisitos-local.txt no ambiente virtual do LarvaScan.")

    # O treinador e o avaliador pertencem ao projeto informado em tempo de execução.
    sys.path[:0] = [str(tools), str(tools / "deps" / "YOLOX")]
    return SimpleNamespace(
        trainer=import_module("treinar_local"),
        evaluator=import_module("avaliar_generalizacao"),
        np=import_module("numpy"),
        onnx=import_module("onnx"),
        ort=import_module("onnxruntime"),
        torch=import_module("torch"),
        image=import_module("PIL.Image"),
        enhance=import_module("PIL.ImageEnhance"),
    )


def group_examples(examples, positive):
    groups = defaultdict(list)
    for example in examples:
        if bool(example.boxes) == positive:
            groups[example.group].append(example)
    return groups


def tile(example, rng):
    """Use a escala dos recortes do detector e preserve caixas completas."""
    image = example.image
    side = rng.choice((640, 768, 960))
    width, height = min(side, image.width), min(side, image.height)
    if (width, height) == image.size:
        return image, example.boxes
    if example.boxes:
        _, x, y, w, h = rng.choice(example.boxes)
        left = max(0, min(round(x + w / 2 - width * rng.uniform(.25, .75)), image.width - width))
        top = max(0, min(round(y + h / 2 - height * rng.uniform(.25, .75)), image.height - height))
    else:
        left = rng.randint(0, image.width - width)
        top = rng.randint(0, image.height - height)
    right, bottom = left + width, top + height
    boxes = [(label, x - left, y - top, w, h) for label, x, y, w, h in example.boxes
             if left <= x and top <= y and x + w <= right and y + h <= bottom]
    if example.boxes and not boxes:
        return image, example.boxes
    return image.crop((left, top, right, bottom)), boxes


def training_input(example, rng, modules):
    image, boxes = tile(example, rng)
    scale = SIZE / max(image.size)
    width, height = (max(1, int(dimension * scale)) for dimension in image.size)
    resized = image.resize((width, height), modules.image.Resampling.BILINEAR)
    resized = modules.enhance.Brightness(resized).enhance(rng.uniform(.85, 1.15))
    resized = modules.enhance.Contrast(resized).enhance(rng.uniform(.88, 1.12))
    if rng.random() < .5:
        resized = resized.transpose(modules.image.Transpose.FLIP_LEFT_RIGHT)
        boxes = [(label, image.width - x - w, y, w, h) for label, x, y, w, h in boxes]

    np = modules.np
    pixels = np.full((3, SIZE, SIZE), 114, dtype=np.float32)
    pixels[:, :height, :width] = np.asarray(resized)[..., ::-1].transpose(2, 0, 1)
    targets = [(label, (x + w / 2) * scale, (y + h / 2) * scale, w * scale, h * scale)
               for label, x, y, w, h in boxes]
    return pixels, targets


def batch(positive_groups, negative_groups, hard_negatives, rng, modules):
    positive_sites = rng.sample(sorted(positive_groups), 2)
    negative_site = rng.choice(sorted(negative_groups))
    negative_pool = negative_groups[negative_site]
    if hard_negatives.get(negative_site) and rng.random() < .65:
        negative_pool = hard_negatives[negative_site]
    examples = [rng.choice(positive_groups[site]) for site in positive_sites]
    examples.append(rng.choice(negative_pool))
    rng.shuffle(examples)
    inputs = [training_input(example, rng, modules) for example in examples]
    np = modules.np
    arrays = np.stack([pixels for pixels, _ in inputs])
    labels = np.zeros((len(inputs), max(1, max(len(boxes) for _, boxes in inputs)), 5), dtype=np.float32)
    for i, (_, boxes) in enumerate(inputs):
        if boxes:
            labels[i, :len(boxes)] = boxes
    return modules.torch.from_numpy(arrays), modules.torch.from_numpy(labels)


def runtime(path, ort):
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    return ort.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])


def restore_convolutions(model, source, modules):
    # O exportador combina a normalização com os pesos e vieses da convolução.
    graph = modules.onnx.load(str(source)).graph
    constants = {tensor.name: modules.onnx.numpy_helper.to_array(tensor) for tensor in graph.initializer}
    for node in graph.node:
        if node.op_type == "Identity" and node.input[0] in constants:
            constants[node.output[0]] = constants[node.input[0]]
    layers = dict(model.named_modules())
    expected = {name for name, layer in layers.items() if isinstance(layer, modules.torch.nn.Conv2d)}
    restored = set()
    with modules.torch.no_grad():
        for node in graph.node:
            if node.op_type != "Conv":
                continue
            scope = []
            for part in node.name.strip("/").split("/")[:-1]:
                if scope and part.startswith(scope[-1] + "."):
                    scope[-1] = part
                else:
                    scope.append(part)
            name = ".".join(scope)
            if name not in expected or len(node.input) != 3:
                raise ValueError(f"Convolução incompatível com o modelo de treino: {node.name}.")
            layer = layers[name]
            weight, bias = (modules.torch.from_numpy(constants[key].copy()) for key in node.input[1:])
            layer.weight.copy_(weight)
            if layer.bias is not None:
                layer.bias.copy_(bias)
            else:
                bn = layers[name.removesuffix(".conv") + ".bn"]
                bn.weight.fill_(math.sqrt(1 + bn.eps))
                bn.bias.copy_(bias)
                bn.running_mean.zero_()
                bn.running_var.fill_(1)
            restored.add(name)
    if restored != expected:
        raise ValueError("O ONNX inicial não contém todas as convoluções esperadas.")

    x = modules.np.random.default_rng(9041).uniform(64, 184, (1, 3, SIZE, SIZE)).astype(modules.np.float32)
    session = runtime(source, modules.ort)
    output = session.run(["output"], {"images": x})[0]
    model.eval()
    model.head.decode_in_inference = True
    with modules.torch.inference_mode():
        restored_output = model(modules.torch.from_numpy(x)).numpy()
    modules.np.testing.assert_allclose(restored_output, output, rtol=.003, atol=.025)
    model.head.train()
    for layer in model.head.modules():
        if isinstance(layer, modules.torch.nn.BatchNorm2d):
            layer.eval()


def measure(path, examples, levels, modules):
    evaluator = modules.evaluator
    profile = evaluator.PROFILE[STAGE]
    session = runtime(path, modules.ort)
    counts = {level: Counter(caixas_revisadas=0, caixas_localizadas=0, negativos=0, negativos_com_alerta=0)
              for level in levels}
    for example in examples:
        scores, boxes = evaluator.infer(example.image, session, ("larva",))
        for level, count in counts.items():
            marks = evaluator.predictions(scores, boxes, level, profile)
            if example.boxes:
                count["caixas_revisadas"] += len(example.boxes)
                count["caixas_localizadas"] += len(evaluator.count_matches(marks, example.boxes, profile["iou"]))
            else:
                count["negativos"] += 1
                count["negativos_com_alerta"] += bool(marks)
    return counts


def checkpoint_rank(metrics, reference):
    recall = metrics["caixas_localizadas"] / metrics["caixas_revisadas"]
    false_alerts = metrics["negativos_com_alerta"] / metrics["negativos"]
    return (metrics["negativos_com_alerta"] <= reference["negativos_com_alerta"],
            recall - false_alerts, recall, -false_alerts)


def fit(args, modules, repository, weights, train, validation, output):
    trainer, evaluator, torch = modules.trainer, modules.evaluator, modules.torch
    torch.manual_seed(args.seed)
    torch.set_num_threads(args.threads)
    rng = Random(args.seed)
    positives = group_examples(train, positive=True)
    negatives = group_examples(train, positive=False)
    hard = defaultdict(list)
    reference_session = runtime(args.ativo, modules.ort)
    for site, examples in negatives.items():
        for example in examples:
            scores, boxes = evaluator.infer(example.image, reference_session, ("larva",))
            if evaluator.predictions(scores, boxes, args.limiar_ativo, evaluator.PROFILE[STAGE]):
                hard[site].append(example)
    del reference_session

    reference = measure(args.ativo, validation, (args.limiar_ativo,), modules)[args.limiar_ativo]
    weights = torch.load(weights, map_location="cpu", weights_only=True)
    model = trainer.make_model(repository, weights, STAGE)
    if args.inicio_onnx:
        restore_convolutions(model, args.inicio_onnx, modules)
        print("Pesos iniciais carregados com paridade numérica.", flush=True)
    neck = list(model.backbone.C3_p3.parameters())
    optimizer = torch.optim.AdamW([{"params": model.head.parameters()}, {"params": neck}],
                                  lr=.0011, weight_decay=.00035)
    best = None
    stagnant = 0
    history = []
    if args.inicio_onnx:
        initial_metrics = measure(args.inicio_onnx, validation, THRESHOLDS, modules)
        threshold = max(THRESHOLDS, key=lambda level: (checkpoint_rank(initial_metrics[level], reference), level))
        best = (checkpoint_rank(initial_metrics[threshold], reference), 0, threshold, initial_metrics[threshold])
        history.append({"passo": 0, "validacao": initial_metrics})
        shutil.copyfile(args.inicio_onnx, output / "larvas.onnx")
    unfreeze_at = max(2, args.passos // 3)
    windows = set(range(args.intervalo, args.passos + 1, args.intervalo)) | {args.passos}
    for step in range(1, args.passos + 1):
        train_neck = step >= unfreeze_at
        if step == unfreeze_at:
            for parameter in neck:
                parameter.requires_grad_(True)
        rate = .00018 + .00092 * (.5 + .5 * math.cos(math.pi * step / args.passos))
        if args.inicio_onnx:
            rate *= .2
        optimizer.param_groups[0]["lr"] = rate
        optimizer.param_groups[1]["lr"] = rate * .15
        images, targets = batch(positives, negatives, hard, rng, modules)
        optimizer.zero_grad(set_to_none=True)
        with torch.set_grad_enabled(train_neck):
            features = model.backbone(images)
        loss = model.head(features, targets, images)[0]
        if not torch.isfinite(loss):
            raise ValueError("A perda do treinamento deixou de ser finita.")
        loss.backward()
        torch.nn.utils.clip_grad_norm_(list(model.head.parameters()) + neck, 10)
        optimizer.step()

        if step not in windows:
            continue
        checkpoint = output / "em-avaliacao.onnx"
        trainer.export_model(deepcopy(model).eval(), STAGE, checkpoint)
        metrics = measure(checkpoint, validation, THRESHOLDS, modules)
        threshold = max(THRESHOLDS, key=lambda level: (checkpoint_rank(metrics[level], reference), level))
        rank = checkpoint_rank(metrics[threshold], reference)
        history.append({"passo": step, "validacao": metrics})
        print(f"Passo {step}/{args.passos}, limiar {threshold:.2f}, {dict(metrics[threshold])}", flush=True)
        if best is None or rank > best[0]:
            best = (rank, step, threshold, metrics[threshold])
            shutil.copyfile(checkpoint, output / "larvas.onnx")
            stagnant = 0
        else:
            stagnant += 1
            if stagnant >= args.paciencia:
                break

    _, step, threshold, chosen = best
    return dict(passo=step, limiar=threshold, validacao=chosen, validacao_ativa=reference,
                checkpoints=history, negativos_dificeis=sum(map(len, hard.values())))


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--projeto", type=Path, required=True, help="Projeto independente do LarvaScan.")
    parser.add_argument("--dados", type=Path, action="append", required=True, help="Pasta dados_locais. Pode ser repetida.")
    parser.add_argument("--ativo", type=Path, required=True, help="ONNX de larvas da versão ativa para comparação.")
    parser.add_argument("--inicio-onnx", type=Path, help="Candidato ONNX para ajuste fino.")
    parser.add_argument("--treino-inicial", type=Path, help="Relatório do candidato usado em --inicio-onnx.")
    parser.add_argument("--saida", type=Path, required=True, help="Novo diretório para o candidato e o relatório.")
    parser.add_argument("--validacao", action="append", required=True, metavar="GRUPO")
    parser.add_argument("--teste", action="append", required=True, metavar="GRUPO")
    parser.add_argument("--teste-controles", action="store_true",
                        help="Mede falsos alertas quando o teste inédito contém apenas controles revisados.")
    parser.add_argument("--reservar", action="append", default=[], metavar="GRUPO")
    parser.add_argument("--limiar-ativo", type=float, default=.27)
    parser.add_argument("--passos", type=int, default=150)
    parser.add_argument("--intervalo", type=int, default=40)
    parser.add_argument("--paciencia", type=int, default=2)
    parser.add_argument("--threads", type=int, default=3)
    parser.add_argument("--seed", type=int, default=7741)
    args = parser.parse_args()
    if (not 0 < args.limiar_ativo <= 1
            or min(args.passos, args.intervalo, args.paciencia, args.threads) < 1):
        parser.error("Use um limiar entre 0 e 1 e parâmetros de execução positivos.")
    if set(args.validacao) & set(args.teste):
        parser.error("Os grupos de validação e teste devem ser distintos.")
    if bool(args.treino_inicial) != bool(args.inicio_onnx):
        parser.error("Informe --inicio-onnx e --treino-inicial juntos.")
    if args.saida.exists():
        parser.error("Informe um diretório de saída novo.")
    return args


def main():
    args = parse_args()
    project = args.projeto.resolve()
    tools = project / "treinamento"
    repository = tools / "deps" / "YOLOX"
    weights = tools / "deps" / "yolox_nano.pth"
    modules = load_training_modules(project)
    trainer = modules.trainer

    validation_groups, test_groups = set(args.validacao), set(args.teste)
    if args.inicio_onnx:
        initial = json.loads(args.treino_inicial.read_text(encoding="utf-8"))
        if initial["sha256_candidato"] != sha256(args.inicio_onnx.read_bytes()).hexdigest():
            raise ValueError("O relatório inicial corresponde a outro ONNX.")
        prior_groups = (set(initial["treino"]) | set(initial["grupos_validacao"]) |
                        set(initial["grupos_teste"]) | set(initial.get("grupos_iniciais", [])))
        if test_groups & prior_groups:
            raise ValueError("Separe OS inéditas para testar o ajuste fino.")
    held_back = validation_groups | test_groups | set(args.reservar)
    reviewed = []
    contextual = []
    for source in args.dados:
        held_back.update(trainer.reserved_groups(source))
        reviewed.extend(trainer.load_examples(source, augment_larvas=False)[STAGE])
        contextual.extend(sample for sample in trainer.load_examples(source)[STAGE]
                          if sample.boxes and max(sample.image.size) >= 360)
    training = [row for row in reviewed + contextual if row.group not in held_back]
    validation = [row for row in reviewed if row.group in validation_groups]
    test = [row for row in reviewed if row.group in test_groups]
    for examples, groups in ((validation, validation_groups), (test, test_groups)):
        if groups != {row.group for row in examples} or all(row.boxes for row in examples):
            raise ValueError("Cada conjunto de avaliação precisa de grupos e negativos revisados.")
    if not any(row.boxes for row in validation):
        raise ValueError("A validação precisa de positivos e negativos revisados.")
    if args.teste_controles == any(row.boxes for row in test):
        raise ValueError("O teste exige positivos revisados, salvo no modo --teste-controles com apenas negativos.")
    if len(group_examples(training, True)) < 2 or not group_examples(training, False):
        raise ValueError("O treino exige positivos de ao menos dois locais e negativos revisados.")

    args.saida.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".larvascan-", dir=args.saida.parent) as directory:
        stage = Path(directory)
        trained = fit(args, modules, repository, weights, training, validation, stage)
        active_test = measure(args.ativo, test, (args.limiar_ativo,), modules)[args.limiar_ativo]
        candidate = stage / "larvas.onnx"
        candidate_test = measure(candidate, test, (trained["limiar"],), modules)[trained["limiar"]]
        report = dict(estado="candidato", resolucao=SIZE, seed=args.seed, treino=Counter(row.group for row in training),
                      grupos_reservados=sorted(held_back), grupos_validacao=sorted(validation_groups),
                      grupos_teste=sorted(test_groups), teste_apenas_controles=args.teste_controles,
                      selecao=trained, teste_ativo=active_test,
                      limiar_ativo=args.limiar_ativo, teste_candidato=candidate_test,
                      sha256_ativo=sha256(args.ativo.read_bytes()).hexdigest(),
                      sha256_candidato=sha256(candidate.read_bytes()).hexdigest())
        if args.inicio_onnx:
            report["sha256_inicio"] = initial["sha256_candidato"]
            report["grupos_iniciais"] = sorted(prior_groups)
        result = stage / "resultado"
        result.mkdir(mode=0o700)
        candidate.rename(result / candidate.name)
        (result / "treino.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        result.rename(args.saida)
    print(f"Resultado em {args.saida / 'treino.json'}", flush=True)


if __name__ == "__main__":
    main()
