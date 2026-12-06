# Seven-frame growth series

These portrait TIFFs come from the October 2016 Scan-o-Matic v1.4 archive, scanner 3, physical plate 1. The source project used an EPSON V700 and four plates. The selection takes every third scan from frames 12 through 30. Elapsed seconds come from the original filenames. Uploads use the nearest whole second accepted by the HTTP API.

| File | Original elapsed seconds | Uploaded seconds | SHA-256 of original TIFF |
| --- | ---: | ---: | --- |
| `frame-0012.tiff` | 14445.5939 | 14446 | `0dc161917ebdfb0098a2cfa1712d8d492ecab10de0ce14a507703d4add284bfa` |
| `frame-0015.tiff` | 18047.8269 | 18048 | `6f99be1b4f27d65bcaaa50e7bafcf3a5597a83831dab857a9fbe6fd7b48dbc1b` |
| `frame-0018.tiff` | 21656.5785 | 21657 | `05aa0e5ed93a78bd7d700e43df294ac2fd20578a50a021745ecc26bcdb3aefd9` |
| `frame-0021.tiff` | 25264.8304 | 25265 | `115929ac7f1175fa5d9160b2131df68cc5679080cca9fe3b56af8f1673a844c5` |
| `frame-0024.tiff` | 28876.2026 | 28876 | `f49f84505b57f76b67f0747791cf7a142764887eba4a6a5251de55569e368e8c` |
| `frame-0027.tiff` | 32488.6414 | 32489 | `3226b0955f47589c23fee2779dad20b522ad6643263d71b14095747cd0b79f61` |
| `frame-0030.tiff` | 36097.3391 | 36097 | `0a00a3b772b701589b74dac6c6cb5cdcb5ab4872356ab0884ec5d4d1635c5c04` |

Each derived TIFF retains the original 4800 × 6000 8-bit canvas. The following rectangles preserve the native pixels for plate 1, the SilverFast strip and the registration markers. Coordinates are (left, top, right, bottom), with exclusive right and bottom edges. All other pixels are white (255). The files use lossless Deflate compression and fresh TIFF headers.

| Region | Rectangle |
| --- | --- |
| Plate 1 | (2784, 0, 4800, 2936) |
| SilverFast strip | (150, 2480, 430, 3410) |
| Marker 1 | (73, 50, 454, 431) |
| Marker 2 | (82, 5643, 463, 6000) |
| Marker 3 | (2516, 2792, 2897, 3173) |

The local tagged JSON fixture retains the original marker coordinates, scan dimensions, strip geometry and values, and the 32 × 48 plate’s bounds. It gives the fixture a neutral name and includes only the selected plate. The original fixture SHA-256 is `d3ab266110b934d427da2657851aa03afde2b9c88159879486076a548298f4dd`. The original compilation SHA-256 is `14cf062fe1525de046c9cfee8958e35c5ebe42100f7973493574a1e8327ac8b0`.

The independent comparison uses two archived output curves, at zero-based (row, column) positions (2, 40) and (10, 22) on the first plate. Both increase during this interval. Today’s pipeline gives higher absolute cell counts than the archived analysis. The cause of the difference is unknown. Expressing each curve as (value − first) / (last − first), the largest difference observed over the seven time points was below 0.035.

## Why seven scans

The selection spans hours 4 through 10 of the experiment. We tested successively longer prefixes of this same series with the default extraction settings.

| Frames | Observed result |
| ---: | --- |
| 3–4 | Running feature extraction on the archived measurements returned no named phenotypes. |
| 5 | Compose returned 15 named phenotypes and flagged both reference colonies as `NoGrowth`. Extraction on the archived measurements gave positive yields for both. With one fitted slope per colony, curvature was unavailable and their phases were undetermined. |
| 6 | The Compose workflow returned growth yields for both colonies. When extraction used the archived measurements, automatic QC flagged one of the two colonies. |
| 7 | The workflow returned growth yields for both colonies, and both passed automatic QC with either set of measurements. |

In [reference.json](reference.json), `archived_raw` comes from the original project's `curves_raw.npy`. Those values also agree with the archived per-frame analysis outputs. The `raw` and `growth_yield` values come from a fresh run of the seven TIFFs through Compose. The [system test](../../../../system/test_project_workflow.py) allows 1% relative error for the current numerical baseline and five percentage points for the normalized historical curves. It also recomputes growth yield from the returned smoothed curve.

The [five-scan regression test](../../../test_archived_analysis.py) runs the first five timestamps and archived measurements through the extractor. It checks the recovered yields and one phase assignment per scan for both colonies.

To run the seven-scan Compose test alone after developer setup on a Docker host, use `uv run --no-sync python -m pytest -q tests/system/test_project_workflow.py` from the repository root.
