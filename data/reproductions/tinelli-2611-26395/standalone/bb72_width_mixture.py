"""Conditioned IID confidence from an independently interleaved fault-count stream."""
import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.stats import binom

from bb72_precision import CASES, CUTOFF, DET_BYTES, WIDTHS
from bb72_precision_report import SITES, SINGLE_N, collect
from factorial import read_json
from run import atomic, cases, digest, interval
from select_arms import write_csv

MIXED_SHOTS = (32768, 32768, 40960, 65536)
MIX_SEED = 26120397
STRATA = np.arange(2, CUTOFF + 2)


def demand(case):
    _, p = cases()[case]
    weights = np.r_[binom.pmf(STRATA[:-1], SITES, p), binom.sf(CUTOFF, SITES, p)]
    mass = weights.sum()
    labels = np.random.default_rng(MIX_SEED + case).choice(STRATA, MIXED_SHOTS[case], p=weights/mass)
    return np.bincount(labels, minlength=CUTOFF + 2), mass


def audit_inventory(root, case):
    by_count = defaultdict(list)
    for record in sorted((root/"audited").glob(f"{case}-*.json")):
        entry = read_json(record)
        by_count[entry["stratum"]].append((entry["block"],record,entry))
    for k, blocks in by_count.items():
        if [row[0] for row in blocks] != list(range(len(blocks))):
            raise ValueError(f"noncontiguous audited conditional sequence {case}/{k}")
    return by_count


def plan(root, path):
    by_group = {}
    for case in CASES:
        goal, _ = demand(case)
        sequence = audit_inventory(root,case)
        for k in STRATA:
            old = sequence[k]
            n = sum(record["shots"] for _, _, record in old)
            size = 32
            shards = range((max(0,goal[k]-n)+size-1)//size)
            by_group[case,int(k)] = [(case,k,len(old)+i,size) for i in shards]
    with path.open("w") as out:
        for i in range(max(map(len,by_group.values()))):
            for key in sorted(by_group,key=lambda pair:(-pair[0],abs(pair[1]-7))):
                group = by_group[key]
                if i<len(group):
                    print(*group[i],sep="\t",file=out)


def event_counts(root, markers, needed):
    scores = np.zeros((3,len(WIDTHS)),np.int64)
    taken = 0
    for _, marker, entry in markers:
        if taken>=needed:
            break
        path = root/"events"/marker.with_suffix(".npz").name
        if digest(path)!=entry["event_sha256"]:
            raise ValueError("stored event was modified after the independent audit")
        batch = min(needed-taken,entry["shots"])
        with np.load(path,allow_pickle=False) as ledger:
            inverse = ledger["inverse"][:batch]
            truth = np.ascontiguousarray(ledger["raw"][:batch, DET_BYTES:]).view("<u2").ravel()
            trace, winners = ledger["trace"], ledger["winner"]
            paths = trace[np.arange(len(trace))[:,None],winners][inverse]
            err = paths["logical"] != truth[:,None]
            no = ~paths["valid"]
            scores += np.vstack((err.sum(axis=0),no.sum(axis=0),(err|no).sum(axis=0)))
        taken += batch
    if taken != needed:
        raise ValueError("the independent mixture needs more sealed samples")
    return scores


def report(root):
    exact,_ = collect(root)
    rows=[]
    for case in CASES:
        goal,mass=demand(case)
        sequence=audit_inventory(root,case)
        if not all(sum(entry["shots"] for _,_,entry in sequence[k]) >= goal[k] for k in STRATA):
            raise ValueError("fixed-size IID mixture has missing production shards")
        by_metric = sum((event_counts(root,sequence[k],int(goal[k])) for k in STRATA),
                        start=np.zeros((3,len(WIDTHS)),np.int64))
        _, p = cases()[case]
        w0,w1=binom.pmf((0,1),SITES,p)
        if any(exact[case,0][0]!=1) or any(exact[case,1][0]!=SINGLE_N):
            raise ValueError("the full zero/one-fault enumeration must be present")
        contributions=w0*exact[case,0][1:]+(w1/SINGLE_N)*exact[case,1][1:]
        n=MIXED_SHOTS[case]
        for j,k in enumerate(WIDTHS):
            row=dict(case=case,p=p,k=k,conditional_iid_shots=n,tail_probability=mass,
                     exact_single_fault_multiplicity=SINGLE_N,stratum_order_seed=MIX_SEED+case)
            for i,name in enumerate(("logical","detector","block")):
                e=int(by_metric[i,j])
                lower,upper=interval(e,n)
                shift=contributions[i,j]
                row.update({f"{name}_errors":e,f"{name}_rate":shift+mass*e/n,
                            f"{name}_lo95":shift+mass*lower,f"{name}_hi95":shift+mass*upper})
            rows.append(row)
    path=root/"bb72-width-iid.csv"
    write_csv(path,list(rows[0]),rows)
    atomic(root/"bb72-width-iid-receipt.json",dict(file=path.name,sha256=digest(path),
           script_sha256=digest(Path(__file__)),seed=MIX_SEED,planned_shots=MIXED_SHOTS,
           qualification_sha256=digest(root/"qualification.json")))
    for row in rows:
        if row["k"] in (1,64,256):
            print(row,flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    commands=parser.add_subparsers(dest="mode",required=True)
    p=commands.add_parser("plan")
    p.add_argument("table",type=Path)
    commands.add_parser("report")
    args=parser.parse_args()
    if args.mode=="plan":
        plan(args.root,args.table)
    else:
        report(args.root)
