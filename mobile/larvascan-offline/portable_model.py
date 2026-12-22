"""Export the current larval YOLOX head without ScatterND for Android OpenCV DNN."""
from pathlib import Path
import sys

def dynamic_yunet(source):
    """Expose variable height and grid sizes without changing the detector graph."""
    import onnx
    model = onnx.load_from_string(source)
    graph = model.graph
    dims = graph.input[0].type.tensor_type.shape.dim
    if [d.dim_value for d in dims] != [1, 3, 640, 640] or len(graph.output) != 12:
        raise ValueError("Entrada do YuNet incompatível")
    dims[2].dim_param = "height"
    for output in graph.output:
        name, stride = output.name.split("_")
        stride = int(stride)
        channels = {"cls": 1, "obj": 1, "bbox": 4, "kps": 10}[name]
        dims = output.type.tensor_type.shape.dim
        if stride not in (8, 16, 32) or [d.dim_value for d in dims] != [1, (640 // stride)**2, channels]:
            raise ValueError("Saída do YuNet incompatível")
        dims[1].dim_param = f"points_{stride}"
    # The internal shape hints also assume a square. ORT can infer them.
    del graph.value_info[:]
    onnx.checker.check_model(model)
    return model.SerializeToString()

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
