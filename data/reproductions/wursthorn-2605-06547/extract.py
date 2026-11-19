"""Extract published vector vertices from the pinned arXiv v2 PDF."""
import argparse
import csv
from hashlib import sha256
from pathlib import Path

import pymupdf

PDF_SHA256 = "0eec129dde3026f8225ec7d5f2884dbefe37566c9f71d105cae0195e4e4abca5"
PANELS = {
    2: (3, 343.6555481, 539.7624512, .03, .10, 64.2399902, 217.8364716, 5, "ler", {
        62: "BP4", 63: "OBP4", 64: "BP4-aSCED4", 65: "BP4-aSCED16-d4",
        66: "BP4-aSCED16", 67: "OBP4-aSCED16-d4", 68: "OBP4-aSCED16", 69: "OBP4-aSCED64",
    }),
    3: (4, 83.6159973, 279.7306519, .015, .15, 64.2399902, 217.833, 6, "ler", {
        19: "BP4", 20: "OBP4", 21: "MWPM", 22: "cMWPM", 23: "OBP4-aSCED64", 24: "OBP4-aSCED256",
    }),
    4: (4, 80.9309998, 277.0456543, .015, .15, 307.276, 404.178009, 0, "type_i_fraction", {
        125: "OBP4", 126: "OBP4-aSCED16", 127: "OBP4-aSCED64", 128: "OBP4-aSCED256",
    }),
    5: (4, 343.6537170, 539.7637939, .03, .10, 64.2399902, 217.838, 4, "ler", {
        214: "BP+OSD-CS10", 215: "OBP4", 216: "OBP4-aSCED16", 217: "OBP4-aSCED64", 218: "OBP4-aSCED256",
    }),
}


def vertices(pdf):
    if sha256(pdf.read_bytes()).hexdigest() != PDF_SHA256:
        raise ValueError("Expected the pinned v2 PDF")
    with pymupdf.open(pdf) as doc:
        for figure, (page, x0, x1, plo, phi, y0, y1, decades, metric, arms) in PANELS.items():
            paths = {d["seqno"]: d for d in doc[page].get_drawings()}
            for seq, arm in arms.items():
                segments = [item for item in paths[seq]["items"] if item[0] == "l"]
                points = [item[1] for item in segments] + [segments[-1][2]]
                for point in points:
                    p = round(plo + (point.x - x0) / (x1 - x0) * (phi - plo), 5)
                    if not plo <= p <= phi:
                        continue
                    position = (point.y - y0) / (y1 - y0)
                    ordinate = 10 ** (-position * decades) if decades else min(1, max(0, 1 - position))
                    yield dict(figure=figure, arm=arm, p=p, metric=metric, reported=ordinate,
                               pdf_page=page+1, pdf_x=point.x, pdf_y=point.y, pdf_path=seq)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rows = list(vertices(args.pdf))
    with args.output.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
