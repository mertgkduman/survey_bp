---
status: complete
---

# BB72 workbench curves and BB144 experiment launch

The Tinelli workbench now shows tuned BP and all seven audited BB72 aSCED widths, with their original counts, conditional shot denominators and pointwise confidence bounds. Chromium rendered eight curves and 32 rows and exported all 32 points. [HTML workbench](../../../web/research/index.html)

The BB144 comparison uses the five released rates of the 12-round Z-memory circuit. It compares default mixed-alphabet BP, independently tuned mixed-alphabet BP and the tuned kernel inside aSCED at 4, 8, 16, 32, 64, 128 and 256 paths. The path cap is 32 sweeps and each graph has two weight-four affine rows. [BB144 protocol](../../../data/reproductions/tinelli-2611-26395/standalone/BB144-MIXED.md)

All five rates passed physical, tuning and decoder qualification. The physical checks included the circuits' 1,872 noisy measurements, with 384 parity moments and 16 deterministic Stim replays per rate. All five independent 32-shot holdout pilots passed replay. Slurm array 63245742 continues each rate to the first paired prefix with at least ten logical errors in every arm. Its dependent supervisor is 63245851. [Live sampled counts](</work/mg551/bb144-mixed-261203/BB144-MIXED-PROGRESS.md>)
