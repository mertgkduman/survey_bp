#!/usr/bin/env python3
"""Generate the 100-iteration Tinelli results narrative and PGFPlots fragment."""
from __future__ import annotations

import argparse
import csv
import math
from collections import defaultdict
from pathlib import Path

from scipy.stats import beta

CODES = ("bb72", "color", "surface")
TITLES = {"bb72": "BB72", "color": "Color code d=5", "surface": "Surface code d=5"}
CURVES = (("binary", "default", "blue", "solid", "*"),
          ("binary", "selected", "blue", "dashed", "square*"),
          ("mixed", "default", "red!75!black", "solid", "triangle*"),
          ("mixed", "selected", "red!75!black", "dashed", "diamond*"))


def interval(k: int, n: int) -> tuple[float, float]:
    """Clopper-Pearson equal-tailed, fixed-denominator 95% interval."""
    return (0.0 if k == 0 else float(beta.ppf(.025, k, n-k+1)),
            1.0 if k == n else float(beta.ppf(.975, k+1, n-k)))


def read_results(path: Path):
    with path.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    required = {"case", "code", "p", "dem", "role", "delta", "shots", "block_failures",
                "detector_failures", "logical_errors", "iterations", "default_only",
                "candidate_only", "selection_status"}
    if not rows or not required.issubset(rows[0]):
        raise ValueError("results CSV is empty or lacks required columns")
    points = defaultdict(dict)
    for row in rows:
        code, dem, role = row["code"], row["dem"], row["role"]
        if code not in CODES or dem not in ("binary", "mixed") or role not in ("default", "selected", "runner_up"):
            raise ValueError(f"invalid code, DEM or role: {row}")
        row["p"], row["delta"] = float(row["p"]), float(row["delta"])
        if not math.isfinite(row["p"]) or row["p"] <= 0 or not 0 <= row["delta"] < 1:
            raise ValueError("physical rate and retained-message coefficient are out of range")
        for name in ("shots", "block_failures", "detector_failures", "logical_errors"):
            row[name] = int(row[name])
        if row["shots"] <= 0 or any(not 0 <= row[name] <= row["shots"] for name in
                                   ("block_failures", "detector_failures", "logical_errors")):
            raise ValueError("invalid holdout counts")
        key = (row["case"], code, row["p"], dem)
        if role in points[key]:
            raise ValueError(f"duplicate role {role} for {key}")
        points[key][role] = row
    for key, roles in points.items():
        if not {"default", "selected"}.issubset(roles):
            raise ValueError(f"missing required roles for {key}")
        if roles["default"]["shots"] != roles["selected"]["shots"]:
            raise ValueError(f"paired denominators differ for {key}")
        selected = roles["selected"]
        a, b = int(selected["default_only"]), int(selected["candidate_only"])
        default = roles["default"]
        if min(a, b) < 0 or a > default["block_failures"] or b > selected["block_failures"] or default["block_failures"] - a != selected["block_failures"] - b:
            raise ValueError(f"inconsistent paired failure counts for {key}")
        if not selected["selection_status"].strip():
            raise ValueError(f"missing selection status for {key}")
    for code in CODES:
        binary = {p for _, c, p, d in points if c == code and d == "binary"}
        mixed = {p for _, c, p, d in points if c == code and d == "mixed"}
        if not binary or binary != mixed:
            raise ValueError(f"missing matched binary/mixed rates for {code}")
    return points


def fmt(x):
    return f"{x:.6g}"


def local_summary(screen_path, local_path):
    with screen_path.open(newline="") as stream:
        coarse = {float(row["delta"]) for row in csv.DictReader(stream)}
    groups = defaultdict(list)
    with local_path.open(newline="") as stream:
        for row in csv.DictReader(stream):
            key = row["case"], row["dem"]
            groups[key].append((int(row["block_failures"]), int(row["iterations"]), float(row["delta"])))
    midpoints = tied = 0
    with_events = []
    for ranks in groups.values():
        best = min(ranks)
        if best[2] in coarse:
            continue
        baseline = min(rank for rank in ranks if rank[2] in coarse)
        midpoints += 1
        tied += best[0] == baseline[0]
        if best[0] and baseline[0] >= 6:
            with_events.append((baseline[0] / best[0], baseline[0], best[0]))
    message = (f"The local stage selected an intermediate coefficient at {midpoints} of {len(groups)} "
               f"points. It tied the best coarse coefficient on block failures at {tied} of those points.")
    if with_events:
        factor, coarse_errors, midpoint_errors = max(with_events)
        message += (f" Among intermediate selections with at least six coarse failures and a nonzero "
                    f"selected count, the largest improvement was {factor:.3g}-fold "
                    f"({coarse_errors} to {midpoint_errors} failures).")
    return message


def narrative(points, source: Path, run_root: str | None, local_details=None):
    lines = ["Damped sum-product BP on Tinelli detector models (100 iterations)", "",
             "We kept Tinelli et al.'s limit of 100 iterations for flooded, plain sum-product BP. Each model, circuit and physical error rate received its own scalar variable-to-check damping coefficient delta. The committed message is delta times its previous value plus (1 - delta) times the fresh proposal. The default is delta = 0.", "",
             "A 256-shot paired screen tested 16 values from 0 to 0.95. Promising settings and neighboring midpoints were compared on 512 or 1,024 fresh shots. The protocol allowed one finer search when a midpoint gave more than a 1.5-fold observed reduction against the best tested coarse value and the coarse value had at least six failures. Settings rank by block failures, then total executed iterations, then smaller delta. The selected coefficient and its runner-up were frozen before their paired holdout with the default.", "",
             "A block failure is a detector mismatch or a wrong logical-observable prediction, as in the plain BP curves in Figure 3. Detector and logical counts can overlap. Error bars use exact pointwise 95% binomial intervals on the fixed holdouts. An open downward triangle marks the upper endpoint at zero failures. The runner-up status applies to that one tested alternative using a pointwise paired bound. Finite samples can leave the 1.5-fold comparison unresolved.", ""]
    if local_details:
        lines += [local_details, ""]
    fine_count = sum(r["selected"].get("selection_stage") == "fine" for r in points.values())
    lines += [f"The finer search was triggered at {fine_count} of the {len(points)} model, circuit, and rate combinations.", ""]
    for dem in ("binary", "mixed"):
        rows = [roles for key, roles in points.items() if key[3] == dem]
        total = sum(r["default"]["shots"] for r in rows)
        a = sum(r["default"]["block_failures"] for r in rows)
        b = sum(r["selected"]["block_failures"] for r in rows)
        lower = sum(r["selected"]["block_failures"] < r["default"]["block_failures"] for r in rows)
        close = sum("ruled out" in r["selected"]["selection_status"] for r in rows)
        lines.append(f"{dem.capitalize()} DEM had {a:,} default and {b:,} selected block failures "
                     f"on {total:,} paired holdout shots, with fewer failures at {lower} of {len(rows)} "
                     f"points. The paired bound rules out a 1.5-fold runner-up gain at {close} of {len(rows)} points.")
    lines += ["", "Pointwise holdout results, default to selected. Paired counts list default-only followed by selected-only failures."]
    for (case, code, p, dem), roles in sorted(points.items(), key=lambda item: (CODES.index(item[0][1]), item[0][2], item[0][3], item[0][0])):
        a, b = roles["default"], roles["selected"]
        def describe(r):
            lo, hi = interval(r["block_failures"], r["shots"])
            return (f"delta={fmt(r['delta'])}, {r['block_failures']}/{r['shots']} "
                    f"({fmt(r['block_failures']/r['shots'])}, 95% [{fmt(lo)}, {fmt(hi)}]), "
                    f"detector={r['detector_failures']}, logical={r['logical_errors']}")
        lines.append(f"{TITLES[code]}, p={fmt(p)}, {dem}, case {case}. {describe(a)} -> {describe(b)}. "
                     f"Paired {b['default_only']}/{b['candidate_only']}.")
        if "runner_up" in roles:
            runner = roles["runner_up"]
            lines.append(f"  Runner-up holdout {describe(runner)}. {runner['selection_status']}.")
    lines += ["", f"Source holdout table {source}"]
    if run_root:
        lines.append(f"Campaign provenance root {run_root}")
    lines += ["", "In the manuscript preamble, load \\usepackage{pgfplots} and \\usepgfplotslibrary{groupplots}, then set \\pgfplotsset{compat=1.18}. In Numerical Results, use \\input{texts/tinelli_damped_sumproduct_data.tex}. Follow the input with \\clearpage if you want the two-column figures flushed before the next section. The inline data include the holdout counts, confidence limits, and selected damping coefficients.", ""]
    return "\n".join(lines)


def holdout_tex(points):
    intervals = [interval(r["block_failures"], r["shots"])
                 for roles in points.values() for k, r in roles.items() if k != "runner_up"]
    lower = min((lo for lo, _ in intervals if lo > 0), default=min(hi for _, hi in intervals) / 10)
    lower = 10.0 ** math.floor(math.log10(lower))
    upper = 10.0 ** math.ceil(math.log10(max(hi for _, hi in intervals)))
    lines = [r"% Requires pgfplots, its groupplots library, and compat=1.18 in the preamble.",
             r"\begin{figure*}[t]", r"\centering", r"\resizebox{\textwidth}{!}{\begin{tikzpicture}",
             r"\begin{groupplot}[group style={group size=3 by 1,horizontal sep=0.7cm,ylabels at=edge left,yticklabels at=edge left},",
             r"width=0.31\textwidth,height=0.27\textwidth,xmode=log,ymode=log,unbounded coords=jump,",
             f"ymin={fmt(lower)},ymax={fmt(upper)},",
             r"xlabel={Physical error rate $p$ ($\times 10^{-3}$)},ylabel={Block failure probability},grid=major,",
             r"tick label style={font=\scriptsize},label style={font=\small},title style={font=\small},",
             r"legend style={font=\scriptsize,at={(0.5,-0.38)},anchor=north,legend columns=2}]"]
    for code_index, code in enumerate(CODES):
        rates = sorted({p for _, c, p, _ in points if c == code})
        ticks = ",".join(fmt(p) for p in rates)
        labels = ",".join(fmt(1000 * p) for p in rates)
        lines.append(r"\nextgroupplot[title={" + TITLES[code] + "},xtick={" + ticks +
                     "},xticklabels={" + labels + "}]")
        for dem, role, color, style, marker in CURVES:
            series = [roles[role] for (_, c, _, d), roles in points.items() if c == code and d == dem]
            series.sort(key=lambda r: r["p"])
            lines += [f"% {code} {dem} {role}. The lower and upper columns are the interval endpoints.",
                      r"\addplot[" + f"{color},{style},mark={marker}" +
                      r",error bars/y dir=both,error bars/y explicit] table[row sep=crcr,x=p,y=y,y error minus=lo,y error plus=hi] {",
                      r"p y lo hi lower upper delta failures shots \\"]
            for r in series:
                k, n = r["block_failures"], r["shots"]
                lower, upper = interval(k, n)
                y = k / n
                lines.append(" ".join((fmt(r["p"]), fmt(y) if k else "nan",
                                       *(fmt(v) for v in (y-lower, upper-y, lower, upper, r["delta"], k, n)),
                                       r"\\")))
            lines += ["};"]
            if code_index == 0:
                lines.append(r"\addlegendentry{" + dem.capitalize() + " " + role.replace("_", " ") + "}")
            zeros = [r for r in series if r["block_failures"] == 0]
            if zeros:
                lines += [r"\addplot[only marks,mark=triangle*,mark options={rotate=180,fill=white}," + color +
                          r",forget plot] coordinates {"]
                lines += [f"({fmt(r['p'])},{fmt(interval(0, r['shots'])[1])})" for r in zeros]
                lines.append("};")
    lines += [r"\end{groupplot}", r"\end{tikzpicture}}",
              r"\caption{Plain sum-product decoding at 100 iterations. Default and selected damping are compared on paired holdout shots. Error bars are pointwise 95\% Clopper--Pearson intervals. An open downward triangle denotes the upper confidence limit when zero block failures were observed.}",
              r"\label{fig:tinelli-damped-sumproduct}", r"\end{figure*}", ""]
    return "\n".join(lines)


def screen_tex(path):
    with path.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    lines = [r"\begin{figure*}[t]", r"\centering", r"\resizebox{\textwidth}{!}{\begin{tikzpicture}",
             r"\begin{groupplot}[group style={group size=3 by 1,horizontal sep=0.7cm,ylabels at=edge left,yticklabels at=edge left},",
             r"width=0.31\textwidth,height=0.27\textwidth,ymode=log,unbounded coords=jump,",
             r"xmin=0,xmax=1,xtick={0,0.25,0.5,0.75,1},ymin=0.002,ymax=1,",
             r"xlabel={Retained-message weight $\delta$},ylabel={Block failure probability},grid=major,",
             r"tick label style={font=\scriptsize},label style={font=\small},title style={font=\small},",
             r"legend style={font=\scriptsize,at={(0.5,-0.33)},anchor=north,legend columns=2}]"]
    for code_index, code in enumerate(CODES):
        anchor = max(float(r["p"]) for r in rows if r["code"] == code)
        lines.append(r"\nextgroupplot[title={" + TITLES[code] + f", $p={fmt(anchor)}$" + "}]")
        for dem, color, marker in (("binary", "blue", "*"), ("mixed", "red!75!black", "diamond*")):
            subset = sorted((r for r in rows if r["code"] == code and float(r["p"]) == anchor
                             and r["dem"] == dem), key=lambda r: float(r["delta"]))
            if len(subset) != 16 or any(int(r["shots"]) != 256 for r in subset):
                raise ValueError(f"missing 256-shot screen values for {code} {dem}")
            lines += [r"\addplot[" + f"{color},solid,mark={marker},mark size=1.3pt" +
                      r"] table[row sep=crcr,x=delta,y=y] {", r"delta y failures shots \\"]
            zeros = []
            for row in subset:
                delta, n, k = float(row["delta"]), int(row["shots"]), int(row["block_failures"])
                lines.append(" ".join((fmt(delta), fmt(k / n) if k else "nan", str(k), str(n), r"\\")))
                if not k:
                    zeros.append((delta, interval(0, n)[1]))
            lines.append("};")
            if code_index == 0:
                lines.append(r"\addlegendentry{" + dem.capitalize() + " DEM}")
            if zeros:
                lines += [r"\addplot[only marks,mark=triangle*,mark options={rotate=180,fill=white}," +
                          color + r",forget plot] coordinates {"]
                lines += [f"({fmt(d)},{fmt(hi)})" for d, hi in zeros]
                lines.append("};")
    lines += [r"\end{groupplot}", r"\end{tikzpicture}}",
              r"\caption{Coarse damping screen at the highest published physical noise rate for each circuit. Each point used the same 256 shots within its circuit. An open downward triangle gives the pointwise 95\% upper endpoint at zero observed failures.}",
              r"\label{fig:tinelli-damping-screen}", r"\end{figure*}", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--run-root")
    parser.add_argument("--screen", type=Path)
    parser.add_argument("--local", type=Path)
    args = parser.parse_args()
    points = read_results(args.results)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    if args.local and not args.screen:
        parser.error("--local requires --screen")
    local_details = local_summary(args.screen, args.local) if args.local else None
    (args.output_dir / "tinelli_damped_sumproduct_results.txt").write_text(
        narrative(points, args.results, args.run_root, local_details), encoding="utf-8")
    figure = holdout_tex(points)
    if args.screen:
        figure += "\n" + screen_tex(args.screen)
    (args.output_dir / "tinelli_damped_sumproduct_data.tex").write_text(figure, encoding="utf-8")


if __name__ == "__main__":
    main()
