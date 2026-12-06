# Archived instrument fixtures

These are physical plate layouts from three project-local `fixture.config` files on the Samsung Scan-o-Matic archive. Dates below are source-file modification dates. SHA-256 values identify the original files before selection or conversion.

| Sample | Source date | What was retained | Original SHA-256 |
| --- | --- | --- | --- |
| `v0.998-plate-areas.tsv` | 2013-10-04 | The version row and all four tab-separated `plate_N_area` rows, with original precision and LF line endings in the excerpt. The original used CRLF. | `fcbcae8131d8430ea49520387a1f3ef2ca97413f0d803e737a6e5c39ba5b0bef` |
| `four-plate-sections.ini` | 2017-09-22 | All four original INI plate sections from a zipped project's fixture. The section names, field order, one-based indices and coordinates are preserved. | `52eeba9e44d54b46f3e77efeb2bbaa94df151fa0df7518bbdedc135e3ae38357` |
| `two-plate-kodak.config` | 2016-10-14 | A two-plate INI fixture transcribed into the tagged JSON format used by the current loader. It retains the scan shape, scales, three orientation markers, plate bounds, Kodak strip bounds and all 23 measured strip values. | `dbb5f15746683f9dc6d48c90bd8327a16fec6bb4ea31719dc591aad108eea982` |

The TSV and INI tests read the selected text fields, then pass the archive's keys and values to `FixtureFactory.create`. This exercises conversion of fractional legacy plate bounds and numeric INI fields. Direct file loading through `FixtureSettings` is covered by the tagged JSON example. The Kodak transcription replaces the fixture name with a descriptive alias and omits the original path and serialized object links. Numeric sequences were transcribed from their literal text.
