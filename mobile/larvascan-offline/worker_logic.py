"""Build the Android adapter around the repository's offline frame analysis logic."""
from pathlib import Path
import json
import re


def worker(source: Path, config: dict) -> str:
    js = source.read_text(encoding="utf-8")
    def section(a, b):
        start = js.index(a)
        return js[start:js.index(b, start)]
    # The Android worker has no browser, HTTP, WASM, or second opinion service.
    # Supply canvas reads and raw YOLOX proposals synchronously from the private process.
    init = section("const inputSize =", "ort.env.wasm.numThreads")
    detection = section("function intersection(", "function sharpenCrop(")
    algorithms = section("async function detectPanel(", "async function askSecondLook(")
    inference = section("  const { bitmap, id } = data;", "    if (data.revisaoPausada)")
    inference += js[js.index("    const scan = searchLarvae ? getSweep"):]
    # Only the synchronous frame path is reachable. Browser-only review is left out.
    assert "import.meta" not in inference and "await fetch" not in algorithms
    adapter = (Path(__file__).parent / "src/main/worker-adapter.js").read_text()
    logic = init + detection + algorithms + "\nfunction runFrame(data){\n" + inference
    logic = re.sub(r'\b(?:async|await) +', '', logic)
    # The Android bridge always runs on a single background queue.
    result = adapter.replace("/* IJA_FRAME_PATH */", logic)
    return result.replace("/* LARVA_THRESHOLD */", json.dumps(float(config["limiarLarvas"])))
