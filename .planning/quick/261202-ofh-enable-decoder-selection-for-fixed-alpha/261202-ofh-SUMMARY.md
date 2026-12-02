# Grouped detector model decoder selection

The workbench now offers mixed-alphabet belief propagation and the affine-subcode ensemble, with sum-product and normalized/offset min-sum check updates. Damping, scale, offset, affine rows, row weight and redundancy are explicit in exported experiment specifications. Each ensemble shares its iteration ceiling among its paths and records each path's work and convergence.

The runner retains the original grouped categorical priors and separately records detector fit, observable failure and the Tinelli composite block-failure criterion. Existing plain sum-product specifications remain valid. Both Python and browser contracts validate the new options.

Local verification covered 28 decoder, import, display and kernel tests, the existing request browser workflow, and a browser-exported four-path min-sum aSCED experiment executed on a surface-memory circuit.
