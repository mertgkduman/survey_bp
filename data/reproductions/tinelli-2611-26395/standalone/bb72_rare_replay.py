"""Paired BB72 replay on every prior 400-sweep OSD logical failure."""
import argparse
from pathlib import Path

import numpy as np
from bb72_precision import CASES, DET_BYTES, WIDTHS, Decoder
from campaign import matrix_states, seal
from factorial import read_json
from run import atomic, cases, digest, interval
from select_arms import write_csv

OLD_OSD = (1, 3, 5, 7)
SHARDS = 16


def replay(root, previous, case, lane):
    _, p = cases()[case]
    point = previous / f"{case:02d}-bb72-p{p:.7f}"
    old_audit = read_json(previous / "audits" / f"{case:02d}.json")
    complete = read_json(point / "complete.json")
    manifest = read_json(point / "manifest.json")
    denominator = (complete["blocks"]-1)*manifest["shots_per_block"]+complete["final_block_shots"]
    if (old_audit["status"]!="complete" or old_audit["shots"]!=denominator or
            digest(point/"manifest.json")!=complete["manifest_sha256"]):
        raise ValueError("the old paired cohort is not fully audited")
    path = root / "rare" / f"{case}-{lane:02d}.npz"
    path.parent.mkdir(exist_ok=True)
    if path.with_suffix(".json").exists():
        saved=read_json(path.with_suffix(".json"))
        if saved["sha256"]!=digest(path) or saved["worker_sha256"]!=digest(Path(__file__)):
            raise ValueError("the rare-event ledger or worker changed")
        return
    decoder = None
    raw, locations, old_arms, outcomes, detector, states, block_hashes = [], [], [], [], [], [], {}
    osd_count = np.zeros(4,np.int64)
    for block in range(lane,complete["blocks"],SHARDS):
        source = point/"blocks"/f"{block:08d}.npz"
        marker = read_json(source.with_suffix(".json"))
        if marker["block"]!=block or marker["manifest_sha256"]!=complete["manifest_sha256"]:
            raise ValueError("a source shard is from another cohort")
        if not any(marker["logical_wrong"][arm] for arm in OLD_OSD):
            continue
        if marker["ledger_sha256"]!=digest(source):
            raise ValueError("selected old paired ledger has changed")
        block_hashes[str(block)] = marker["ledger_sha256"]
        cutoff=complete["final_block_shots"] if block+1==complete["blocks"] else manifest["shots_per_block"]
        with np.load(source,allow_pickle=False) as parent:
            observed=parent["logical_wrong"][:cutoff, OLD_OSD]
            osd_count+=observed.sum(axis=0)
            used=observed.any(axis=1)
            detector_bytes=np.packbits(parent["syndromes"][:cutoff][used],axis=1,bitorder="little")
            truth_bytes=np.packbits(parent["truth"][:cutoff][used],axis=1,bitorder="little")
        if not used.any():
            continue
        decoder=Decoder(root,case) if decoder is None else decoder
        h, logical=decoder.model.binary_image()
        for index, pattern, truth_word in zip(np.flatnonzero(used),detector_bytes,truth_bytes,strict=True):
            trace,winner,winning_states,_=decoder.decode(pattern)
            bits=matrix_states(decoder.model,winning_states).T
            predictions=np.packbits((logical@bits).T&1,axis=1,bitorder="little")
            expected=np.unpackbits(pattern,bitorder="little")
            missed=np.any(((h@bits).T&1)!=expected[None,:],axis=1)
            if not np.array_equal(~missed,trace[winner]["valid"]):
                raise ValueError("independent projections disagree")
            raw.append(np.r_[pattern,truth_word])
            locations.append((block,int(index)))
            old_arms.append(observed[index])
            outcomes.append(np.any(predictions!=truth_word,axis=1))
            detector.append(missed)
            states.append(winning_states)
    seal(path,dict(raw=np.asarray(raw,np.uint8).reshape(-1,DET_BYTES+2),
                   positions=np.asarray(locations,np.int64).reshape(-1,2),
                   previous_osd=np.asarray(old_arms,bool).reshape(-1,len(OLD_OSD)),
                   logical_wrong=np.asarray(outcomes,bool).reshape(-1,len(WIDTHS)),
                   detector_wrong=np.asarray(detector,bool).reshape(-1,len(WIDTHS)),
                   candidates=np.asarray(states,np.uint8)))
    atomic(path.with_suffix(".json"),dict(case=case,lane=lane,worker_sha256=digest(Path(__file__)),
           sha256=digest(path),n=denominator,prior_blocks=block_hashes,prior_osd_errors=osd_count.tolist(),
           expected_osd_errors=[complete["logical_wrong"][arm] for arm in OLD_OSD],
           qualification_sha256=digest(root/"qualification.json")))
    print(case,lane,len(locations),osd_count.tolist(),flush=True)


def report(root):
    rows=[]
    for case in CASES:
        logical=np.zeros(len(WIDTHS),np.int64)
        detector=np.zeros(len(WIDTHS),np.int64)
        selected=0
        osd_ref=np.zeros(4,np.int64)
        seen=set()
        for lane in range(SHARDS):
            path=root/"rare"/f"{case}-{lane:02d}.npz"
            receipt=read_json(path.with_suffix(".json"))
            if digest(path)!=receipt["sha256"] or receipt["worker_sha256"]!=digest(Path(__file__)):
                raise ValueError("replay audit hashes differ")
            osd_ref+=receipt["prior_osd_errors"]
            with np.load(path,allow_pickle=False) as events:
                logical+=events["logical_wrong"].sum(axis=0)
                detector+=events["detector_wrong"].sum(axis=0)
                for row in events["positions"]:
                    if tuple(row) in seen or row[0]%SHARDS!=lane:
                        raise ValueError("replay positions overlap or have the wrong lane")
                    seen.add(tuple(row))
                selected+=len(events["raw"])
        if osd_ref.tolist()!=receipt["expected_osd_errors"] or len(seen)!=selected:
            raise ValueError("replay coverage does not reconcile the original OSD counts")
        for i,k in enumerate(WIDTHS):
            n=receipt["n"]
            # Treat each original shot as an indicator of joint selection and failure.
            # The confidence sequence accounts for the older cohort's optional stop.
            low,_=interval(int(logical[i]),n)
            rows.append(dict(case=case,p=cases()[case][1],k=k,original_shots=n,replayed_shots=selected,
                             joint_logical_errors=int(logical[i]),joint_detector_failures=int(detector[i]),
                             observed_joint_logical_rate=logical[i]/n,
                             logical_probability_lower95=low))
    write_csv(root/"bb72-width-rare-replay.csv",list(rows[0]),rows)
    for row in rows:
        if row["k"] in (1,64,256):
            print(row,flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    commands=parser.add_subparsers(dest="mode",required=True)
    worker=commands.add_parser("work")
    worker.add_argument("previous",type=Path)
    worker.add_argument("task",type=int,choices=range(len(CASES)*SHARDS))
    commands.add_parser("report")
    args=parser.parse_args()
    if args.mode=="work":
        replay(args.root,args.previous,*divmod(args.task,SHARDS))
    else:
        report(args.root)
