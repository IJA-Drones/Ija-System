"""Store only the fitted output rows. Require an exact match before packaging."""
from pathlib import Path
import hashlib
import json
import numpy as np
import onnx
from onnx import numpy_helper


def sha(data):
    return hashlib.sha256(data).hexdigest()


def patch(source, profile):
    if sha(source) != profile["source"]:
        raise ValueError("O modelo de origem mudou. Revalide o ajuste local.")
    model = onnx.load_from_string(source)
    params = {t.name: t for t in model.graph.initializer}
    for name, row in profile["rows"].items():
        param = params[name]
        values = numpy_helper.to_array(param).copy()
        values[:1] = np.asarray(row, dtype=values.dtype).reshape(values[:1].shape)
        param.CopyFrom(numpy_helper.from_array(values, name))
    onnx.checker.check_model(model)
    updated = model.SerializeToString()
    if sha(updated) != profile["result"] or sha(updated) == sha(source):
        raise ValueError("Os pesos atualizados divergem da versão avaliada")
    return updated


def tuned(path, key):
    cfg = Path(__file__).with_name("heads-094.json")
    return patch(path.read_bytes(), json.loads(cfg.read_text())[key])


def export(folder):
    out = {}
    for key, scale in (("larvas", "1.0-1.0"), ("pessoas", "0.1-1.0")):
        source = (folder / f"{key}.onnx").read_bytes()
        result = (folder / f"{key}-heads/{key}-{scale}.onnx").read_bytes()
        base = onnx.load_from_string(source)
        trained = onnx.load_from_string(result)
        assert trained.graph.node == base.graph.node
        original = {p.name: numpy_helper.to_array(p) for p in base.graph.initializer}
        rows = {}
        for tensor in trained.graph.initializer:
            values = numpy_helper.to_array(tensor)
            prev = original[tensor.name]
            if np.array_equal(prev, values):
                continue
            assert tensor.name.startswith("head.obj_preds." if key == "larvas" else "head.gfl_cls.")
            assert np.array_equal(prev[1:], values[1:]) and np.isfinite(values).all()
            rows[tensor.name] = values[:1].ravel().tolist()
        out[key] = dict(source=sha(source), result=sha(result), rows=rows)
        assert patch(source, out[key]) == result
        print(key, len(rows), sha(result))
    Path(__file__).with_name("heads-094.json").write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    import sys
    export(Path(sys.argv[1]))
