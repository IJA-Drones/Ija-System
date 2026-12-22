"""Compact the ZEDEDA ResNet for the offline Android test build."""
import hashlib
from pathlib import Path
import sys

def compact(source, target):
    from onnxruntime.quantization import quantize_dynamic, QuantType
    if hashlib.sha256(source.read_bytes()).hexdigest() != "242ae51f5e3168d196df19808aa4feb9f47699f5cd0d7070a056af77f8680815":
        raise ValueError("Classificador de origem diferente do avaliado")
    quantize_dynamic(str(source), str(target), weight_type=QuantType.QUInt8)
    import onnx
    network = onnx.load(target)
    network.graph.output.append(onnx.helper.make_tensor_value_info("/Flatten_output_0", onnx.TensorProto.FLOAT, [None, 2048]))
    onnx.checker.check_model(network)
    onnx.save(network, target)
    print(hashlib.sha256(target.read_bytes()).hexdigest(), target.stat().st_size)

if __name__ == "__main__":
    compact(Path(sys.argv[1]), Path(sys.argv[2]))
