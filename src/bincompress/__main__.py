"""Command-line interface for the BLC research codec."""

from __future__ import annotations

import argparse
import hashlib
import logging
import lzma
import sys
import time
from pathlib import Path

from bincompress.codec import compress, decompress
from bincompress.exceptions import BinCompressError
from bincompress.profiler import profile_archive

_LOGGER = logging.getLogger(__name__)
_AUTO_SINGLE_WORKER_MIN_BYTES = 32 << 20


def _jobs_argument(value: str) -> str:
    """Validate a CLI worker policy while preserving the ``auto`` sentinel."""

    if value not in {"auto", "1", "2"}:
        raise argparse.ArgumentTypeError("jobs must be auto, 1, or 2")
    return value


def _resolve_jobs(policy: str, input_size: int, preset: int) -> int:
    """Resolve memory-aware LZMA concurrency for one input.

    Preset 9 can require roughly 800 MiB per active LZMA encoder. Inputs large
    enough to benefit from its 64 MiB dictionary therefore use one candidate
    encoder at a time by default. Explicit worker counts remain exact overrides.
    """

    if policy != "auto":
        return int(policy)
    return 1 if preset == 9 and input_size >= _AUTO_SINGLE_WORKER_MIN_BYTES else 2


def _parser() -> argparse.ArgumentParser:
    """Build the command-line parser.

    Returns:
        Configured argument parser.
    """

    parser = argparse.ArgumentParser(prog="bincompress")
    subparsers = parser.add_subparsers(dest="command", required=True)

    encode = subparsers.add_parser("encode", help="compress a file")
    encode.add_argument("input", type=Path)
    encode.add_argument("output", type=Path)
    encode.add_argument("--preset", type=int, default=9)
    encode.add_argument(
        "--jobs",
        type=_jobs_argument,
        default="auto",
        metavar="{auto,1,2}",
        help="LZMA candidate workers (default: auto; XL preset-9 inputs use 1)",
    )

    decode = subparsers.add_parser("decode", help="decompress a BLC1 file")
    decode.add_argument("input", type=Path)
    decode.add_argument("output", type=Path)

    bench = subparsers.add_parser("bench", help="compare BLC1 with whole-file XZ")
    bench.add_argument("inputs", type=Path, nargs="+")
    bench.add_argument("--preset", type=int, default=9)
    bench.add_argument(
        "--jobs", type=_jobs_argument, default="auto", metavar="{auto,1,2}"
    )

    profile = subparsers.add_parser("profile", help="report exact archive composition")
    profile.add_argument("inputs", type=Path, nargs="+")
    profile.add_argument("--preset", type=int, default=9)
    profile.add_argument(
        "--jobs", type=_jobs_argument, default="auto", metavar="{auto,1,2}"
    )
    return parser


def _read(path: Path) -> bytes:
    """Read a regular file.

    Args:
        path: Input path.

    Raises:
        ValueError: If the path is not a regular file.

    Returns:
        File bytes.
    """

    if not path.is_file():
        raise ValueError(f"not a regular file: {path.name}")
    return path.read_bytes()


def _write(path: Path, data: bytes) -> None:
    """Write bytes without overwriting an existing file.

    Args:
        path: Output path.
        data: Bytes to write.

    Raises:
        ValueError: If the output already exists.
    """

    if path.exists():
        raise ValueError(f"output already exists: {path.name}")
    path.write_bytes(data)


def _bench(paths: list[Path], preset: int, jobs: str) -> None:
    """Benchmark full archive size and round-trip correctness.

    Args:
        paths: Input files.
        preset: Shared LZMA preset.
        jobs: Automatic or explicit LZMA candidate-worker policy.
    """

    for path in paths:
        source = _read(path)
        resolved_jobs = _resolve_jobs(jobs, len(source), preset)
        started = time.perf_counter()
        archive = compress(source, preset=preset, jobs=resolved_jobs)
        elapsed = time.perf_counter() - started
        restored = decompress(archive)
        baseline = lzma.compress(source, format=lzma.FORMAT_XZ, preset=preset)
        ratio = len(source) / len(archive) if archive else 1.0
        delta = 100 * (len(archive) / len(baseline) - 1) if baseline else 0.0
        _LOGGER.info(
            "%s input=%d blc1=%d xz=%d ratio=%.3fx vs_xz=%+.2f%% seconds=%.3f sha256=%s",
            path.name,
            len(source),
            len(archive),
            len(baseline),
            ratio,
            delta,
            elapsed,
            hashlib.sha256(restored).hexdigest(),
        )


def _profile(paths: list[Path], preset: int, jobs: str) -> None:
    """Report archive, segment, and independently coded stream sizes.

    Args:
        paths: Input files.
        preset: Shared LZMA preset.
        jobs: Automatic or explicit LZMA candidate-worker policy.
    """

    for path in paths:
        source = _read(path)
        resolved_jobs = _resolve_jobs(jobs, len(source), preset)
        profile = profile_archive(source, preset=preset, jobs=resolved_jobs)
        _LOGGER.info(
            "PROFILE file=%s input=%d archive=%d global_header=%d segments=%d",
            path.name,
            profile.original_size,
            profile.archive_size,
            profile.global_header_size,
            len(profile.segments),
        )
        for segment in profile.segments:
            share = 100 * segment.stored_size / profile.archive_size
            _LOGGER.info(
                "SEGMENT name=%s method=%s raw=%d payload=%d framing=%d share=%.3f%%",
                segment.name,
                segment.method.name,
                segment.original_size,
                segment.payload_size,
                segment.framing_size,
                share,
            )
            for stream in segment.streams:
                _LOGGER.info(
                    "STREAM segment=%s name=%s raw=%d stored=%d",
                    segment.name,
                    stream.name,
                    stream.original_size,
                    stream.stored_size,
                )


def main(argv: list[str] | None = None) -> int:
    """Run the CLI.

    Args:
        argv: Optional arguments excluding the executable name.

    Returns:
        Process exit code.
    """

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = _parser().parse_args(argv)
    try:
        if args.command == "encode":
            source = _read(args.input)
            resolved_jobs = _resolve_jobs(args.jobs, len(source), args.preset)
            if args.jobs == "auto" and resolved_jobs == 1:
                _LOGGER.info(
                    "memory-aware XL policy selected one LZMA candidate worker"
                )
            _write(
                args.output,
                compress(
                    source,
                    preset=args.preset,
                    jobs=resolved_jobs,
                ),
            )
        elif args.command == "decode":
            _write(args.output, decompress(_read(args.input)))
        elif args.command == "bench":
            _bench(args.inputs, args.preset, args.jobs)
        else:
            _profile(args.inputs, args.preset, args.jobs)
    except (BinCompressError, OSError, ValueError) as error:
        _LOGGER.error("%s", error)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
