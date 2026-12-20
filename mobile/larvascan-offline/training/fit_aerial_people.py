"""Fit the aerial person detector on frozen Mayaku features.

Run from mobile/larvascan-offline with a scratch directory outside the assets.

    python training/fit_aerial_people.py .local .local/people-fit

The reference run used Python 3.12, numpy 2.2.6, opencv-python-headless
4.12.0.88, onnx 1.18.0, onnxruntime 1.20.0 and torch 2.8.0 on Apple MPS.
CPU training is supported. Results can vary across backends and versions.
The output directory holds training.npy (about 3.7 GiB) and two sets of checkpoints.
"""

import argparse
import csv
import hashlib
from pathlib import Path

import cv2
import numpy as np
import onnx
import onnxruntime as ort
import torch
from torch import nn
from torch.nn import functional as F


BASE_MODEL = Path(__file__).resolve().parents[1] / "src/main/assets/veiculos/aereo.onnx"
BASE_SHA256 = "24974df627b07fdfc5fbbfed448b407dcbf177878192e07f9744071ecb0ca9b2"
DATASETS = ("people-data", "people-urban", "people-nature")
SIDE = 192
GRID = SIDE // 8
FEATURES = 416
OUTPUTS = 4 * 5
CROPS = {"dev": 28, "more": 16}
EPOCHS = 24


def verify_training_files(paths):
    """Check the exact development images and labels before building the cache."""
    manifest = Path(__file__).with_name("people-splits.csv")
    expected = {}
    with manifest.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["split"] not in CROPS:
                continue
            key = (row["dataset"], row["split"], row["basename"])
            if key in expected:
                raise ValueError(f"Duplicate training entry in {manifest} for {key}")
            expected[key] = row

    for image in paths:
        key = (image.parent.parent.name, image.parent.name, image.stem)
        row = expected.pop(key, None)
        if row is None:
            raise ValueError(f"Image outside the recorded training set: {image}")
        for path, field in ((image, "jpeg_sha256"), (image.with_suffix(".txt"), "txt_sha256")):
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if digest != row[field]:
                raise ValueError(f"SHA-256 mismatch for {path} against {manifest}")
    if expected:
        raise ValueError(f"Missing training image for {next(iter(expected))}")


def training_images(root):
    """Repeatable ordering and per-split random seeds used when caching features."""
    groups = []
    for split, crops in CROPS.items():
        for dataset in DATASETS:
            paths = sorted((root / dataset / split).glob("*.jpg"))
            groups.append((paths, crops))
    verify_training_files([p for paths, _ in groups for p in paths])
    return groups


def annotations(image):
    """Each JPEG has a YOLO text file, empty for a negative image."""
    path = image.with_suffix(".txt")
    if not path.read_text(encoding="utf-8").strip():
        return np.empty((0, 4))
    rows = np.loadtxt(path, ndmin=2)
    if rows.shape[1] != 5 or not np.all(rows[:, 0] == 0):
        raise ValueError(f"Expected class 0 and normalized center, width and height in {path}")
    return rows[:, 1:]


def backbone(base, width, height):
    """Keep only the first three feature scales from the checked Mayaku graph."""
    if hashlib.sha256(base.read_bytes()).hexdigest() != BASE_SHA256:
        raise ValueError("Unexpected Mayaku graph")
    model = onnx.load(base)
    graph = model.graph
    dims = graph.input[0].type.tensor_type.shape.dim
    dims[2].dim_value, dims[3].dim_value = height, width
    del graph.value_info[:]
    del graph.output[:]
    del graph.node[64:]
    used = {key for node in graph.node for key in node.input}
    for i in range(len(graph.initializer) - 1, -1, -1):
        if graph.initializer[i].name not in used:
            del graph.initializer[i]
    for index, channels, stride in [(17, 32, 4), (40, 96, 8), (63, 192, 16)]:
        name = graph.node[index].output[0]
        shape = [1, channels, height // stride, width // stride]
        graph.output.append(onnx.helper.make_tensor_value_info(name, onnx.TensorProto.FLOAT, shape))
    return model


def encoder(base):
    model = backbone(base, SIDE, SIDE)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.log_severity_level = 3
    return ort.InferenceSession(
        model.SerializeToString(), options, providers=["CPUExecutionProvider"]
    )


def encode(session, crop):
    # Reproduce the RGB565 preview using the high bits of each component.
    rgb = crop[:, :, ::-1].copy()
    rgb &= np.uint8([248, 252, 248])
    rgb |= rgb >> np.uint8([5, 6, 5])
    tensor = np.ascontiguousarray(rgb.transpose(2, 0, 1)[None] / np.float32(255))
    fine, coarse, deep = session.run(None, {"images": tensor})
    # Pack each 2x2 block into channels to align all three maps at stride 8.
    fine = fine.reshape(32, GRID, 2, GRID, 2).transpose(0, 2, 4, 1, 3)
    fine = fine.reshape(1, 128, GRID, GRID)
    deep = deep.repeat(2, axis=2).repeat(2, axis=3)
    return np.concatenate([fine, coarse, deep], axis=1)[0]


def generate(image, labels, rng):
    """Apply the same random affine transform to the crop and its boxes."""
    height, width = image.shape[:2]
    frame_size = np.array([width, height])
    centers = labels[:, :2] * frame_size
    sizes = labels[:, 2:] * frame_size
    base = min(1280 / width, 736 / height)
    angle = rng.uniform(-4, 4) if rng.uniform() < 0.4 else 0
    if rng.uniform() < 0.06:
        angle += rng.choice([90, -90, 180])
    zoom = rng.uniform(-0.45, 0.86) if rng.uniform() < 0.66 else rng.uniform(-0.09, 0.08)
    ratio = base * np.exp(zoom)

    if len(centers) and rng.uniform() < 0.80:
        center = centers[rng.integers(len(centers))] + rng.uniform(-0.39, 0.39, 2) * SIDE / ratio
    else:
        center = rng.random(2) * frame_size
    margin = SIDE / (2 * ratio)
    low = np.minimum(margin, frame_size / 2)
    high = np.maximum(frame_size / 2, frame_size - margin)
    center = np.clip(center, low, high)
    matrix = cv2.getRotationMatrix2D(tuple(center), float(angle), ratio)
    # Simulate different camera angles and apparent aspect ratios. Keep the
    # crop centered when scaling one axis more strongly than the other.
    if rng.uniform() < 0.65:
        stretch = np.exp(rng.uniform(-0.28, 0.39))
        matrix[0] /= stretch
        matrix[1] *= stretch
        matrix[:, 2] = center - matrix[:, :2] @ center
    matrix[:, 2] += SIDE / 2 - center
    if rng.uniform() < 0.5:
        matrix[0] *= -1
        matrix[0, 2] += SIDE

    crop = cv2.warpAffine(image, matrix, (SIDE, SIDE), borderValue=(114, 114, 114))
    if rng.uniform() < 0.55:
        crop = cv2.convertScaleAbs(crop, alpha=rng.uniform(0.70, 1.27), beta=rng.uniform(-15, 16))
    if rng.uniform() < 0.25:
        crop = cv2.GaussianBlur(crop, (3, 3), rng.uniform(0.32, 0.8))
    if rng.uniform() < 0.20:
        crop = cv2.addWeighted(crop, 1.48, cv2.GaussianBlur(crop, (3, 3), 0.7), -0.48, 0)

    centers = centers @ matrix[:, :2].T + matrix[:, 2]
    sizes = sizes @ np.abs(matrix[:, :2]).T
    return crop, np.hstack([centers, sizes])


def truth(labels):
    """Encode objectness, center offsets and log sizes on a stride-4 grid."""
    target = np.zeros((SIDE // 4, SIDE // 4, 5), np.float32)
    for x, y, w, h in labels:
        if min(w, h) < 2.0 or not (0 <= x < SIDE and 0 <= y < SIDE):
            continue
        cx, cy = x / 4 - 0.5, y / 4 - 0.5
        for u in {int(np.floor(cx)), int(np.ceil(cx))}:
            for v in {int(np.floor(cy)), int(np.ceil(cy))}:
                if not (0 <= u < SIDE // 4 and 0 <= v < SIDE // 4):
                    continue
                if max(abs(u - cx), abs(v - cy)) < 0.89:
                    target[v, u] = [1, cx - u, cy - v, np.log(w / 10), np.log(h / 14)]
    # Four subcells per stride-8 location, in row-major order, five values each.
    packed = target.reshape(GRID, 2, GRID, 2, 5).transpose(1, 3, 4, 0, 2)
    return packed.reshape(OUTPUTS, GRID, GRID)


def collect(root, base, cache_path):
    cv2.setNumThreads(1)
    session = encoder(base)
    groups = training_images(root)
    count = sum(len(paths) * crops for paths, crops in groups)
    cache = np.lib.format.open_memmap(
        cache_path, mode="w+", dtype=np.float16,
        shape=(count, FEATURES + OUTPUTS, GRID, GRID),
    )
    index = 0
    for paths, crops in groups:
        rng = np.random.default_rng(8401)
        for i, path in enumerate(paths):
            if i % 10 == 0:
                print(f"Encoding image {i + 1}/{len(paths)} {path.name}", flush=True)
            image = cv2.imread(str(path))
            if image is None:
                raise ValueError(f"Cannot read {path}")
            labels = annotations(path)
            for _ in range(crops):
                crop, boxes = generate(image, labels, rng)
                cache[index, :FEATURES] = encode(session, crop)
                cache[index, FEATURES:] = truth(boxes)
                index += 1
    cache.flush()
    # The first head uses the original nature data. Only the second adds the last
    # group, the additional HERIDAL images. Both runs reuse the cached features.
    return count - len(groups[-1][0]) * groups[-1][1]


def head():
    """Build the network shared by training and ONNX export."""
    return nn.Sequential(
        nn.BatchNorm2d(FEATURES),
        nn.Conv2d(FEATURES, 64, 1, bias=False),
        nn.BatchNorm2d(64),
        nn.ReLU(),
        nn.Conv2d(64, 48, 3, padding=1, bias=False),
        nn.BatchNorm2d(48),
        nn.ReLU(),
        nn.Conv2d(48, 32, 3, padding=1, bias=False),
        nn.BatchNorm2d(32),
        nn.ReLU(),
        nn.Conv2d(32, OUTPUTS, 1),
    )


def detection_loss(predictions, targets):
    predictions = predictions.reshape(-1, 5, GRID, GRID)
    targets = targets.reshape(-1, 5, GRID, GRID)
    positives = targets[:, :1]
    logits = predictions[:, :1]
    focal = F.binary_cross_entropy_with_logits(logits, positives, reduction="none")
    focal = focal * (positives - logits.sigmoid()).square()
    regression = F.smooth_l1_loss(
        predictions[:, 1:], targets[:, 1:], beta=0.15, reduction="none"
    )
    return (focal.sum() + 0.78 * (regression * positives).sum()) / positives.sum().clamp_min(1)


def train(cache_path, out, first_count=None):
    first = first_count is not None
    out = out / ("initial" if first else "expanded")
    out.mkdir(exist_ok=True)
    torch.set_num_threads(3)
    torch.manual_seed(29)
    net = head()
    with torch.no_grad():
        net[-1].bias.view(4, 5)[:, 0] = -4.0
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    net = net.to(device)
    data = torch.from_numpy(np.load(cache_path, mmap_mode="c"))
    if first:
        data = data[:first_count]
    print(f"Training on {device} with {len(data)} crops", flush=True)
    optimizer = torch.optim.AdamW(net.parameters(), lr=0.002 if first else 0.0013)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, EPOCHS, eta_min=0.00009)
    for epoch in range(1, EPOCHS + 1):
        net.train()
        losses = []
        for indices in torch.randperm(len(data)).split(32 if first else 48):
            batch = data[indices].to(device, dtype=torch.float32)
            loss = detection_loss(net(batch[:, :FEATURES]), batch[:, FEATURES:])
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            if not first:
                torch.nn.utils.clip_grad_norm_(net.parameters(), 5.0)
            optimizer.step()
            losses.append(loss.detach())
        scheduler.step()
        print(f"Epoch {epoch}/{EPOCHS} loss {torch.stack(losses).mean().item():.4f}", flush=True)
        if epoch % 8 == 0:
            torch.save(net.state_dict(), out / f"head{epoch}.pt")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("data", type=Path, help="Root containing people-data, people-urban and people-nature")
    parser.add_argument("out", type=Path, help="Scratch directory for the feature cache and checkpoints")
    parser.add_argument("--base", type=Path, default=BASE_MODEL, help="Frozen aerial ONNX model")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    cache = args.out / "training.npy"
    first_count = collect(args.data, args.base, cache)
    train(cache, args.out, first_count)
    train(cache, args.out)


if __name__ == "__main__":
    main()
