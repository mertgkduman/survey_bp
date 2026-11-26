# All-zero aSCED at the paper's ensemble path counts

- Decode the 28 code/rate points from Figures 2–5 using the qualified overcomplete Δ=2 banks. Use 64 distinct all-zero graphs for GB46 and 256 for Toric128 and GB126, matching the strongest paper setting's number of BP trajectories.
- Run fresh depolarizing shots to the tenth logical failure per point. Count Type I and Type II as in the paper and retain both categories.
- Qualify cached syndrome decoding and exact weight-bound early stopping against full graph scans. Use CUDA workers and independently audit every retained correction and stopping denominator. Compare with the paper's strongest LER series and flag the two extra GB46 rates where that series has no ordinate.
