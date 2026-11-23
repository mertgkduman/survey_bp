"""Compare complete CUDA and CPU decoder calls on identical retained circuit shots."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from statistics import median
import time

import numpy as np
from numba import cuda, njit

from bp_registry.canonical.compiled import _candidate_matches
from bp_registry.canonical.prior_tilt import sweep, tilt
from bp_registry.circuit.paper_decoders import beam, relay, segment
from kernels import decode


@njit
def screen(rows, cols, prior, syndrome, cap):
    old, post = prior[cols].copy(), prior.copy()
    new, c2v = np.empty_like(old), np.empty_like(old)
    count = np.zeros(len(prior), np.int16)
    candidate, previous = np.zeros(len(prior), np.uint8), np.zeros(len(prior), np.uint8)
    for i in range(cap):
        sweep(rows, cols, len(prior), old, syndrome, prior, c2v, post, candidate, new)
        old, new = new, old
        for v in range(len(prior)):
            count[v] += int(candidate[v] != previous[v])
            previous[v] = candidate[v]
        if _candidate_matches(rows, cols, candidate, syndrome):
            return candidate, True, i+1, count
    return candidate, False, cap, count


@njit
def cpu_sf(rows, cols, prior, syndrome, parity):
    candidate, valid, steps, counts = screen(rows, cols, prior, syndrome, 20)
    if not valid:
        prior_edges = prior[cols].copy()
        fixed, gamma = np.full(len(prior), -1, np.int8), np.zeros(len(prior))
        for _ in range(4):
            v = int(np.argmax(counts))
            counts[v] = -1
            row = segment(rows, cols, prior, syndrome ^ parity[:, v], fixed, prior_edges,
                          prior, gamma, 5, False)
            steps += row[5]
            if row[4] and not valid:
                candidate = row[0].copy()
                candidate[v] ^= np.uint8(1)
                valid = True
    return candidate, valid, steps, 2*len(cols)*steps


@njit(nogil=True)
def cpu_batch(method, rows, cols, prior, syndromes, shots, parity, degree, initial, cap,
              rounds, ends, phases, memory, seed):
    candidates = np.empty((len(shots), len(prior)), np.uint8)
    metrics = np.empty((len(shots), 3), np.int64)
    for i in range(len(shots)):
        syndrome = syndromes[i]
        if method == 0:
            row = tilt(rows, cols, prior, syndrome, initial, cap, rounds, ends, phases, seed, shots[i])
            candidate, valid, steps, updates = row[0], row[2], row[3], row[4]
        elif method == 1:
            row = relay(rows, cols, prior, syndrome, initial, cap, rounds,
                        memory[0], memory[1], memory[2], seed, shots[i])
            candidate, valid, steps, updates = row[0], row[2], row[3], row[4]
        elif method == 2:
            row = beam(rows, cols, prior, syndrome, initial, cap, 32, rounds, degree)
            candidate, valid, steps, updates = row[0], row[2], row[3], row[4]
        else:
            candidate, valid, steps, updates = cpu_sf(rows, cols, prior, syndrome, parity)
        candidates[i] = candidate
        metrics[i, 0], metrics[i, 1], metrics[i, 2] = int(valid), steps, updates
    return candidates, metrics


@njit
def beam_scores(fixed, sums, steps):
    scores = np.zeros(len(fixed))
    for i in range(len(fixed)):
        for v in range(fixed.shape[1]):
            if fixed[i, v] < 0:
                scores[i] += abs(sums[i, v])
        scores[i] /= steps[i]
    return scores


class Gpu:
    def __init__(self, model, capacity, ends, phases):
        self.capacity = capacity
        cols = model.variables
        n, m = len(model.prior_llrs), len(model.row_ptr)-1
        self.n, self.e = n, len(cols)
        self.degrees = np.bincount(cols, minlength=n)
        ptr = np.r_[0, np.cumsum(self.degrees)]
        self.graph = tuple(cuda.to_device(x) for x in (
            model.row_ptr, cols, ptr, np.argsort(cols, kind='stable'), model.prior_llrs))
        self.phase = tuple(cuda.to_device(x) for x in (ends, phases))
        self.inputs = tuple(cuda.device_array(shape, dtype) for shape, dtype in (
            ((capacity,m),np.uint8), (capacity,np.int64), ((capacity,n),np.int8)))
        self.buffers = tuple(cuda.device_array(shape,dtype) for shape,dtype in (
            ((capacity,self.e),np.float64), ((capacity,self.e),np.float64), ((capacity,6,n),np.float64),
            ((capacity,n),np.uint8), ((capacity,n),np.uint8), ((capacity,n),np.int16),
            ((capacity,n),np.uint8), ((capacity,3),np.int64)))

    def call(self, method, syndromes, ids, initial, segment_cap=0, repeats=0, seed=0,
             memory=(0.,0.,0.), fixed=None, inherited=None, detail=False):
        if len(ids)>self.capacity:
            output = [self.call(method, syndromes[a:b], ids[a:b], initial, segment_cap, repeats, seed, memory,
                                None if fixed is None else fixed[a:b], None if inherited is None else inherited[a:b], detail)
                      for a in range(0,len(ids),self.capacity) for b in (a+self.capacity,)]
            return tuple(np.concatenate(x) for x in zip(*output,strict=True))
        k = len(ids)
        if fixed is None:
            fixed = np.full((k,self.n),-1,np.int8)
        for device, source in zip(self.inputs, (syndromes, ids, fixed), strict=True):
            device[:k].copy_to_device(np.ascontiguousarray(source))
        if inherited is not None:
            self.buffers[0][:k].copy_to_device(np.ascontiguousarray(inherited))
        decode[k,128](*self.graph,*self.inputs,seed,method,initial,segment_cap,repeats,
                      *self.phase,*memory,inherited is None,*self.buffers)
        stats = self.buffers[-1][:k].copy_to_host()
        if stats[:,2].any():
            raise FloatingPointError('nonfinite CUDA BP state')
        candidate = self.buffers[4][:k].copy_to_host()
        if method == 3:
            return candidate, stats[:,:2], self.buffers[5][:k].copy_to_host()
        if detail:
            state = self.buffers[2][:k].copy_to_host()
            return candidate, stats[:,:2], self.buffers[0][:k].copy_to_host(), state[:,2].copy()
        return candidate, stats[:,:2]

    def beam(self, syndrome, ids):
        result, status, messages, sums = self.call(0,syndrome,ids,40,detail=True)
        stats = np.column_stack((status, 2*self.e*status[:,1]))
        front = {i:[(np.full(self.n,-1,np.int8),messages[i],sums[i])] for i in np.flatnonzero(~status[:,0].astype(bool))}
        speculative_steps = 0
        for depth in range(10):
            pending = []
            for index, parents in front.items():
                for mask, old, accumulated in parents:
                    eligible = np.flatnonzero((mask<0)&(self.degrees>2))
                    v = 0 if depth==0 else -1
                    if eligible.size:
                        best = int(eligible[np.argmin(np.abs(accumulated[eligible]))])
                        if depth or abs(accumulated[best])<abs(accumulated[0]):
                            v = best
                    if v>=0:
                        for bit in (0,1):
                            reduced = mask.copy(); reduced[v]=bit
                            pending.append((index,reduced,old))
            if not pending:
                break
            indices = np.array([p[0] for p in pending])
            masks = np.stack([p[1] for p in pending])
            old = np.stack([p[2] for p in pending])
            candidates, counts, outgoing, totals = self.call(0,syndrome[indices],ids[indices],30,
                                                             fixed=masks,inherited=old,detail=True)
            scores = beam_scores(masks,totals,counts[:,1])
            active_edges = self.e - (masks>=0)@self.degrees
            front = {}
            for i,index in enumerate(indices):
                valid,steps = counts[i]
                if stats[index,0]:
                    speculative_steps += int(steps)
                    continue
                stats[index,1:] += (steps,2*active_edges[i]*steps)
                if valid:
                    result[index],stats[index,0] = candidates[i],1
                    front.pop(index,None)
                else:
                    front.setdefault(index,[]).append(i)
            front = {index:[(masks[i],outgoing[i],totals[i]) for i in
                            sorted(children,key=lambda i:(scores[i],i),reverse=True)[:32]]
                     for index,children in front.items()}
        return result,stats,speculative_steps

    def sf(self, syndrome, ids, parity):
        candidate,stats,oscillations = self.call(3,syndrome,ids,20)
        valid, steps = stats[:,0],stats[:,1]
        failures = np.flatnonzero(~valid.astype(bool))
        if failures.size:
            ranked = np.argsort(-oscillations[failures],axis=1,kind='stable')[:,:4].ravel()
            indices = np.repeat(failures,4)
            results, attempts = self.call(0,syndrome[indices]^parity[:,ranked].T,ids[indices],5)
            for j,index in enumerate(indices):
                steps[index] += attempts[j,1]
                if attempts[j,0] and not valid[index]:
                    candidate[index] = results[j]
                    candidate[index,ranked[j]] ^= np.uint8(1)
                    valid[index] = 1
        return candidate,np.column_stack((valid,steps,2*self.e*steps)),0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--method',type=int,choices=range(4),required=True)
    parser.add_argument('--shots',type=int,default=128)
    parser.add_argument('--hard',type=int,default=16)
    parser.add_argument('--capacity',type=int,default=128)
    parser.add_argument('--repeats',type=int,default=3)
    args = parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    root = Path('data/reproductions/priortilt-2611-13373')
    spec = importlib.util.spec_from_file_location('frozen_prior',root/'run.py')
    run = importlib.util.module_from_spec(spec); spec.loader.exec_module(run)
    names = ('priortilt','relay','beam','bpsf')
    plan = json.loads((root/'plan.json').read_text())
    jobs = {j['method']:j for j in plan['jobs'] if j['code']=='BB144' and j['p']==0.003}
    baseline = jobs['priortilt']
    _,model = run.case_model(baseline,'z')
    noise = root/'results/noise/BB144-p003000-z/00000000.npz'
    digest = sha256(noise.read_bytes()).hexdigest()
    assert digest==json.loads(noise.with_suffix('.json').read_text())['sha256']
    with np.load(noise,allow_pickle=False) as saved:
        syndromes = np.unpackbits(saved['detectors'],axis=1,bitorder='little',count=model.table.check_count)^model.syndrome_bias
        observations = np.unpackbits(saved['observables'],axis=1,bitorder='little',count=len(model.observable_bias))
    control = run.spec_for(baseline)
    ends, phases = np.array(control.ends,np.int64), np.array(control.phases,np.float64)
    relay_spec = run.spec_for(jobs['relay'])
    memory = (relay_spec.first_gamma,relay_spec.gamma_low,relay_spec.gamma_high)
    initial, cap, rounds = ((control.initial,control.round_len,control.rounds),(80,60,300),(40,30,10),(20,5,4))[args.method]
    seed = run.seed(plan,jobs.get(names[args.method],baseline),'z','policy')
    rows, cols, prior = model.row_ptr, model.variables, model.prior_llrs
    parity = np.zeros((len(rows)-1,len(prior)),np.uint8)
    parity[np.repeat(np.arange(len(rows)-1),np.diff(rows)),cols] = 1
    degree = np.bincount(cols,minlength=len(prior))
    hard = []
    for i in range(args.shots,len(syndromes)):
        if not screen(rows,cols,prior,syndromes[i],40)[1]:
            hard.append(i)
            if len(hard)==args.hard:
                break
    assert len(hard)==args.hard
    gpu = Gpu(model,args.capacity,ends,phases)
    def cpu(indices):
        return cpu_batch(args.method,rows,cols,prior,syndromes[indices],indices,parity,degree,
                         initial,cap,rounds,ends,phases,memory,seed)
    def device(indices):
        observed = syndromes[indices]
        if args.method==2:
            return gpu.beam(observed,indices)
        if args.method==3:
            return gpu.sf(observed,indices,parity)
        cand, stats = gpu.call(args.method+1,observed,indices,initial,cap,rounds,seed,memory)
        return cand,np.column_stack((stats,2*len(cols)*stats[:,1])),0
    warm=np.array([0]); cpu(warm); device(warm)
    record = dict(method=names[args.method],device=cuda.get_current_device().name.decode(),noise_sha256=digest,
                  gpu_capacity=args.capacity,
                  geometry={'variables':len(prior),'edges':len(cols),'checks':len(rows)-1},
                  config={'initial':initial,'segment':cap,'rounds':rounds,'seed':seed}, samples={})
    for name,indices in (('unfiltered',np.arange(args.shots)),('hard',np.array(hard,np.int64))):
        print('benchmarking',name,len(indices),flush=True)
        host, result = {}, {}
        def time_call(label, f):
            times=[]
            for _ in range(args.repeats):
                start=time.perf_counter(); value=f(); times.append(time.perf_counter()-start)
            host[label]=times
            return value
        cpu_result = time_call('cpu1_seconds',lambda:cpu(indices))
        with ThreadPoolExecutor(max_workers=4) as pool:
            slices=np.array_split(indices,4)
            def parallel():
                chunks=list(pool.map(cpu,slices))
                return tuple(np.concatenate(arrays) for arrays in zip(*chunks,strict=True))
            parallel_result=time_call('cpu4_seconds',parallel)
        assert all(np.array_equal(x,y) for x,y in zip(cpu_result,parallel_result,strict=True))
        gpu_result = time_call('gpu_seconds',lambda:device(indices))
        cpu_c,cpu_work = cpu_result
        gpu_c,gpu_work,extra = gpu_result
        sample = indices[:min(len(indices),8)]
        for label, func in (('cpu1_serial_latency_seconds',cpu),('gpu_serial_latency_seconds',device)):
            values=[]
            for index in sample:
                start=time.perf_counter(); func(np.array([index])); values.append(time.perf_counter()-start)
            host[label]=values
        results=[]
        for candidate,work in ((cpu_c,cpu_work),(gpu_c,gpu_work)):
            actual = (candidate@parity.T)%2
            assert np.array_equal(np.all(actual == syndromes[indices],axis=1),work[:,0].astype(bool)) or args.method < 3
            prediction = (candidate@model.observable_matrix.T)%2 ^ model.observable_bias
            results.append(np.any(prediction!=observations[indices],axis=1))
        match_c = np.all(cpu_c==gpu_c,axis=1)
        match_w = np.all(cpu_work==gpu_work,axis=1)
        result.update(shots=len(indices), timing=host, candidate_diffs=int(np.count_nonzero(~match_c)),
                      work_diffs=int(np.count_nonzero(~match_w)), outcome_diffs=int(np.count_nonzero(results[0]!=results[1])),
                      nonconverged=int(np.count_nonzero(cpu_work[:,0]==0)),
                      cpu_sweeps=int(cpu_work[:,1].sum()),extra_gpu_sweeps=int(extra),
                      speedup_vs_cpu1=median(host['cpu1_seconds'])/median(host['gpu_seconds']),
                      speedup_vs_cpu4=median(host['cpu4_seconds'])/median(host['gpu_seconds']))
        record['samples'][name]=result
        np.savez_compressed(args.output/f'{names[args.method]}-{name}.npz', ids=indices,syndrome=syndromes[indices],
                            observed=observations[indices],cpu_candidate=cpu_c,gpu_candidate=gpu_c,cpu_work=cpu_work,
                            gpu_work=gpu_work,cpu_failures=results[0],gpu_failures=results[1])
        print(name,result,flush=True)
    (args.output/f'{names[args.method]}.json').write_text(json.dumps(record,indent=2)+'\n')


if __name__=='__main__':
    main()
