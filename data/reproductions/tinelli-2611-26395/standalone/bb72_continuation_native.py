"""Native implementation of the optional exact BB72 candidate certificate."""

import argparse
import ctypes as ct
from pathlib import Path
import time

import numpy as np

import bb72_continuation as continuation
from bb72_continuation import DET_BYTES, DecoderPool, RepresentativeSampler, phase
from bb72_precision import stimulus
from factorial import read_json
from run import atomic, digest

HERE=Path(__file__).resolve().parent


class NativeLogicalCertificate:
    """Use a bounded native search for deeper certificates; the BP kernel is shared."""

    def __init__(self, reference, library):
        self.base=reference.base
        self.lib=ct.CDLL(str(library))
        ptr=ct.c_void_p
        self.lib.make_model.argtypes=[ct.c_int,ptr,ptr,ptr,ptr]
        self.lib.make_model.restype=ptr
        self.lib.same_logical.argtypes=[ptr,ptr,ct.c_uint16,ct.c_double,ct.c_int]
        self.lib.same_logical.restype=ct.c_bool
        self.lib.destroy_model.argtypes=[ptr]
        words=np.empty((len(self.base.entries),7),"<u8")
        cost=np.empty(len(words),np.float64)
        obs=np.empty(len(words),np.uint16)
        owner=np.empty(len(words),np.int32)
        for i,(w,g,s,o) in enumerate(self.base.entries):
            words[i]=np.frombuffer(s.to_bytes(56,"little"),"<u8")
            cost[i],obs[i],owner[i]=w,o,g
        self.model=self.lib.make_model(len(words),words.ctypes.data,cost.ctypes.data,obs.ctypes.data,owner.ctypes.data)

    def same_logical(self,syndrome,logical,cost):
        cap=cost-self.base.zero_cost+self.base.margin
        if cap<self.base.min_triple:
            return self.base.same_logical(syndrome,logical,cost)
        words=np.frombuffer(syndrome.to_bytes(56,"little"),"<u8")
        return self.lib.same_logical(self.model,words.ctypes.data,logical,cap,240000)


def signatures(root):
    return dict(bridge_sha256=digest(Path(__file__)),
                native_source_sha256=digest(HERE/"bb72_continuation_native.cc"),
                library_sha256=digest(root/"native/certificate.so"),
                python_runner_sha256=digest(HERE/"bb72_continuation.py"))


def pool(root,case):
    decoded=DecoderPool(root,case)
    decoded.decoder.certificate=NativeLogicalCertificate(decoded.decoder.certificate,root/"native/certificate.so")
    return decoded


def verify_variant(root):
    path=root/"native/variant.json"
    identity=read_json(path)
    if identity["sources"]!=signatures(root):
        raise ValueError("the native certificate variant has changed")
    for case,sha in identity["qualification_sha256"].items():
        if digest(root/"native"/f"qualification-{case}.json")!=sha:
            raise ValueError("the native variant qualification changed")
    return digest(path)


def qualify(root,previous,case):
    native=pool(root,case)
    bare=DecoderPool(root,case,accelerated=False)
    checked=certifications=0
    speeds=[]
    for count in (2,3,4,5,6):
        raw,_=stimulus(root,case,count,1073746+case,12)
        for pattern in raw[:,:DET_BYTES]:
            before=time.monotonic()
            trace,picks,_,_=bare.decoder.decode(pattern,use_certificate=False)
            canonical=trace[picks][["valid","logical"]]
            seconds=time.monotonic()-before
            before=time.monotonic()
            observed,valid,proof,*_=native.decode(pattern.tobytes())
            if not np.array_equal(observed,canonical["logical"]) or not np.array_equal(valid,canonical["valid"]):
                raise ValueError("native proof disagrees with full canonical decoding")
            speeds.append((count,seconds,time.monotonic()-before))
            checked+=1
            certifications+=proof>0
    shortcut=RepresentativeSampler(root,read_json(phase(root,case)/"manifest.json"))
    physical,_=shortcut.sample(2147471+case)
    for shot in physical[:16]:
        trace,picks,_,_=bare.decoder.decode(shot[:DET_BYTES],use_certificate=False)
        observed,valid,proof,*_=native.decode(shot[:DET_BYTES].tobytes())
        if not np.array_equal(observed,trace[picks]["logical"]) or not np.array_equal(valid,trace[picks]["valid"]):
            raise ValueError("native proof disagrees on the representative physical sample")
        checked+=1
        certifications+=proof>0
    rare=0
    for path in sorted((previous/"rare").glob(f"{case}-*.npz")):
        marker=read_json(path.with_suffix(".json"))
        if marker["sha256"]!=digest(path):
            raise ValueError("rare qualification input failed its earlier receipt")
        with np.load(path,allow_pickle=False) as selected:
            for i,raw in enumerate(selected["raw"]):
                obs,valid,*_=native.decode(raw[:DET_BYTES].tobytes())
                truth=int.from_bytes(raw[DET_BYTES:].tobytes(),"little")
                if (not np.array_equal(obs!=truth,selected["logical_wrong"][i])
                        or not np.array_equal(~valid,selected["detector_wrong"][i])):
                    raise ValueError("the native certificate disagrees on an established rare case")
                rare+=1
    atomic(root/"native"/f"qualification-{case}.json",dict(case=case,status="passed",canonical_full_replays=checked,
                              certified=int(certifications),rare_replays=rare,sources=signatures(root),
                              seconds= np.asarray(speeds).tolist()))
    print("native qualified",case,checked,certifications,rare,flush=True)


def register(root):
    sources=signatures(root)
    qualifications={}
    for case in range(3):
        path=root/"native"/f"qualification-{case}.json"
        qualified=read_json(path)
        if qualified["status"]!="passed" or qualified["sources"]!=sources or qualified["canonical_full_replays"]!=76:
            raise ValueError("the native certificate lacks a matching qualification")
        qualifications[str(case)]=digest(path)
    target=root/"native/variant.json"
    identity=dict(semantics="exact original-model certificate",sources=sources,qualification_sha256=qualifications)
    if target.exists() and read_json(target)!=identity:
        raise ValueError("the native worker variant already has a different identity")
    if not target.exists():
        atomic(target,identity)


def work(root,case,lane,lanes,max_new_blocks):
    verify=verify_variant(root)

    def attest(path,values):
        # Only immutable emitted-tile receipts acquire the backend attestation.
        if "candidate_groups" in values and "block" in values and "sha256" in values:
            values=values | {"certificate_variant_sha256":verify}
        atomic(path,values)

    # Reuse the sealed writer and exact chronological stop of the frozen runner.
    # These two substitutions live inside this worker process.
    continuation.DecoderPool=pool
    continuation.atomic=attest
    continuation.work(root,case,lane,lanes,max_new_blocks)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    commands=parser.add_subparsers(dest="mode",required=True)
    q=commands.add_parser("qualify")
    q.add_argument("previous",type=Path)
    q.add_argument("case",type=int,choices=range(3))
    commands.add_parser("register")
    w=commands.add_parser("work")
    w.add_argument("case",type=int,choices=range(3))
    w.add_argument("lane",type=int)
    w.add_argument("lanes",type=int)
    w.add_argument("--max-new-blocks",type=int)
    args=parser.parse_args()
    if args.mode=="qualify":
        qualify(args.root,args.previous,args.case)
    elif args.mode=="register":
        register(args.root)
    else:
        work(args.root,args.case,args.lane,args.lanes,args.max_new_blocks)
