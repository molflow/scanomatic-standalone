# Archived scanner calibration strips

These TIFFs contain the SilverFast reference strip from the first frame of two Scan-o-Matic projects on the Samsung G3 archive. Both source scans were 4800 × 6000, 8-bit, single-channel TIFFs. The table uses project aliases and the original frame-number and timestamp suffixes.

| Project alias and frame | Crop file | Source rectangle (left, top, right, bottom) | Recorded result |
| --- | --- | --- | --- |
| October 2016, scanner 1, `0000_30.1319` | `silverfast-2016-no-signal.tiff` | (298, 2551, 418, 3311) | Empty grayscale values field |
| September 2017, `0000_238.6523` | `silverfast-2017.tiff` | (309, 2591, 419, 3281) | 23 measured values in `silverfast-2017-values.json` |

Each rectangle comes from the matching frame's `[Grayscale]` section in its historical `.project.compilation`. Coordinates start at the upper left and exclude the right and bottom edges. The crop copies source pixels at native resolution into a new TIFF with lossless Deflate compression. The TIFF writer generates fresh image headers. The 2017 JSON array contains the measurements transcribed from the same section. Its first two levels decrease from 44.55 to 41.26, a detail the regression should preserve. The integration test allows 0.02 intensity units of numerical variation on the 0–255 scale.

The SHA-256 values below identify the complete source TIFF and its compilation file. For the 2017 project these hashes are over the decompressed archive members. The tests also check the SHA-256 of each array of uncompressed crop pixels against the digest taken at extraction.

| Project | Source TIFF SHA-256 | Source compilation SHA-256 |
| --- | --- | --- |
| October 2016 | `fd26a0c3a7d253c5a3f684370a30646da2295dbcc02f7a86350c9e29dafa088b` | `ee239323686a2218fc8ee1e55deddda27dbf78d4449af9cd07a7068f0338dfb1` |
| September 2017 | `3830357f1b95abf742814815c9428b86ff257cf400fd7f1b59e5a714c4c85235` | `fad0a65da8886036e40f67c140c780e3fc59c6c0616c403f4a0dc379640053e0` |
