# Tune affine row weights on BB70 circuit noise

Use the released BB70 X/Z memory circuits at p=.002. Retain binary min-sum, 175 XOR detector checks, the original residual ranking, 16 groups with two fully enumerated affine rows, both unpinned retries, and the frozen recovery BP controls. Preserve singleton rows as exact coordinate pins. Add heavier affine rows as sparse check factors on disjoint supports that are independent modulo the original DEM detector rows.

Screen uniform weights 1, 2, 3, 4, 6, 8, 12, and 16 first. Construct mixed profiles after freezing the uniform ranking. Compare mixtures within and across groups at 50% heavier rows. Refine the two strongest heavier weights at 12.5%, 25%, 50%, and 75% of all rows, with a three-weight profile and the uniform control. Use 512 BP40 stalls per basis in each stage, with disjoint shots across the three stages.

Select by observable error count, detector mismatch count, and directed update count, in that order. Keep the highest-ranked genuine mixture for the paired comparison even when the uniform control leads. Confirm the original singleton, selected uniform, and selected mixture on 131,072 fresh shots per basis, with a shared fixed horizon. Use one arm for duplicate configurations. Report paired errors, convergence, and actual work.

Qualify exact singleton replay against original recovery and weighted CUDA against the canonical CPU min-sum segment with explicit sparse rows. Record immutable inputs, per-shot events, and independently checked detector and logical parities before drawing scientific conclusions.
