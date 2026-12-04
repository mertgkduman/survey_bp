"""Reconstruct representative BB72 continuation samples and audit their outcomes."""

import argparse
from pathlib import Path

import numpy as np

from bb72_continuation import (CAP, CASES, DET_BYTES, METRICS, SHOTS, TARGET, WIDTHS,
                               DecoderPool, RepresentativeSampler, event_path, phase,
                               reconstruct)
from campaign import matrix_states
from factorial import read_json
from run import atomic, digest

AUDIT_LANES = 80
ADJACENT = tuple(zip(range(1, len(WIDTHS) - 1), range(2, len(WIDTHS))))
PAIRS = tuple((0, i) for i in range(1, len(WIDTHS))) + ADJACENT
PAIR_METRICS = (0, 2)


def paired_outcomes(outcomes):
    left, right = np.asarray(PAIRS).T
    reference = outcomes[:, left][:, :, PAIR_METRICS]
    candidate = outcomes[:, right][:, :, PAIR_METRICS]
    return np.stack(((reference & ~candidate).sum(axis=0),
                     (~reference & candidate).sum(axis=0)), axis=-1)


def audited_tile(directory,index,manifest_sha,pool,sampler,take,variant=None,*,include_outcomes=False):
    path=event_path(directory,index)
    marker=read_json(path.with_suffix(".json"))
    if (marker["block"]!=index or marker["manifest_sha256"]!=manifest_sha
            or marker.get("certificate_variant_sha256")!=variant
            or marker["sha256"]!=digest(path)):
        raise ValueError("the width continuation ledger differs from its frozen identity")
    raw,faults=sampler.sample(index)
    unique,inverse=np.unique(raw[:,:DET_BYTES],axis=0,return_inverse=True)
    inverse=inverse.reshape(-1)
    with np.load(path,allow_pickle=False) as event:
        for name,value in (("raw",raw),("faults",faults),("inverse",inverse)):
            if not np.array_equal(event[name],value):
                raise ValueError("a representative physical fault sample changed")
        offsets,groups,values=(event[name] for name in ("offsets","groups","values"))
        n=len(unique)
        width=len(WIDTHS)
        g=len(pool.decoder.priors)
        if (marker["candidate_groups"]!=g or marker["syndromes"]!=n
                or len(offsets)!=n*width+1 or offsets[0]!=0 or offsets[-1]!=len(groups)
                or len(groups)!=len(values) or np.any(np.diff(offsets)<0) or np.any(groups>=g)):
            raise ValueError("a sparse candidate witness is malformed")
        owners=np.repeat(np.arange(n*width),np.diff(offsets))
        if np.any(np.diff(owners.astype(np.int64)*g+groups)<=0):
            raise ValueError("a sparse candidate witness has repeated states")
        states=np.zeros((n*width,g),np.uint8)
        states[owners,groups]=values
        states=states.reshape(n,width,g)
        target=np.unpackbits(unique,axis=1,bitorder="little")
        valid=np.empty((n,width),bool)
        observe=np.empty((n,width),np.uint16)
        for w in range(width):
            coordinates=matrix_states(pool.decoder.model,states[:,w])
            valid[:,w]=np.all(((pool.h@coordinates.T).T&1)==target,axis=1)
            bits=(pool.l@coordinates.T).T&1
            observe[:,w]=np.ascontiguousarray(np.packbits(bits,axis=1,bitorder="little")).view("<u2").ravel()
        if not np.array_equal(valid,event["valid"]) or not np.array_equal(observe,event["observed"]):
            raise ValueError("original-problem projections differ from the output ledger")
        proof,winners,sweeps=(event[name] for name in ("proof","winners","sweeps"))
        path_end=np.where(proof,proof,WIDTHS[-1])
        path_grid=np.arange(1+WIDTHS[-1])[None,:]
        live=path_grid<=path_end[:,None]
        expected_k=np.minimum(np.asarray(WIDTHS)[None,1:],path_end[:,None])
        if (np.any(winners[:,0]!=0) or np.any(winners[:,1:]<1) or np.any(winners[:,1:]>expected_k)
                or np.any(sweeps[live]<0) or np.any(sweeps[live]>CAP) or np.any(sweeps[~live]!=-1)):
            raise ValueError("a winning path lies outside its allowed visited prefix")
        certified=np.flatnonzero((proof>0)&target.any(axis=1))
        for item in certified:
            w=np.searchsorted(WIDTHS,proof[item])
            # Width one is the separate control, even when affine path one suffices.
            w=max(1,w)
            chosen=states[item,w]
            nll=float(np.add.accumulate(pool.decoder.priors[np.arange(g),chosen])[-1])
            syndrome=int.from_bytes(unique[item].tobytes(),"little")
            if not valid[item,w] or not pool.decoder.certificate.same_logical(syndrome,int(observe[item,w]),nll):
                raise ValueError("a truncated trajectory has no sufficient likelihood certificate")
        outcomes=reconstruct(raw,inverse,observe,valid)
        if not np.array_equal(outcomes,event["outcomes"]) or outcomes.sum(axis=0).tolist()!=marker["counts"]:
            raise ValueError("false logical, detector or block tally")
        replay=set(np.unique(inverse[:take][outcomes[:take,-1,0]]).tolist())
        if index % 401 == 0:
            replay.add(index % n)
        for item in sorted(replay):
            trace,selected,_,_=pool.decoder.decode(unique[item],use_certificate=False)
            if (not np.array_equal(trace[selected]["logical"],observe[item])
                    or not np.array_equal(trace[selected]["valid"],valid[item])):
                raise ValueError("full canonical replay changed a logical or detector outcome")
    included=outcomes[:take]
    return (included if include_outcomes else included.sum(axis=0)),marker["sha256"]


def audit(root,task,*,prefix=False):
    case,lane=divmod(task,AUDIT_LANES)
    directory=phase(root,case)
    manifest_path=directory/"manifest.json"
    checkpoint_path=directory/("preaudit-prefix.json" if prefix else "complete.json")
    manifest=read_json(manifest_path)
    checkpoint=read_json(checkpoint_path)
    binding=digest(manifest_path)
    checkpoint_sha=digest(checkpoint_path)
    auditor_sha=digest(Path(__file__))
    reached=min(x[0] for x in checkpoint["counts"])>=TARGET
    if checkpoint["manifest_sha256"]!=binding or reached==prefix:
        raise ValueError("checkpoint does not match its audited threshold status")
    audit_dir=directory/("preaudits" if prefix else "audits")
    audit_dir.mkdir(exist_ok=True)
    destination=audit_dir/f"{lane:02d}.json"
    if destination.exists():
        old=read_json(destination)
        if (old["complete_sha256"]!=checkpoint_sha or old["manifest_sha256"]!=binding
                or old["auditor_sha256"]!=auditor_sha):
            raise ValueError("completed audit lane has different ancestry")
        return
    verified=np.zeros((len(WIDTHS),len(METRICS)),np.int64)
    paired=np.zeros((len(PAIRS),len(PAIR_METRICS),2),np.int64)
    last_logical=None
    shots=0
    chain=[]
    pending=range(lane,checkpoint["blocks"],AUDIT_LANES)
    cache=directory/"preaudits"/f"{lane:02d}.json"
    if not prefix and cache.is_file():
        old=read_json(cache)
        preaudit=directory/"preaudit-prefix.json"
        audited_blocks=read_json(preaudit)["blocks"]
        if (old["case"]!=case or old["lane"]!=lane or old["manifest_sha256"]!=binding
                or old["auditor_sha256"]!=auditor_sha or old["complete_sha256"]!=digest(preaudit)
                or old["last_logical"] is not None or old["shots"]!=len(old["events"])*SHOTS
                or audited_blocks>=checkpoint["blocks"]
                or [i for i,_ in old["events"]]!=list(range(lane,audited_blocks,AUDIT_LANES))):
            raise ValueError("preaudit did not verify a full prefix of this stopping ledger")
        chain=old["events"]
        shots=old["shots"]
        verified+=old["counts"]
        paired+=old["paired"]
        pending=pending[len(chain):]
    if pending:
        sampler=RepresentativeSampler(root,manifest)
        pools={None:DecoderPool(root,case)}
        backends={}
        if (root/"native"/"variant.json").is_file():
            from bb72_continuation_native import pool as native_pool, verify_variant
            backends[verify_variant(root)]=native_pool
        if (root/"native"/"deeper"/"variant.json").is_file():
            from bb72_continuation_deeper import pool as deeper_pool, verify
            backends[verify(root)]=deeper_pool
        for index in pending:
            last=not prefix and index==checkpoint["blocks"]-1
            keep=checkpoint["last_shots"] if last else SHOTS
            marker=read_json(event_path(directory,index).with_suffix(".json"))
            backend=marker.get("certificate_variant_sha256")
            if backend not in pools:
                if backend not in backends:
                    raise ValueError("an unqualified certificate variant wrote a ledger")
                pools[backend]=backends[backend](root,case)
            outcomes,sha=audited_tile(directory,index,binding,pools[backend],sampler,keep,backend,
                                      include_outcomes=True)
            verified+=outcomes.sum(axis=0)
            paired+=paired_outcomes(outcomes)
            if last:
                last_logical=outcomes[-1,:,0].astype(int).tolist()
            shots+=keep
            chain.append((index,sha))
            if len(chain)%64==0:
                print(case,lane,len(chain),shots,flush=True)
    atomic(destination,dict(case=case,lane=lane,manifest_sha256=binding,complete_sha256=checkpoint_sha,
           auditor_sha256=auditor_sha,shots=shots,counts=verified.tolist(),events=chain,
           paired=paired.tolist(),last_logical=last_logical))
    print("audited",case,lane,shots,flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("task",type=int,choices=range(len(CASES)*AUDIT_LANES))
    parser.add_argument("--prefix",action="store_true")
    args=parser.parse_args()
    audit(args.root,args.task,prefix=args.prefix)


if __name__=="__main__":
    main()
