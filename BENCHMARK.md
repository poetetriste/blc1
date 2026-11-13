# BLC1 PE benchmark snapshot

Snapshot date: 2026-11-11.

This is an exploratory local-corpus result, not yet an independently reproduced
leaderboard. Every number is the complete archive size. Every BLC1 archive was
decoded and compared byte-for-byte with its input; the codec also verifies SHA-256.

## Baseline

- 7-Zip 26.06 x64 standalone console build, released 2026-11-06.
- Command: `7za a -t7z -mx=9 -m0=BCJ -m1=LZMA2 output.7z input`.
- Archive inspection reports `Method = BCJ LZMA2` and includes normal 7z headers.
- BLC1 uses preset 9 and includes its complete container, segment metadata, and digest.
  Its adaptive resource path uses Microsoft preflate-rs 0.7.6 with internal Zstandard
  level 14 only when the complete representation is smaller.
- Executable instruction skeletons additionally compete with PPMd Variant H using a
  256 MiB model and an adaptive order from 8, 16, 20, 24, or 32. Typed constants remain
  in independently coded LZMA streams.

## Results

| Input | Arch | Input bytes | BLC1 | 7-Zip | BLC1 delta |
|---|---|---:|---:|---:|---:|
| Windows `7z.exe` | x64 | 533,504 | 151,021 | 173,415 | -12.914% |
| Windows `notepad.exe` | x64 | 360,448 | 139,792 | 178,697 | -21.771% |
| Windows PowerShell | x64 | 495,616 | 131,588 | 136,626 | -3.687% |
| Windows `kernel32.dll` | x64 | 861,992 | 273,752 | 315,861 | -13.331% |
| Windows `notepad.exe` | x86 | 307,712 | 137,326 | 169,414 | -18.941% |
| Windows `kernel32.dll` | x86 | 707,744 | 238,209 | 266,885 | -10.745% |
| 7-Zip `7z.exe` | x64 | 564,736 | 160,715 | 184,299 | -12.797% |
| 7-Zip `7zFM.exe` | x64 | 990,720 | 256,777 | 299,151 | -14.165% |
| 7-Zip `7zG.exe` | x64 | 712,704 | 197,449 | 227,506 | -13.212% |
| OpenVPN | x64 | 902,144 | 272,785 | 329,795 | -17.286% |
| Cygwin `ssh-keygen.exe` | x64 | 479,251 | 134,250 | 156,720 | -14.338% |
| Android Studio launcher | x64 | 692,376 | 239,722 | 274,714 | -12.738% |
| Android Studio `fsnotifier.exe` | x64 | 138,392 | 59,651 | 64,693 | -7.794% |
| **Total** | mixed | **7,747,339** | **2,393,037** | **2,777,776** | **-13.851%** |

BLC1 is smaller on 13 of 13 samples and saves 384,739 bytes in aggregate. The
margin ranges from 3.687% to 21.771%. Adaptive PPMd order selection reduced the
preceding BLC1 total by another 9,050 bytes (0.377%) with no corpus regressions.

## Important limitations

- Eleven samples are x64 and only two are x86.
- Several files come from the local Windows installation and are not a redistributable corpus.
- Results have not yet been reproduced on a clean machine.
- Encode time is currently high because the research encoder exhaustively evaluates LZMA
  context settings and multiple reversible transforms. The Python prototype prioritizes size.
- The selected PPMd configuration allocates a 256 MiB model per active skeleton encoder or
  decoder. Peak memory, parallelism, and lower-memory Pareto points still require measurement.
- Archives that select the preflate method require the bundled versioned native decoder DLL;
  clean-machine packaging and non-Windows builds still need verification.
- No claim is made yet for ELF, WASM, arbitrary binaries, runnable packing, decode speed,
  peak memory, or maximum-ratio compressors such as PAQ8PX.

The next publication-quality milestone is a version-pinned public PE corpus, a scripted
benchmark harness, speed and memory measurements, and independent reproduction.

<!-- PUBLIC-CORPUS:BEGIN -->

## Public corpus (lite profile)

Every input is fetched from a pinned upstream release and verified against
`corpus/manifest.json`. Both BLC1 and the 7-Zip baseline are decoded and
SHA-256 checked. Cache reuse is bound to input hashes, codec sources,
dependencies, settings, and the exact 7-Zip executable.

### Held-out evaluation — headline

These project families are excluded from codec and parameter tuning.

- Samples: 5; BLC1 wins: 5/5.
- Input: 53,085,944 bytes.
- Aggregate: BLC1 15,989,928 vs 7-Zip 18,013,753: **-11.235%**.
- Mean per-file delta: -13.019%.
- Worst: heidisql-x64 at -4.298%; best: fd-x64 at -17.213%.

### Training split — diagnostic

These entries may guide implementation and tuning; they are not the headline.

- Samples: 5; BLC1 wins: 5/5.
- Input: 99,876,504 bytes.
- Aggregate: BLC1 21,084,692 vs 7-Zip 24,341,420: **-13.379%**.
- Mean per-file delta: -13.329%.
- Worst: putty-x64 at -6.271%; best: peazip-x64 at -20.444%.

### Combined profile — coverage only

The combined number describes corpus coverage and is not a held-out claim.

- Samples: 10; BLC1 wins: 10/10.
- Input: 152,962,448 bytes.
- Aggregate: BLC1 37,074,620 vs 7-Zip 42,355,173: **-12.467%**.
- Mean per-file delta: -13.174%.
- Worst: heidisql-x64 at -4.298%; best: peazip-x64 at -20.444%.

### Per-file results

| Entry | Split | Track | Compiler | Input bytes | BLC1 | 7-Zip | BLC1 delta |
|---|---|---|---|---:|---:|---:|---:|
| 7-Zip 26.06 | train | pe-x64 | MSVC | 574,464 | 163,728 | 187,864 | -12.848% |
| PuTTY 0.85 | train | pe-x64 | clang-cl (cross-build) | 1,706,136 | 790,791 | 843,695 | -6.271% |
| fd 10.5.2 | eval | pe-x64 | Rust (MSVC ABI) | 4,163,584 | 916,563 | 1,107,137 | -17.213% |
| ripgrep 15.2.0 | train | pe-x64 | Rust (MSVC ABI) | 4,218,880 | 1,083,271 | 1,259,805 | -14.013% |
| bat 0.26.1 | eval | pe-x64 | Rust (MSVC ABI) | 7,342,592 | 2,574,307 | 2,861,780 | -10.045% |
| PeaZip 11.4.0 | train | pe-x64 | FreePascal / Lazarus | 7,729,152 | 1,311,172 | 1,648,114 | -20.444% |
| Notepad++ 8.9.9.1 | eval | pe-x86 | MSVC | 7,794,672 | 3,061,537 | 3,665,128 | -16.468% |
| Notepad++ 8.9.9.1 | eval | pe-x64 | MSVC | 8,594,928 | 3,220,673 | 3,883,637 | -17.071% |
| HeidiSQL 12.22 | eval | pe-x64 | Delphi | 25,190,168 | 6,216,848 | 6,496,071 | -4.298% |
| rclone 1.76.0 | train | pe-x64 | Go (gc) | 85,647,872 | 17,735,730 | 20,401,942 | -13.068% |

Measured encoder wall time: BLC1 2177s total vs 7-Zip 22.1s. Timing is environment-specific and is reported, not used as a leadership claim.
Measured decoder wall time: BLC1 33.4s total vs 7-Zip 2.2s.
Peak sampled process-tree RSS across files: BLC1 encode 1563.5 MiB, decode 374.5 MiB; 7-Zip encode 878.1 MiB, decode 109.1 MiB.
RSS is the sum of the root process and descendants sampled every 10 ms.

### Resource measurements

| Entry | BLC1 enc s | BLC1 dec s | BLC1 enc MiB | BLC1 dec MiB | 7-Zip enc s | 7-Zip dec s | 7-Zip enc MiB | 7-Zip dec MiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 7-Zip 26.06 | 13.52 | 0.46 | 173.3 | 42.8 | 0.10 | 0.02 | 21.4 | 6.5 |
| PuTTY 0.85 | 25.49 | 0.73 | 197.3 | 56.5 | 0.36 | 0.04 | 33.7 | 6.5 |
| fd 10.5.2 | 59.44 | 1.55 | 244.6 | 102.2 | 3.32 | 0.34 | 58.7 | 12.9 |
| ripgrep 15.2.0 | 64.46 | 1.70 | 252.0 | 153.3 | 0.47 | 0.06 | 67.2 | 13.1 |
| bat 0.26.1 | 105.80 | 2.37 | 309.7 | 145.0 | 0.58 | 0.10 | 94.0 | 17.6 |
| PeaZip 11.4.0 | 101.19 | 2.51 | 310.1 | 160.6 | 0.80 | 0.09 | 97.3 | 16.8 |
| Notepad++ 8.9.9.1 | 102.00 | 2.91 | 324.8 | 177.6 | 0.89 | 0.37 | 97.8 | 18.8 |
| Notepad++ 8.9.9.1 | 112.61 | 2.81 | 339.7 | 207.3 | 0.69 | 0.13 | 120.8 | 19.8 |
| HeidiSQL 12.22 | 355.86 | 1.56 | 657.9 | 79.2 | 2.65 | 0.25 | 293.7 | 38.1 |
| rclone 1.76.0 | 1237.06 | 16.84 | 1563.5 | 374.5 | 12.19 | 0.78 | 878.1 | 109.1 |

Provenance: codec revision `6b826c04bd19`, source fingerprint `2614def98c97…`, Python 3.12.16, 7-Zip 26.06 (`dc0493429fe2…`).

The section is regenerated only from a complete, provenance-verified result set
by `python corpus/report.py --write`.

<!-- PUBLIC-CORPUS:END -->
