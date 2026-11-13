# Maximum-ratio benchmark track

This is a separate research track for compressors that optimize archive size at
extreme CPU and memory cost. It must not be merged with the practical BLC1 versus
7-Zip table.

## Pinned competitors

- PAQ8PX v217, source tag `c84f576fc2c522194cd320743708652a154daf6b`.
- cmix v21, source tag `c443679c0773b8ae5b05423827804063d82ae7a8`.

PAQ8PX maximum mode is `-12L -lstmlayers=5`. cmix uses `-c` without an
external dictionary. PAQ8PX `-E`, `-T`, and repository-backed LSTM options are
excluded because decoding would depend on external data that is not charged to
the archive.

Every row includes the input SHA-256, exact executable SHA-256, upstream source
revision, full commands, archive size, encode/decode wall time, sampled
process-tree peak RSS, and a verified decode SHA-256.

## Run

Place the ignored official PAQ8PX executable at
`tools/paq8px-v217/paq8px.exe`, then run a single calibration row:

```powershell
.\.venv\Scripts\python.exe -m corpus.maxratio `
  --tool paq8px --mode calibration --only 7zip-x64
```

Run the maximum self-contained configuration only after checking that the host
has at least 32 GiB of RAM and enough uninterrupted runtime:

```powershell
.\.venv\Scripts\python.exe -m corpus.maxratio `
  --tool paq8px --mode maximum --only 7zip-x64
```

The pinned cmix v21 executable is built with portable LLVM-MinGW 20261104
(LLVM 23.1.5, UCRT x86_64), archive SHA-256
`552191b5754c49a5a20723276a6fc56541ea1922c4c50b7b669022333fc1b40f`.
Compile every cmix source listed by its makefile with
`-std=c++14 -O3 -Wall -static`. The resulting executable SHA-256 must be
`6f839d5e89f1bff0d43700f089439cabca3a93797feaaf397e7a5fc220fa660c`.
Do not use upstream's faster `-Ofast -march=native`: upstream warns that those
flags can produce cross-machine floating-point incompatibilities.

```powershell
.\.venv\Scripts\python.exe -m corpus.maxratio `
  --tool cmix --mode maximum --executable C:\path\to\cmix.exe `
  --only 7zip-x64
```

Generated evidence is stored separately under `corpus/results/maxratio-*.json`.

## Initial calibration

The first diagnostic uses the 574,464-byte pinned 7-Zip 26.06 PE. These numbers
were measured before the runner was committed, so they establish the expected
range but are not yet the committed publication artifact.

| Codec and setting | Archive | Encode | Decode | Encode peak RSS | Decode peak RSS |
|---|---:|---:|---:|---:|---:|
| BLC1 current | 163,728 B | — | — | — | — |
| PAQ8PX v217 `-8` | 115,864 B | 104.14 s | 101.68 s | 2,372.0 MiB | 2,370.3 MiB |
| PAQ8PX v217 `-12L -lstmlayers=5` | 114,315 B | 322.87 s | 314.25 s | 18,559.4 MiB | 18,558.9 MiB |

Both PAQ8PX rows decoded to the exact input SHA-256. The maximum PAQ8PX archive
is 30.180% smaller than BLC1; equivalently, BLC1 is 43.225% larger than PAQ8PX.
The maximum setting saves only another 1,549 bytes (1.337%) over PAQ8PX `-8`
while using about 3.1 times the wall time and 7.8 times the peak memory.

The immediate conclusion is narrow but decisive: BLC1 currently leads the
practical PE-aware comparison against 7-Zip, not the ratio-at-any-cost class.
