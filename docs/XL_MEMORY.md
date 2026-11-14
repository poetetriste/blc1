# XL memory profile

BLC1's archive search is deterministic: changing the number of concurrent LZMA
candidate encoders changes scheduling, not candidate settings or selection. This page
records the measured memory-first profile on the largest public lite-corpus input.

## Input and protocol

- Input: `rclone-1.76.0-x86_64.exe`, 85,647,872 bytes.
- Input SHA-256: `acd80683e23151e93bbe0d6ffa74d26e542ec510332f630beecb9944f8d1a623`.
- Codec preset: 9; complete BLC1 archive and all adaptive candidates included.
- Memory metric: maximum sum of resident memory for the encoder process and all of its
  descendants, sampled every 10 ms.
- Fast reference: a fresh `--jobs 2` control on clean commit `0dad88e`; the older
  provenance-bound row remains in `corpus/results/lite.json`.
- Memory-first run: `--jobs 1`, followed by a full decode and SHA-256 verification.

## Result

| Policy | Archive bytes | Encode time | Encode peak RSS |
|---|---:|---:|---:|
| `--jobs 2` | 17,735,730 | 1,257.22 s | 1,564.4 MiB |
| `--jobs 1` | 17,735,730 | 2,288.84 s | **885.9 MiB** |

Serial candidate evaluation reduced measured encode peak RSS by **43.370%** while
preserving the 17,735,730-byte result. Encode time increased by **82.056%**. Both
worker policies produced the identical complete archive SHA-256
`113f023df34fb5570995b19a59b5e647354bb9c58ef9e957e6bb5ecf71524218`.

The older published two-worker row measured 1,237.06 seconds and 1,563.5 MiB. Its
close agreement with the fresh control provides a historical cross-check without
rewriting the provenance-bound public result.

The restored file was 85,647,872 bytes and matched the pinned input SHA-256 exactly.
With the decoder buffer-retention fix, that verification took 19.36 seconds and peaked
at 358.8 MiB, 4.181% below the previously published 374.5 MiB decode peak.

## Exact-output speed pass

Commit `732e63a` removes repeated work from the encoder without changing its search
space: it reuses the already-produced default BCJ candidate, shares one parsed x86
instruction stream between eligible encoders, and skips byte-identical width-one
constant transforms. The full `--jobs 1` XL control was repeated using the protocol
above.

| Revision | Archive bytes | Archive SHA-256 | Encode time | Encode peak RSS |
|---|---:|---|---:|---:|
| `0dad88e` baseline | 17,735,730 | `113f023d…f71524218` | 2,288.84 s | 885.9 MiB |
| `732e63a` exact-output pass | 17,735,730 | `113f023d…f71524218` | **2,046.11 s** | **872.7 MiB** |

The resulting archive is byte-for-byte identical to the baseline (full SHA-256:
`113f023df34fb5570995b19a59b5e647354bb9c58ef9e957e6bb5ecf71524218`). The pass
reduced XL encode time by **10.605%** (242.73 seconds) and peak RSS by **1.496%**
(13.25 MiB), with no change to compression ratio or decoder compatibility.

The new archive decoded in 16.98 seconds, peaked at 366.4 MiB, and restored all
85,647,872 bytes with the pinned input SHA-256 exactly. Decode memory is
workload-sensitive; this is a separate fresh run, not a replacement for the earlier
decoder-retention control above.

## Product policy

The CLI now defaults to `--jobs auto`. Preset-9 inputs of at least 32 MiB use one
candidate worker; other inputs keep the faster two-worker path. Explicit `--jobs 1`
and `--jobs 2` overrides remain available, and the public speed benchmark stays pinned
to two workers for historical comparability.

This is a measured policy, not a hard operating-system memory limit. Python's
[`lzma` documentation](https://docs.python.org/3/library/lzma.html) notes that a single
preset-9 `LZMACompressor` can itself require up to roughly 800 MiB, while input, output,
transform, and PPMd buffers add workload-dependent overhead. A hard cap would require a
different block format or process-level admission control and would need its own
compression-ratio evaluation.
