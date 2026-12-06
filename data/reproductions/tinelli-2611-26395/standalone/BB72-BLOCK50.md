# BB72 K=256 at 50 block failures per rate

This Figure 3 curve uses the tuned BB72 Z-memory aSCED decoder with 256 paths and at most 32 BP sweeps per path. A block failure is a detector mismatch or a wrong logical prediction. The [audited table](bb72-block50.csv) also gives logical and detector counts and mean executed BP sweeps per shot.

At each rate, the original paired sample and its [representative continuation](BB72-TEN-ERRORS-PROTOCOL.md) supply the initial counts. Independent draws from the [sampling driver](width50.py) extend that sample to the first shot on which K=256 reaches 50 block failures. The counts and sample sizes refer to the draws with at least two physical faults. The rate estimates and mean sweeps include the exact zero- and one-fault contributions. Error bars are pointwise 95% confidence sequences.

The audit independently regenerates each new sampled shot, verifies the selected terminal candidates against the original detectors and logical observables, and checks the exact stopping shot. The [audit receipt](bb72-block50.json) binds the four prefixes and the table. `bb72_block50.py RUN PYTHON` derives these prefixes from the sealed width-campaign run and dispatches the matching independent audits.
