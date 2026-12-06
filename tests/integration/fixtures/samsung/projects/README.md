# Archived project settings

These settings come from two Scan-o-Matic projects on the Samsung G3 archive. The version labels are the literal `version` values saved in each project's scan instructions. Each directory pairs three native INI excerpts with equivalent field selections in the tagged JSON format the application reads today.

| Version | Archived source | Distinguishing fields and values |
| --- | --- | --- |
| v1.4 | October 2016, scanner 3 project and its original analysis | Four numbered plate descriptions. The local fixture job requests compilation followed by analysis. The excerpt keeps the first two image indices and timestamps. |
| v1.5.7 | September 22, 2017 project ZIP and its analysis | Acquisition records the scanner program and backend version. The global fixture job requests compilation and lists one image. The compilation and analysis files contain the valueless fields `overwrite_pinning_matrices` and `plate_image_inclusion`. |

`native/` retains selected section names, field names, values and valueless options. Project section headers and TIFF paths have neutral names. The image-index and time components of the filenames are original. Identifiers, machine and directory names, emails, free text, and embedded Python pickle fields were omitted. The excerpts were written back as INI, so whitespace and section order may differ from the originals. The TIFF paths illustrate compilation records and are independent of the test image corpus.

`current/` contains sparse JSON projections of the same acquisition, analysis and compilation fields. Integers, booleans and floating-point values use JSON types. Enum names and nested records use Scan-o-Matic's model tags. The two valueless options map to JSON null. Plate descriptions retain their indices. The legacy XML output settings have no corresponding field in the current analysis model.

The integration tests read the plain INI fields as reference values and compare them with models loaded from `current/` by the production readers. Direct import of historical INI projects is outside this coverage.
