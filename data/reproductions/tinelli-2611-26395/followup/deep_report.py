"""Build one comparison row per circuit and decoder from the signed audits."""

import argparse
import csv
import io
from pathlib import Path

from deep import NAMES, TARGET, load
from campaign import atomic, cases, digest


def collect(root, partial=False):
    rows = []
    for case, (code, p) in enumerate(cases()):
        file = root / "audits" / f"{case:02d}.csv"
        receipt_path = file.with_suffix(".json")
        if partial and not receipt_path.exists():
            continue
        receipt = load(receipt_path)
        if digest(file) != receipt["table_sha256"]:
            raise ValueError("audited table hash differs")
        with file.open(newline="") as stream:
            point = list(csv.DictReader(stream))
        if tuple(r["arm"] for r in point) != NAMES or any(
                int(r["case"]) != case or r["code"] != code or float(r["p"]) != p
                or r["status"] != receipt["status"] or int(r["shots"]) != receipt["shots"]
                or (r["status"] == "complete" and int(r["logical_errors"]) < TARGET)
                or (not partial and r["status"] != "complete") for r in point):
            raise ValueError("invalid comparison rows")
        rows.extend(point)
    if not rows:
        return
    prefix = "partial" if partial else "final"
    out = root / f"{prefix}-results.csv"
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(buffer.getvalue())
    tmp.replace(out)

    md = ["# Mixed DEM BP and aSCED at 400 aggregate sweeps", "",
          "The final common denominator ends at the first shot on which all eight arms have at least ten wrong logical observations.",
          "A logical error counts whenever the emitted observation is wrong. Detector nonconvergence and its overlap with logical errors are recorded separately.",
          "With OSD, the original detector model receives one OSD-CS7 call when the decoder has no admissible path.", ""]
    for with_osd in (False, True):
        md.extend(["## With OSD-CS7" if with_osd else "## Without OSD", "",
                   "Each decoder cell gives logical errors / detector nonconvergence / mean CPU milliseconds per shot.", "",
                   "| Circuit | p | Paired shots | Status | Untuned BP | Tuned BP | aSCED 2×200 | aSCED 4×100 |",
                   "|---|---:|---:|---|---:|---:|---:|---:|"])
        for offset in range(0, len(rows), len(NAMES)):
            point = rows[offset:offset + len(NAMES)]
            headline = point[0]
            cells = [headline["code"], headline["p"], f"{int(headline['shots']):,}", headline["status"]]
            cells.extend(f"{int(r['logical_errors']):,} / {int(r['detector_nonconvergence']):,} / "
                         f"{float(r['cpu_mean_us']) / 1000:.3f}" for r in point[int(with_osd)::2])
            md.append("| " + " | ".join(cells) + " |")
        md.append("")
    md.extend(["The companion CSV includes rates, confidence sequences, directed updates, per-iteration BP duration, OSD candidate counts, and component and total CPU duration.",
               "BP timing includes any terminal posterior extraction for the paired OSD route.",
               "", f"[Machine-readable audit]({out.name})", ""])
    report = root / ("INTERIM.md" if partial else "RESULTS.md")
    tmp = report.with_suffix(".tmp")
    tmp.write_text("\n".join(md))
    tmp.replace(report)
    atomic(out.with_suffix(".json"), {"rows": len(rows), "csv_sha256": digest(out), "report_sha256": digest(report)})
    print(out, "rows", len(rows), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--partial", action="store_true")
    args = parser.parse_args()
    collect(args.root, args.partial)
