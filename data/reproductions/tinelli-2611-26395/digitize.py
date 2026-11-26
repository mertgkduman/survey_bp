"""Read the vector paths from the arXiv source Figure 3 PDF."""
import argparse
import csv
from hashlib import sha256
from pathlib import Path

import pymupdf

PANELS = {
    "surface": (0, 1, (6, 27, 48, 65), (.00025, .0005, .001, .002, .004)),
    "color": (100, 101, (106, 127, 148, 169), (.00025, .0005, .001, .002, .004)),
    "bb72": (210, 211, (216, 233, 250, 267), (.0003, .0005, .001, .002)),
}
ARMS = ("binary_bp", "mixed_bp", "binary_osd", "mixed_osd")


def extract(source):
    digest = sha256(source.read_bytes()).hexdigest()
    drawing = pymupdf.open(source)[0].get_drawings()
    rows = []
    for code, (xaxis, yaxis, paths, rates) in PANELS.items():
        xs = [path[1].x for path in drawing[xaxis]["items"]]
        ys = [path[1].y for path in drawing[yaxis]["items"]]
        scale = 2 / (ys[-2] - ys[-1])
        for path, arm in zip(paths, ARMS, strict=True):
            line = drawing[path]["items"]
            nodes = [line[0][1], *(part[2] for part in line)]
            end = min((i for i in (*paths, 100, 210, len(drawing)) if i > path))
            for point in nodes:
                i = min(range(len(xs)), key=lambda j: abs(xs[j] - point.x))
                if abs(xs[i] - point.x) > 0.003:
                    raise ValueError("curve point differs from a source tick")
                bars = [obj["rect"] for obj in drawing[path + 1:end]
                        if obj["rect"].width < .005 and obj["rect"].height > 0
                        and abs(obj["rect"].x0 - point.x) < .005
                        and obj["rect"].y0 - .001 <= point.y <= obj["rect"].y1 + .001]
                lo = hi = ""
                if len(bars) == 2:
                    lo = 10 ** ((ys[-1] - max(bar.y1 for bar in bars)) * scale)
                    hi = 10 ** ((ys[-1] - min(bar.y0 for bar in bars)) * scale)
                rows.append(dict(code=code, p=rates[i], method=arm, paper_ler=10 ** ((ys[-1] - point.y) * scale),
                                 paper_ci95_low=lo, paper_ci95_high=hi, source_figure="3",
                                 source_pdf_sha256=digest))
    return rows


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("pdf", type=Path)
    a.add_argument("csv", type=Path)
    args = a.parse_args()
    rows = extract(args.pdf)
    with args.csv.open("w", newline="") as file:
        w = csv.DictWriter(file, fieldnames=rows[0], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
