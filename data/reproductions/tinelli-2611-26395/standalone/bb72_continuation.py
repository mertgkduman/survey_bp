"""Resumable BB72 conditional IID continuation with a common logical-error stop."""

import argparse
import csv
import errno
import fcntl
from functools import lru_cache
from pathlib import Path
import time

import numpy as np
from scipy.stats import binom

from bb72_continuation_certificate import ExtendedLogicalCertificate
from bb72_faults import fixed_count
from bb72_precision import CAP, CASES, DET_BYTES, WIDTHS, Decoder
from bb72_width_mixture import MIXED_SHOTS
from campaign import matrix_states, seal
from factorial import read_json
from run import atomic, block_seed, cases, digest

SHOTS = 128
TARGET = 10
SEED = 261203671
LEDGER_VERSION = 1
METRICS = ("logical", "detector", "block")
HERE = Path(__file__).resolve().parent


def source_hashes():
    names = ("bb72_continuation.py", "bb72_continuation_certificate.py", "bb72_precision.py",
             "bb72_faults.py", "bb72_width_mixture.py")
    return {name:digest(HERE/name) for name in names}


def phase(root, case):
    return root/"continuation"/f"{case:02d}"


def initialize(root, previous):
    iid = previous/"bb72-width-iid.csv"
    checked = read_json(previous/"bb72-width-iid-receipt.json")
    summary = read_json(previous/"bb72-width-receipt.json")
    if checked["sha256"] != digest(iid) or summary["bb72-width-strata.csv"] != digest(previous/"bb72-width-strata.csv"):
        raise ValueError("the preceding representative estimate or stratum audit does not match its receipt")
    with iid.open(newline="") as stream:
        rows = {(int(row["case"]),int(row["k"])):row for row in csv.DictReader(stream)}
    with (previous/"bb72-width-strata.csv").open(newline="") as stream:
        exact = {(int(row["case"]),int(row["fault_count"]),int(row["k"])):row
                 for row in csv.DictReader(stream) if row["fault_count"] in ("0","1")}
    old_design = read_json(previous/"design.json")
    new_design = read_json(root/"design.json")
    if old_design["fault_table_sha256"] != new_design["fault_table_sha256"]:
        raise ValueError("continuation physical sampling table differs")
    for case in CASES:
        directory = phase(root,case)
        directory.mkdir(parents=True,exist_ok=True)
        (directory/"events").mkdir(exist_ok=True)
        _,p = cases()[case]
        present = [rows[case,k] for k in WIDTHS]
        if any(float(row["p"]) != p or int(row["conditional_iid_shots"]) != MIXED_SHOTS[case] for row in present):
            raise ValueError("preceding paired counts have a different measurement point")
        bank = root/f"bank-{case}.json"
        old_bank = read_json(previous/f"bank-{case}.json")
        if any(read_json(bank)[key]!=old_bank[key] for key in ("controls","forms","cap")):
            raise ValueError("continuation changes the decoder")
        exact_weights = [float(binom.pmf(0,3924,p)),float(binom.pmf(1,3924,p))]
        exact_rates = []
        for k in WIDTHS:
            contribution = []
            for metric in METRICS:
                field = f"{metric if metric!='block' else 'block_failures'}_errors"
                contribution.append(sum(exact_weights[f]*int(exact[case,f,k][field])/
                                        int(exact[case,f,k]["conditional_shots"]) for f in (0,1)))
            exact_rates.append(contribution)
        old_counts = [[int(row[f"{metric}_errors"]) for metric in METRICS] for row in present]
        manifest = dict(version=LEDGER_VERSION,case=case,p=p,widths=list(WIDTHS),target=TARGET,shots_per_block=SHOTS,
                        seed=SEED,cap=CAP,previous_shots=MIXED_SHOTS[case],previous_counts=old_counts,
                        exact_rates=exact_rates,remaining_mass=float(binom.sf(1,3924,p)),physical_sites=3924,
                        previous_iid_sha256=digest(iid),previous_receipt_sha256=digest(previous/"bb72-width-iid-receipt.json"),
                        design_sha256=digest(root/"design.json"),bank_sha256=digest(bank),sources=source_hashes())
        dest = directory/"manifest.json"
        if dest.exists() and read_json(dest)!=manifest:
            raise ValueError("existing continuation manifest changed")
        if not dest.exists():
            atomic(dest, manifest)
        if min(row[0] for row in old_counts)>=TARGET:
            done = directory/"complete.json"
            details = dict(manifest_sha256=digest(dest),blocks=0,last_shots=0,shots=MIXED_SHOTS[case],
                           counts=old_counts, status="reached")
            if done.exists() and read_json(done)!=details:
                raise ValueError("existing completed control changed")
            if not done.exists():
                atomic(done,details)


class RepresentativeSampler:
    def __init__(self, root, manifest):
        file = root/"physical-faults.npz"
        if digest(file) != read_json(root/"design.json")["fault_table_sha256"]:
            raise ValueError("physical fault table has changed")
        with np.load(file,allow_pickle=False) as table:
            self.signatures,self.sizes=table["signatures"],table["sizes"]
        self.seed=block_seed(manifest["seed"],manifest["case"])
        p=manifest["p"]
        # Retain the complete tail. Its exact cumulative binomial survival is
        # found by search and a library inversion for sub-machine-scale ranks.
        self.p=p
        self.mass=binom.sf(1,len(self.sizes),p)
        self.probabilities=binom.sf(np.arange(1,65),len(self.sizes),p)

    def sample(self, block):
        rng=np.random.default_rng(block_seed(self.seed,block))
        rank=self.mass*(1.-rng.random(SHOTS))
        rank=np.minimum(rank,np.nextafter(self.mass,0.))
        counts=np.searchsorted(-self.probabilities,-rank,side="right")+1
        tail=counts>=len(self.probabilities)
        if np.any(tail):
            counts[tail]=binom.isf(rank[tail],len(self.sizes),self.p).astype(int)
        if np.any(counts<2):
            raise ValueError("a conditional draw is outside the multiple-fault region")
        packed=np.empty((SHOTS,DET_BYTES+2),np.uint8)
        for count in np.unique(counts):
            selected=counts==count
            packed[selected]=fixed_count(self.signatures,self.sizes,int(count),int(selected.sum()),rng)
        return packed,counts


class DecoderPool:
    def __init__(self, root, case, accelerated=True):
        self.decoder=Decoder(root,case)
        if accelerated:
            self.decoder.certificate=ExtendedLogicalCertificate(self.decoder.certificate)
        self.h,self.l=self.decoder.model.binary_image()

    @lru_cache(maxsize=4096)
    def decode(self, packed_bytes):
        packed=np.frombuffer(packed_bytes,np.uint8)
        trace,winners,states,stop=self.decoder.decode(packed)
        coordinates=matrix_states(self.decoder.model,states)
        syndrome=np.unpackbits(packed,bitorder="little")
        repaired=(self.h@coordinates.T).T&1
        observations=(self.l@coordinates.T).T&1
        words=np.ascontiguousarray(np.packbits(observations,axis=1,bitorder="little")).view("<u2").ravel()
        valid=np.all(repaired==syndrome,axis=1)
        if (not np.array_equal(valid,trace[winners]["valid"])
                or not np.array_equal(words,trace[winners]["logical"])):
            raise ValueError("independent witness projections differ from the decoder")
        return words,valid,stop,states,winners,trace["sweeps"]


def claim(path):
    fd=path.open("a+")
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        return fd
    except BlockingIOError:
        fd.close()
        return None


def load_if_present(path, default):
    try:
        return read_json(path)
    except OSError as exc:
        if exc.errno in (errno.ENOENT,errno.ESTALE):
            return default
        raise


def event_path(directory,index):
    return directory/"events"/f"{index//4096:05d}"/f"{index:08d}.npz"


def reconstruct(raw, inverse, observable, valid):
    truth=np.ascontiguousarray(raw[:,DET_BYTES:]).view("<u2").ravel()
    wrong=observable[inverse]!=truth[:,None]
    detector=~valid[inverse]
    return np.stack((wrong,detector,wrong|detector),axis=-1)


def run_block(directory, index, manifest_sha, sampler, pool):
    raw, faults=sampler.sample(index)
    unique,inverse=np.unique(raw[:,:DET_BYTES],axis=0,return_inverse=True)
    inverse=inverse.reshape(-1)
    info=[pool.decode(key.tobytes()) for key in unique]
    observed,valid,certified,states,winners,sweeps=map(np.asarray,zip(*info,strict=True))
    outcomes=reconstruct(raw,inverse,observed,valid)
    # Sparse witnesses preserve terminal candidates on every width without
    # writing all visited trajectory states to disk.
    u,w,g=np.nonzero(states)
    grouped=np.bincount(u*len(WIDTHS)+w,minlength=len(unique)*len(WIDTHS))
    offsets=np.r_[0,np.cumsum(grouped)]
    target=event_path(directory,index)
    seal(target,dict(raw=raw,faults=faults,inverse=inverse,observed=observed,valid=valid,
                     outcomes=outcomes,proof=certified,winners=winners,sweeps=sweeps,
                     offsets=offsets,groups=g.astype(np.uint16),values=states[u,w,g]))
    atomic(target.with_suffix(".json"),dict(block=index,manifest_sha256=manifest_sha,sha256=digest(target),
                                            counts=outcomes.sum(axis=0).tolist(),
                                            candidate_groups=states.shape[-1],syndromes=len(unique)))


def advance(directory, manifest, manifest_sha):
    done=directory/"complete.json"
    progress=directory/"progress.json"
    lock=claim(directory/"progress.lock")
    if lock is None:
        return
    with lock:
        if done.is_file():
            return
        current=load_if_present(progress,dict(blocks=0,counts=manifest["previous_counts"]))
        count=np.asarray(current["counts"],np.int64)
        index=current["blocks"]
        start=index
        while True:
            event=event_path(directory,index)
            item=load_if_present(event.with_suffix(".json"),None)
            if item is None:
                break
            if item["block"]!=index or item["manifest_sha256"]!=manifest_sha:
                raise ValueError("a checkpoint is from another run")
            add=np.asarray(item["counts"],np.int64)
            if np.all((count+add)[:,0]>=TARGET):
                if item["sha256"]!=digest(event):
                    raise ValueError("changed last event")
                with np.load(event,allow_pickle=False) as raw:
                    sequence=raw["outcomes"]
                if not np.array_equal(sequence.sum(axis=0),add):
                    raise ValueError("last event counts changed")
                all_counts=np.cumsum(sequence,axis=0)+count[None,:,:]
                first=int(np.flatnonzero(np.all(all_counts[:,:,0]>=TARGET,axis=1))[0])
                atomic(done,dict(manifest_sha256=manifest_sha,blocks=index+1,last_shots=first+1,
                                 shots=manifest["previous_shots"]+index*SHOTS+first+1,
                                 counts=all_counts[first].tolist(),status="reached"))
                print("reached",manifest["case"],index,first+1,all_counts[first,:,0].tolist(),flush=True)
                return
            count+=add
            index+=1
        if index!=start:
            atomic(progress,dict(blocks=index,counts=count.tolist(),
                                 shots=manifest["previous_shots"]+index*SHOTS))
            print("prefix",manifest["case"],index,count[:,0].tolist(),flush=True)


def work(root, case, lane, lanes, max_new_blocks=None):
    directory=phase(root,case)
    dest=directory/"manifest.json"
    manifest=read_json(dest)
    bound=digest(dest)
    if manifest["sources"]!=source_hashes() or manifest["bank_sha256"]!=digest(root/f"bank-{case}.json"):
        raise ValueError("unfrozen continuation inputs")
    done=directory/"complete.json"
    if done.is_file():
        return
    sampler=RepresentativeSampler(root,manifest)
    pool=DecoderPool(root,case)
    seen=0
    while not done.is_file():
        head=load_if_present(directory/"progress.json",{"blocks":0})["blocks"]
        chosen=head+(lane-head)%lanes
        # Limit speculative work to a bounded window past the audited prefix.
        indexes=dict.fromkeys((chosen,*range(head,head+2*lanes)))
        for index in indexes:
            target=event_path(directory,index)
            marker=target.with_suffix(".json")
            if marker.is_file() or done.is_file():
                continue
            target.parent.mkdir(exist_ok=True)
            lock=claim(target.with_suffix(".lock"))
            if lock is None:
                continue
            with lock:
                if marker.is_file() or done.is_file():
                    continue
                run_block(directory,index,bound,sampler,pool)
                seen+=1
            break
        else:
            time.sleep(.5)
        advance(directory,manifest,bound)
        if max_new_blocks is not None and seen>=max_new_blocks:
            return


def qualify(root, case):
    manifest=read_json(phase(root,case)/"manifest.json")
    trial=RepresentativeSampler(root,manifest)
    solver=DecoderPool(root,case)
    old=DecoderPool(root,case,accelerated=False)
    raw,_=trial.sample(10628177+case)
    # Include every fault count represented in the qualification tile.
    randomized,_=np.unique(raw[:,:DET_BYTES],axis=0,return_inverse=True)
    chosen=randomized[np.linspace(0,len(randomized)-1,12,dtype=int)]
    count=0
    for pattern in chosen:
        a=solver.decode(pattern.tobytes())
        b=old.decode(pattern.tobytes())
        if not np.array_equal(a[0],b[0]) or not np.array_equal(a[1],b[1]):
            raise ValueError("extended certificate disagrees with the frozen decoder")
        count+=a[2]>0 and b[2]==0
    atomic(phase(root,case)/"qualification.json",dict(case=case,syndromes=len(chosen),
          expanded_certificates=int(count),sources=source_hashes(),status="passed"))
    print("qualified",case,len(chosen),count,flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    modes=parser.add_subparsers(dest="mode",required=True)
    modes.add_parser("init").add_argument("previous",type=Path)
    modes.add_parser("qualify").add_argument("case",type=int,choices=CASES)
    m=modes.add_parser("work")
    m.add_argument("case",type=int,choices=CASES)
    m.add_argument("lane",type=int)
    m.add_argument("lanes",type=int)
    m.add_argument("--max-new-blocks",type=int)
    args=parser.parse_args()
    if args.mode=="init":
        initialize(args.root,args.previous)
    elif args.mode=="qualify":
        qualify(args.root,args.case)
    else:
        work(args.root,args.case,args.lane,args.lanes,args.max_new_blocks)
