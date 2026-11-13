# Public PE benchmark corpus

The corpus is **code, not data**. Nothing here is redistributed: `manifest.json`
pins an upstream URL, version, license, and SHA-256 for every sample, and
`fetch.py` rebuilds the byte-identical file set from upstream on any machine.

## Usage

```console
python corpus/fetch.py                 # lite profile (~10 files, default)
python corpus/fetch.py --profile full  # all entries, incl. ARM64 and XL tiers
python corpus/fetch.py --check         # verify local files, no network
python corpus/fetch.py --only rg,fd    # subset by id prefix
python corpus/inspect_toolchain.py     # dump machine type, Rich header, markers
python corpus/benchmark.py             # verified BLC1 vs pinned 7-Zip baseline
python corpus/report.py --write        # refresh BENCHMARK.md from valid results
```

The ratio-at-any-cost comparison against PAQ8PX and cmix is intentionally a
separate track. See [`docs/MAXIMUM_RATIO.md`](../docs/MAXIMUM_RATIO.md); its
results must not be merged into the practical BLC1 versus 7-Zip headline.

The benchmark records and explicitly invokes BLC1 with `--jobs 2`, preserving the
published speed-oriented protocol. Interactive CLI use defaults to `--jobs auto`, which
selects one worker for XL preset-9 inputs; explicit `--jobs 1/2` overrides remain
available. Archive bytes are identical across these worker policies.

Downloads land in `corpus/downloads/` (cache), extracted PE files in
`corpus/files/`. Both directories are gitignored. MSI entries (7-Zip) need a
`7z` binary: pass `--seven-zip <path>` or put `7z` on PATH.

## Integrity doctrine

- Every entry verifies twice: the downloaded archive against `source_sha256`,
  and the extracted member against `sha256` + `size`.
- If an upstream archive changes under a pinned URL, fetch **fails loudly**.
  Do not silently re-pin: investigate first, then update the manifest with a
  changelog note.
- New entries are added with exact versions and hashes, never with "latest"
  URLs.
- `fetch.py --check` is non-mutating and returns a non-zero status when any
  selected file is missing or mismatched.

## Benchmark evidence

- Every benchmark run re-verifies the extracted input before using either a
  cached or new measurement.
- Cache keys bind the input and manifest hashes, codec source fingerprint,
  Python and codec dependencies, exact settings, and the 7-Zip executable
  version and SHA-256.
- Both compressors are decoded and SHA-256 checked. Any failed command or
  round trip makes the benchmark and report exit non-zero.
- Encode and decode wall time plus aggregate process-tree peak RSS are sampled
  every 10 ms. Descendant memory includes BLC1's isolated PPMd workers.
- `report.py --write` accepts only a complete result set with current
  provenance. Held-out `eval` is the headline; `train` and combined metrics
  are explicitly diagnostic.

## Profiles and splits

- **lite**: ~10 files, one representative per compiler family, no XL tier.
  For iteration and CI.
- **full**: everything, including ARM64 track and XL stress files (rclone,
  hugo).
- **split**: `train` entries are the only legal input for tuning heuristics,
  transform orders, and PPMd parameters. `eval` entries are held out for
  published numbers. The split is by project *family*; both profiles use the
  same split.

## Tiers

S < 0.5 MB, M 0.5–5 MB, L 5–30 MB, XL > 30 MB. XL files would dominate any
byte-sum metric, so publish both the per-file mean and the aggregate, as
decided in the corpus design notes.

## Tracks

- `pe-x64` — main track.
- `pe-x86` — 32-bit coverage (Notepad++, PuTTY).
- `pe-arm64` — foreign-ISA control: shows how much of the win comes from PE
  structure vs. x86 semantics, and baselines a future ARM64 parser. Not part
  of the headline x86/x64 aggregate.

## Toolchain evidence

`compiler` claims are backed by `toolchain_evidence` per entry, produced by
`inspect_toolchain.py`: Rich header build ids for MSVC-family builds, string
markers for Rust/Go/FPC/Delphi. Notably, PuTTY carries no Rich header because
upstream cross-compiles official Windows builds with clang-cl/lld-link — a
useful non-MSVC control inside the "classic C" category.
