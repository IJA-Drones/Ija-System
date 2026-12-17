"""Write local evaluation frames and labels for the Java comparison of signed builds."""
import json
import sys
from pathlib import Path
import cv2
import fit_heads as f


def prepare(root):
    folder = root / "paired"
    folder.mkdir(exist_ok=True)
    with (folder / "pairs.tsv").open("w") as manifest:
        for key in ["larvas", "pessoas"]:
            rows = json.loads((root / (key + ".json")).read_text())
            groups = {}
            for i, r in enumerate(rows):
                if groups.setdefault(str(r["os"]), r["split"]) != r["split"]:
                    raise ValueError("OS em mais de uma partição")
                if key == "pessoas" and "crop" in r:
                    continue
                img, truth = f.load_image(r)
                h, w = img.shape[:2]
                if key == "pessoas":
                    ratio = 416 / max(w, h)
                    a, b = max(1, int(w*ratio)), max(1, int(h*ratio))
                    x, y = (416-a)//2, (416-b)//2
                    img = cv2.copyMakeBorder(cv2.resize(img, (a, b)), y, 416-b-y, x, 416-a-x, cv2.BORDER_CONSTANT)
                name = f"{key}-{i}.png"
                if not cv2.imwrite(str(folder / name), img):
                    raise OSError(name)
                coords = " ".join(map(str, truth.ravel()))
                print(key, r["split"], name, w, h, coords, sep="\t", file=manifest)


if __name__ == "__main__":
    prepare(Path(sys.argv[1]))
