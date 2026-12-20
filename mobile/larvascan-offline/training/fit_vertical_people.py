"""Adapt the two aerial person heads to nearly vertical views.

Run after fit_aerial_people.py with the same data and output directories.
The cache occupies about 1.9 GiB. Neither evaluation images nor previous
frames are used as training inputs. The original checkpoints stay intact.
"""
import argparse
import csv
import hashlib
from pathlib import Path

import cv2
import numpy as np
import torch

from export_aerial_people import export
from fit_aerial_people import (
    BASE_MODEL, FEATURES, GRID, OUTPUTS, SIDE, annotations, detection_loss,
    encode, encoder, head, training_images, truth,
)


def augment(image, labels, rng):
    h, w = image.shape[:2]
    extent = np.array([w, h])
    size = labels[:, 2:] * extent
    centers = labels[:, :2] * extent
    # Project the person's footprint as an ellipse so a diagonal rotation
    # does not inflate the target by sqrt(2).
    scale = min(1216 / w, 688 / h) * np.exp(rng.uniform(-.50, .58))
    roll = rng.uniform(-180, 180)
    if len(labels) and rng.random() < .80:
        center = centers[rng.integers(len(labels))] + rng.uniform(-.4, .4, 2) * SIDE / scale
    else:
        center = extent * rng.random(2)
    margin = np.minimum(extent / 2, SIDE * .62 / scale)
    center = np.clip(center, margin, extent - margin)
    affine = cv2.getRotationMatrix2D(tuple(center), roll, scale)[:, :2]
    affine[:, 1] *= np.exp(rng.uniform(-.30, .09))
    if rng.random() < .5:
        affine[0] *= -1
    offset = SIDE / 2 - affine @ center
    crop = cv2.warpAffine(image, np.column_stack((affine, offset)), (SIDE, SIDE),
                          borderValue=(114, 114, 114))
    crop = cv2.convertScaleAbs(crop, alpha=rng.uniform(.70, 1.26), beta=rng.uniform(-22, 25))
    blur = cv2.GaussianBlur(crop, (3, 3), rng.uniform(.55, 1.1))
    sharpening = rng.uniform(-.85, .90)
    crop = cv2.addWeighted(crop, 1 + sharpening, blur, -sharpening, 0)
    if rng.random() < .3:
        quality = int(rng.integers(55, 93))
        crop = cv2.imdecode(cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, quality])[1], 1)
    centers = centers @ affine.T + offset
    size = np.sqrt((size ** 2) @ (affine ** 2).T)
    return crop, np.column_stack((centers, size))


def crops_for(path):
    if path.name.startswith("K01"):
        return 32
    if path.name.startswith("K03"):
        return 20
    if path.name.startswith("train"):
        return 7
    return 6 if path.parent.name == "dev" else 0


def selection(root):
    pairs = [(p, crops_for(p)) for paths, _ in training_images(root) for p in paths if crops_for(p)]
    manifest = Path(__file__).with_name("vertical-splits.csv")
    with manifest.open(encoding="utf-8", newline="") as stream:
        rows = [row for row in csv.DictReader(stream) if row["split"] == "dev"]
    if len(rows) != 53 or len({r["stem"] for r in rows}) != len(rows):
        raise ValueError("Unexpected training set")
    for row in sorted(rows, key=lambda r: r["stem"] + ".jpg"):
        image = root / "nadir-external" / "dev" / (row["stem"] + ".jpg")
        for path, field in ((image, "jpeg_sha256"), (image.with_suffix(".txt"), "yolo_sha256")):
            if hashlib.sha256(path.read_bytes()).hexdigest() != row[field]:
                raise ValueError(f"Unexpected data in {path}")
        pairs.append((image, 24))
    return pairs


def collect(root, cache_path):
    cv2.setNumThreads(1)
    session = encoder(BASE_MODEL)
    pairs = selection(root)
    count = sum(n for _, n in pairs)
    print(f"Encoding {count} crops from {len(pairs)} images", flush=True)
    cache = np.lib.format.open_memmap(
        cache_path, mode="w+", dtype=np.float16, shape=(count, FEATURES + OUTPUTS, GRID, GRID)
    )
    rng = np.random.default_rng(1621)
    i = 0
    for path, n in pairs:
        image = cv2.imread(str(path))
        labels = annotations(path)
        for _ in range(n):
            crop, boxes = augment(image, labels, rng)
            cache[i, :FEATURES] = encode(session, crop)
            cache[i, FEATURES:] = truth(boxes)
            i += 1
    cache.flush()


def adapt(cache_path, initial, dest):
    torch.set_num_threads(3)
    torch.manual_seed(29)
    net = head()
    net.load_state_dict(torch.load(initial, map_location="cpu", weights_only=True))
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    net = net.to(device)
    data = torch.from_numpy(np.load(cache_path, mmap_mode="c"))
    optimizer = torch.optim.AdamW(net.parameters(), lr=.00062)
    # The validated checkpoint is epoch 4 of a 12-epoch cosine schedule.
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, 12, eta_min=.00007)
    for epoch in range(1, 5):
        net.train()
        losses = []
        for indices in torch.randperm(len(data)).split(48):
            batch = data[indices].to(device, dtype=torch.float32)
            loss = detection_loss(net(batch[:, :FEATURES]), batch[:, FEATURES:])
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 5.0)
            optimizer.step()
            losses.append(loss.detach())
        scheduler.step()
        print(f"{dest.name} epoch {epoch} loss {torch.stack(losses).mean().item():.4f}", flush=True)
    torch.save(net.state_dict(), dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    cache = args.out / "vertical.npy"
    checkpoints = []
    collect(args.data, cache)
    for name in ("initial", "expanded"):
        checkpoint = args.out / name / "vertical.pt"
        adapt(cache, args.out / name / "head24.pt", checkpoint)
        checkpoints.append(checkpoint)
    export(BASE_MODEL, checkpoints, args.out / "pessoas-vertical.onnx")
