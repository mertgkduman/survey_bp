# Decoding experiment status, November 23 at 1:07 p.m. ET

One decoding worker was running on 20 CPUs. It is the final GB126 K256
damping confirmation at p = 0.03. Its collector is queued behind it.

| Campaign | Status |
| --- | --- |
| Original aSCED including tie controls | 177/178 complete. GB126 K256 at p = 0.03 timed out at 97 failures in 651,520 published shots. |
| aSCED sum-product damping | 25/26 complete. GB46 and Toric128 reuse 18 original control points. GB126 has seven completed confirmations and one running. |
| aSCED CUDA replay | 146/146 audited on 19,186,596 matched shots. All 31 CPU/GPU outcome-category changes were on GB126. |
| Standalone BP on aSCED codes | 78/78 audited. Tuned binary BP lowers LER versus regular BP at all 26 rates, and tuned Q-BP lowers it again at all 26. |
| PriorTilt paper reproduction | 39/39 XZ and 2/2 XYZ audited. All published ordinates lie within their local pointwise intervals. |
| Regular and tuned BP on PriorTilt circuits | 28/28 audited. |
| Advanced circuit decoder tuning | 11/11 audited. Mean sweeps decreased at all 11 points, with lower LER estimates at three and higher estimates at eight. |
| Native p-bit and PriorTilt comparison | 84/84 paired points audited. |
| Native majority voting | 40/42 paired points stopped. The remaining BB144 XYZ workers timed out. Final audit 62236863 is blocked by its all-success dependency. |

MacKay, Yao BPGD, Roffe, and both LP1054 studies remain complete.

## GB126 K256 damping

The new p = 0.04 confirmation reached 400 failures in 411,532 shots at
d = 0.2. The d = 0.1 control reached 400 in 402,056. Block LER fell
2.3%, from 0.00099489 to 0.00097198, with overlapping pointwise
intervals. On the 402,056 common shots, tuning avoided 20 failures
and introduced nine. Mean BP sweeps were 38,600.34 versus 38,601.13
per shot. Both point ledgers passed a fresh chunk and outcome-count
verification.

The seven completed GB126 rates show 0.7% to 4.3% lower LER at d = 0.2
and overlapping pointwise intervals. Across the 526,349 common retained
shots at those rates, tuning avoided 96 failures and introduced 32.

The running p = 0.03 tune has 90 failures in 643,328 shots, up by
184,320 shots since Nov. 22. The timed-out control had 96 failures on
that same prefix. On the matched shots, tuning avoided nine failures
and added three. These are interim counts.

[Rate-level damping results](damping-confirmation.csv)

## Outstanding audits

- The damping collector 62237250 is waiting for the running p = 0.03
  task 62237249_0. The task has a Nov. 25 4:10 p.m. ET wall-time deadline.
- The original aSCED collector successfully published 177 finished
  points and the timed-out checkpoint. The original p = 0.03 control
  is outside the live queue.
- Native majority baselines and valid-only voting remain at four X errors
  and five Z errors in 41,216 shots per basis on BB144 XYZ. The all-vote
  arm stopped in both bases.

[Current Slurm jobs](scheduler.psv) · [Accounting](accounting.psv)
