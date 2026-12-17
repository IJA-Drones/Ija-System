"""Export the current larval YOLOX head without ScatterND for Android OpenCV DNN."""
from pathlib import Path
import sys

def portable(larvae, areas):
    import onnx
    import numpy as np
    import onnxruntime as ort
    m = onnx.load_from_string(larvae)
    if m.graph.node[-1].op_type == "Concat":
        return larvae
    # Both exports use 640x640 inputs, identical grid/stride decoding, and different class counts.
    # Keep every learned tensor of the larval net. Replace only coordinate decoding after the grid.
    reference = onnx.load_from_string(areas)
    def head(g):
        return next(i for i,n in enumerate(g.node) if n.name == "/head/Cast")+1
    suffix = list(reference.graph.node)[head(reference.graph):]
    assert m.graph.node[-1].op_type == "ScatterND" and suffix[-1].op_type == "Concat"
    assert all(n.op_type in {"Constant","Slice","Add","Mul","Exp","Concat"} for n in suffix)
    del m.graph.node[head(m.graph):]
    m.graph.node.extend(suffix)
    used = {i for n in m.graph.node for i in n.input}
    for item in list(m.graph.initializer):
        if item.name not in used:
            m.graph.initializer.remove(item)
    onnx.checker.check_model(m)
    output = m.SerializeToString()
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    run = lambda content: ort.InferenceSession(content, options, providers=["CPUExecutionProvider"])
    a,b = run(larvae),run(output)
    for seed in (17,42):
        pixel = np.random.default_rng(seed).integers(0,256,(1,3,640,640)).astype(np.float32)
        original = a.run(None,{"images":pixel})[0]
        rewritten = b.run(None,{"images":pixel})[0]
        np.testing.assert_allclose(original,rewritten,rtol=1.e-5,atol=1.e-5)
    return output
