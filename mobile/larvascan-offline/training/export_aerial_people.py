"""Export a single lightweight detector for aerial images using frozen Mayaku layers."""
import argparse
import hashlib
from pathlib import Path

import numpy as np
import onnx
from onnx import helper, numpy_helper, TensorProto
import onnxruntime as ort
import torch


def attach(model, state, features, prefix):
    graph = model.graph
    fine, mid, deep = features
    def const(name, values):
        name = prefix + name
        graph.initializer.append(numpy_helper.from_array(np.asarray(values), name))
        return name

    def op(kind, name, *inputs, **kwargs):
        name = prefix + name
        graph.node.append(helper.make_node(kind, inputs, [name], name=name, **kwargs))
        return name

    def get(i, key):
        return state[f"{i}.{key}"].numpy()

    def affine(i):
        scale = get(i, "weight") / np.sqrt(get(i, "running_var") + 1e-5)
        return scale, get(i, "bias") - scale * get(i, "running_mean")

    # Fold batch normalization into convolutions to save on-device memory.
    for i in (1, 4, 7, 10):
        w = get(i, "weight").copy()
        b = get(i, "bias").copy() if i == 10 else np.zeros(w.shape[0], np.float32)
        if i == 1:
            scale, offset = affine(0)
            b += w[:, :, 0, 0] @ offset
            w *= scale[None, :, None, None]
        if i != 10:
            scale, offset = affine(i + 1)
            w *= scale[:, None, None, None]
            b = b * scale + offset
        if i == 1:
            # Apply each part of the projection at native resolution. Avoid a
            # large intermediate tensor containing all 416 channels.
            a = op("Conv", "fine", fine, const("fine_w", w[:, :128].reshape(-1, 32, 2, 2)),
                   const("bias", b), strides=[2, 2])
            m = op("Conv", "mid", mid, const("mid_w", w[:, 128:224]))
            d = op("Conv", "deep", deep, const("deep_w", w[:, 224:]))
            d = op("Resize", "up", d, "", const("scale", np.array([1, 1, 2, 2], np.float32)),
                   mode="nearest", coordinate_transformation_mode="asymmetric", nearest_mode="floor")
            x = op("Add", "fuse", op("Add", "local", a, m), d)
        else:
            pad = w.shape[2] // 2
            x = op("Conv", f"conv{i}" if i != 10 else "small", x,
                   const(f"w{i}", w), const(f"b{i}", b), pads=[pad] * 4)
        if i != 10:
            x = op("Relu", f"relu{i}", x)
    return x


def export(base_path, checkpoints, dest, width=1216, height=688):
    from fit_aerial_people import head, backbone

    model = backbone(base_path, width, height)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    original = ort.InferenceSession(model.SerializeToString(), options, providers=["CPUExecutionProvider"])
    graph = model.graph
    features = [v.name for v in graph.output]
    del graph.output[:]
    outputs, heads = [], []
    # Both heads use the same three feature maps. The expensive encoder runs once.
    for i, checkpoint in enumerate(checkpoints):
        state = torch.load(checkpoint, map_location="cpu", weights_only=True)
        net = head()
        net.load_state_dict(state)
        heads.append(net.eval())
        outputs.append(attach(model, state, features, f"people/{i}/"))
    graph.node.append(helper.make_node("Concat", outputs, ["people/small"], axis=1))
    graph.output.append(helper.make_tensor_value_info(
        "people/small", TensorProto.FLOAT, [1, 40, height // 8, width // 8]))
    onnx.checker.check_model(model)
    fused = ort.InferenceSession(model.SerializeToString(), options, providers=["CPUExecutionProvider"])
    frame = np.random.default_rng(17).random((1, 3, height, width), dtype=np.float32)
    a, b, c = original.run(None, {"images": frame})
    a = a.reshape(1, 32, height // 8, 2, width // 8, 2).transpose(0, 1, 3, 5, 2, 4).reshape(1, 128, height // 8, width // 8)
    c = c.repeat(2, axis=2).repeat(2, axis=3)
    with torch.no_grad():
        inputs = torch.from_numpy(np.concatenate([a, b, c], axis=1))
        expected = torch.cat([net(inputs) for net in heads], dim=1).numpy()
    actual = fused.run(["people/small"], {"images": frame})[0]
    np.testing.assert_allclose(actual, expected, atol=1e-4, rtol=1e-4)
    data = model.SerializeToString()
    dest.write_bytes(data)
    print(dest, len(data), hashlib.sha256(data).hexdigest())


if __name__ == "__main__":
    assets = Path(__file__).resolve().parents[1] / "src/main/assets"
    parser = argparse.ArgumentParser()
    parser.add_argument("checkpoints", type=Path, nargs=2, metavar="checkpoint")
    parser.add_argument("--base", type=Path, default=assets / "veiculos/aereo.onnx")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    export(args.base, args.checkpoints, args.out)
