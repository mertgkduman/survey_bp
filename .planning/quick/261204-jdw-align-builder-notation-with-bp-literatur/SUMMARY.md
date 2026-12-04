---
status: complete
---

# BP notation in the experiment builder

The controls, algorithm preview, validation messages, and policy cards use BP
iterations for the decimation budget. The binary and joint Pauli previews
distinguish when they check syndrome consistency. Q-BPGD explains the raw
Pauli prior weights and their normalization.

The guide defines scalar edge LLRs and Pauli posterior LLRs separately. The
policy cards distinguish within-iteration posterior memory, V2C damping, and
MBP4 fixed inhibition. The workbench code family list also includes its two
previously uncategorized inputs, GB126 and toric128.

- [Yao et al., BPGD Algorithms 1 and 3](https://arxiv.org/abs/2312.10950v2)
- [Ye, beam search Algorithm 3](https://arxiv.org/html/2512.07057v2)
- [Ye and Delfosse, PriorTilt](https://arxiv.org/html/2611.13373v1)
- [Gökduman et al., BPGD with damping](https://arxiv.org/html/2411.08177v2#S4.SS2)
- [Müller et al., DMem-BP Eq. (4)](https://arxiv.org/html/2506.01779v2#S2)
- [Kuo and Lai, MBP4 Algorithm 1](https://arxiv.org/abs/2104.13659)

The catalog and mixed-DEM tests, policy-builder browser suite, and public
branch release checks passed. GitHub deployed commit 6fa935ee and Chromium
verified the live binary and quaternary decimation views and hover links.
