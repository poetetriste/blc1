# BLC1 0.1.0rc1

Released 2026-11-15.

This is the first public release candidate of BLC1, a research codec for byte-exact
compression of Windows PE binaries. It is intended for evaluation and reproducible
experiments, not production archival or untrusted-input processing.

## Highlights

- A structure-aware PE pipeline: instruction skeleton/value separation, typed stream
  transforms, PE table transforms, adaptive PPMd selection, and optional bit-exact
  embedded-DEFLATE recompression.
- A public, checksum-pinned benchmark workflow and a full explanation of measured
  results in [BENCHMARK.md](../BENCHMARK.md).
- Byte-exact round-trip validation with a SHA-256 integrity check on every archive.
- A memory-aware default encoder policy for preset-9 XL inputs. On the 85.6 MiB public
  rclone input, the policy's serial mode measured 872.7 MiB peak RSS after the current
  exact-output speed pass.
- Encoder work reuse that reduced the full XL control from 2,288.84 s to 2,046.11 s
  without changing the 17,735,730-byte archive or its SHA-256. Details and protocol:
  [XL memory profile](XL_MEMORY.md).

## Installation

Requires Windows x64 and Python 3.12:

```powershell
py -3.12 -m pip install .
bincompress --help
```

For development and verification, use `pip install -e ".[dev]"`, then run the commands
listed in [CONTRIBUTING.md](../CONTRIBUTING.md).

## Compatibility and limitations

- The archive format is experimental and may change before a stable release.
- The project has not received an independent security audit. Do not decode untrusted
  archives in a privileged environment; see [SECURITY.md](../SECURITY.md).
- Compression is deliberately compute-intensive: BLC1 evaluates competing reversible
  representations to optimize archive size.
- The published comparison is a bounded PE corpus, not a universal or world-record
  claim. It must be read with the limitations recorded in [BENCHMARK.md](../BENCHMARK.md).

## Verification performed for this release candidate

- Full automated suite: 112 passing tests.
- Formatting and lint checks: clean.
- Package dependency check: clean.
- XL encode/decode round trip on checksum-pinned rclone input: restored output SHA-256
  matched the original exactly.
