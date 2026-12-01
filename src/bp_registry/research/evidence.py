"""Shared evidence boundaries for portable result producers and importers."""

def timing_boundaries(kind: str, family: str | None = None) -> dict:
    if family == "circuit_mixed_dem_bp":
        return {"decode_seconds": "per retained shot: mixed BP decode and original detector/observable projection; excludes sampling, graph setup, and file I/O", "end_to_end_seconds": "per retained shot: mixed BP decode, projection and outcome classification; excludes sampling, graph setup, and file I/O", "audit_second_decode": False}
    return {"decode_seconds": "per retained shot: Sinter prediction call only; excludes detector-prefix sampling, detailed audit decode, observable comparison, and file I/O" if kind == "circuit" else "one decoder call (both X/Z component calls for binary), excluding graph construction and sampling",
                "end_to_end_seconds": "per retained shot: Sinter prediction + detailed canonical audit decode + observable comparison and event construction; excludes parse/DEM/setup, bounded-prefix sampling, and file I/O" if kind == "circuit" else "per shot: sampling + decoder + independent recovery evaluation; excludes graph/code setup, file I/O, and run provenance hashing",
                "audit_second_decode": kind == "circuit"}
