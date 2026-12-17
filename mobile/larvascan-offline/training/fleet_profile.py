"""Generate the internal visual profile. Inputs and per-vehicle data stay outside version control."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import secrets
import struct

import cv2
import numpy as np
import onnxruntime as ort


def describe(net, path, box):
    image = cv2.imread(str(path))
    l, t, r, b = box
    if image is None or not (0 <= l < r <= image.shape[1] and 0 <= t < b <= image.shape[0]):
        raise ValueError("Recorte inválido")
    pixels = cv2.resize(image[t:b,l:r], (224,224)).astype(np.float32)[:,:,::-1] / 255
    pixels = (pixels - np.float32([.485,.456,.406])) / np.float32([.229,.224,.225])
    _, features = net.run(None, {"input":pixels.transpose(2,0,1)[None]})
    norm = np.linalg.norm(features[0])
    if not norm > 0 or features.shape != (1,2048):
        raise ValueError("Vetor inválido")
    return (features[0]/norm).astype(">f4").tobytes()


def field(value):
    data = value.encode("ascii")
    return struct.pack(">H",len(data)) + data


def pack(config, base, model, out):
    legacy = base.read_bytes()
    count = struct.unpack(">I",legacy[52:56])[0]
    if legacy[:4] != b"IJA1" or len(legacy) != 56 + count * 8192:
        raise ValueError("Perfil anterior inválido")
    with (config/"frota.csv").open(encoding="utf-8-sig") as f:
        vehicles = list(csv.DictReader(f,delimiter=";"))
    if not 1 <= len(vehicles) <= 32:
        raise ValueError("Quantidade de veículos inválida")
    salts = config/"sais.bin"
    if not salts.exists():
        salts.write_bytes(secrets.token_bytes(16*len(vehicles)))
    raw = salts.read_bytes()
    if len(raw) != len(vehicles)*16:
        raise ValueError("Conferir sais do cadastro")
    buf = bytearray(b"IJA2"+struct.pack(">i",len(vehicles)))
    seen = set()
    for n,vehicle in enumerate(vehicles):
        text = vehicle["Placa"].strip().upper()
        if text in seen or not re.fullmatch("[A-Z]{3}[0-9][0-9A-Z][0-9]{2}",text):
            raise ValueError("Placa repetida ou inválida")
        seen.add(text)
        salt = raw[n*16:n*16+16]
        buf += field(vehicle["Modelo"])+field(text[-3:])+salt
        buf += hashlib.sha256(salt+text.encode("ascii")).digest()
    if not any(hashlib.sha256(legacy[4:20]+v.encode("ascii")).digest()==legacy[20:52] for v in seen):
        raise ValueError("O cadastro não inclui o veículo de origem")
    extra = json.loads((config/"referencias.json").read_text())
    if count + len(extra) > 32:
        raise ValueError("Limite de referências")
    buf += struct.pack(">ii",count+len(extra),count)
    buf += legacy[56:]
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    net = ort.InferenceSession(str(model),opts,providers=["CPUExecutionProvider"])
    for name, box in extra:
        buf += describe(net, config/name, box)
    out.write_bytes(buf)
    print("Veículos",len(vehicles),"referências",count+len(extra),"SHA256",hashlib.sha256(buf).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ("config","base","model","out"):
        parser.add_argument(key,type=Path)
    opts = parser.parse_args()
    pack(opts.config,opts.base,opts.model,opts.out)
