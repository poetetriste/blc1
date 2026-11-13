"""Run the reproducible BLC1 versus 7-Zip public-corpus benchmark.

Every input is verified against ``manifest.json`` before a cached or new
measurement can be used. Cached results are bound to the input, codec source,
manifest, Python/dependency versions, baseline executable, and exact settings.
Any codec or baseline round-trip failure makes the command fail closed.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib.metadata
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import psutil

REPO_ROOT = Path(__file__).resolve().parent.parent
CORPUS_DIR = Path(__file__).resolve().parent
RESULTS_DIR = CORPUS_DIR / "results"
FILES_PATH = CORPUS_DIR / "files"
MANIFEST_PATH = CORPUS_DIR / "manifest.json"

RESULT_SCHEMA = "blc1-benchmark-result/3"
EXPECTED_SEVEN_ZIP_VERSION = "26.06"
SEVEN_ZIP_ARGS = ("a", "-t7z", "-mx=9", "-m0=BCJ", "-m1=LZMA2")
MEMORY_SAMPLE_INTERVAL_SECONDS = 0.01
BENCHMARK_DEPENDENCIES = ("iced-x86", "psutil", "pyppmd")


class BenchmarkError(RuntimeError):
    """Raised when benchmark evidence is missing, invalid, or non-reproducible."""


@dataclass(frozen=True, slots=True)
class CommandMeasurement:
    """Captured output and resource measurements for one subprocess tree."""

    stdout: bytes
    elapsed_seconds: float
    peak_rss_bytes: int


def _process_tree_rss(root: psutil.Process) -> int:
    """Return current resident bytes for a process and all descendants."""

    processes = [root]
    with contextlib.suppress(psutil.Error):
        processes.extend(root.children(recursive=True))
    total = 0
    for process in processes:
        try:
            total += process.memory_info().rss
        except psutil.Error:
            continue
    return total


def _monitor_peak_rss(
    root: psutil.Process, stop: threading.Event, peak: list[int]
) -> None:
    """Sample aggregate process-tree RSS until the command completes."""

    while not stop.is_set():
        peak[0] = max(peak[0], _process_tree_rss(root))
        stop.wait(MEMORY_SAMPLE_INTERVAL_SECONDS)
    peak[0] = max(peak[0], _process_tree_rss(root))


def run_measured(command: list[str]) -> CommandMeasurement:
    """Run a command and measure elapsed time plus sampled process-tree peak RSS.

    Args:
        command: Executable and arguments without shell interpolation.

    Raises:
        subprocess.CalledProcessError: If the command exits unsuccessfully.

    Returns:
        Captured stdout, wall time, and peak aggregate resident bytes.
    """

    started = time.perf_counter()
    process = subprocess.Popen(  # noqa: S603 - caller provides validated command
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    root = psutil.Process(process.pid)
    stop = threading.Event()
    peak = [_process_tree_rss(root)]
    monitor = threading.Thread(
        target=_monitor_peak_rss,
        args=(root, stop, peak),
        name="blc1-memory-monitor",
        daemon=True,
    )
    monitor.start()
    try:
        stdout, stderr = process.communicate()
    finally:
        stop.set()
        monitor.join()
    elapsed = time.perf_counter() - started
    if process.returncode:
        raise subprocess.CalledProcessError(
            process.returncode,
            command,
            output=stdout,
            stderr=stderr,
        )
    return CommandMeasurement(stdout, elapsed, peak[0])


def sha256_file(path: Path) -> str:
    """Return the lowercase SHA-256 digest of a file."""

    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def benchmark_settings() -> dict:
    """Return the exact codec, baseline, and sampler settings for provenance."""

    return {
        "blc1": ["python", "-m", "bincompress", "encode", "--jobs", "2"],
        "seven_zip": list(SEVEN_ZIP_ARGS),
        "memory_sampling": {
            "metric": "rss_sum_process_tree",
            "interval_ms": int(MEMORY_SAMPLE_INTERVAL_SECONDS * 1000),
        },
    }


def codec_source_fingerprint() -> str:
    """Hash every first-party input capable of changing benchmark output."""

    paths = [REPO_ROOT / "pyproject.toml", Path(__file__).resolve()]
    paths.extend(sorted((REPO_ROOT / "src" / "bincompress").rglob("*.py")))
    digest = hashlib.sha256()
    for path in paths:
        relative = path.relative_to(REPO_ROOT).as_posix().encode()
        digest.update(len(relative).to_bytes(4, "big"))
        digest.update(relative)
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _git_output(*args: str) -> str | None:
    """Return one Git command's stripped stdout, or None when unavailable."""

    git = shutil.which("git")
    if git is None:
        return None
    try:
        completed = subprocess.run(  # noqa: S603 - fixed Git command
            [git, "-C", str(REPO_ROOT), *args],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return completed.stdout.strip()


def seven_zip_identity(executable: Path) -> dict:
    """Verify and describe the exact 7-Zip baseline executable."""

    resolved = executable.resolve()
    if not resolved.is_file():
        raise BenchmarkError(f"7-Zip binary not found: {resolved}")
    try:
        completed = subprocess.run(  # noqa: S603 - explicit user-selected tool
            [str(resolved), "i"],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError) as error:
        raise BenchmarkError(f"cannot inspect 7-Zip binary: {error}") from error
    output = completed.stdout + "\n" + completed.stderr
    match = re.search(r"7-Zip\s+([0-9]+(?:\.[0-9]+)?)", output)
    if match is None:
        raise BenchmarkError("cannot determine 7-Zip version")
    version = match.group(1)
    if version != EXPECTED_SEVEN_ZIP_VERSION:
        raise BenchmarkError(
            f"7-Zip {EXPECTED_SEVEN_ZIP_VERSION} required, found {version}"
        )
    return {
        "version": version,
        "sha256": sha256_file(resolved),
        "name": resolved.name,
    }


def build_provenance(seven_zip: dict) -> dict:
    """Build environment and implementation provenance for one benchmark run."""

    status = _git_output("status", "--porcelain")
    return {
        "schema": RESULT_SCHEMA,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "codec_revision": _git_output("rev-parse", "HEAD"),
        "working_tree_dirty": bool(status) if status is not None else None,
        "codec_source_sha256": codec_source_fingerprint(),
        "manifest_sha256": sha256_file(MANIFEST_PATH),
        "python": platform.python_version(),
        "dependencies": {
            name: importlib.metadata.version(name) for name in BENCHMARK_DEPENDENCIES
        },
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "logical_cpu_count": os.cpu_count(),
        "seven_zip": seven_zip,
        "settings": benchmark_settings(),
    }


def cache_key(entry: dict, provenance: dict) -> str:
    """Return the stable cache key for one entry and benchmark environment."""

    material = {
        "schema": RESULT_SCHEMA,
        "entry": {
            "id": entry["id"],
            "size": entry["size"],
            "sha256": entry["sha256"],
        },
        "codec_source_sha256": provenance["codec_source_sha256"],
        "manifest_sha256": provenance["manifest_sha256"],
        "python": provenance["python"],
        "dependencies": provenance["dependencies"],
        "seven_zip": provenance["seven_zip"],
        "settings": provenance["settings"],
    }
    encoded = json.dumps(material, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def validate_source(entry: dict) -> Path:
    """Verify one local corpus file against its pinned manifest identity."""

    source = FILES_PATH / entry["file"]
    if not source.is_file():
        raise BenchmarkError(f"corpus file missing: {source.name}; run corpus/fetch.py")
    actual_size = source.stat().st_size
    if actual_size != entry["size"]:
        raise BenchmarkError(
            f"input size mismatch for {entry['id']}: expected {entry['size']}, "
            f"found {actual_size}"
        )
    actual_sha = sha256_file(source)
    if actual_sha != entry["sha256"]:
        raise BenchmarkError(
            f"input SHA-256 mismatch for {entry['id']}: expected "
            f"{entry['sha256']}, found {actual_sha}"
        )
    return source


def run_blc1(source: Path, workdir: Path) -> dict:
    """Encode, decode, and verify one source with BLC1."""

    source = source.resolve()
    archive = workdir / "blc1.blc1"
    restored = workdir / "restored.bin"
    source_sha = sha256_file(source)
    encoded = run_measured(
        [
            sys.executable,
            "-m",
            "bincompress",
            "encode",
            str(source),
            str(archive),
            "--jobs",
            "2",
        ],
    )
    decoded = run_measured(
        [sys.executable, "-m", "bincompress", "decode", str(archive), str(restored)],
    )
    if sha256_file(restored) != source_sha:
        raise BenchmarkError("BLC1 round trip SHA-256 mismatch")
    return {
        "size": archive.stat().st_size,
        "encode_seconds": round(encoded.elapsed_seconds, 2),
        "decode_seconds": round(decoded.elapsed_seconds, 2),
        "encode_peak_rss_bytes": encoded.peak_rss_bytes,
        "decode_peak_rss_bytes": decoded.peak_rss_bytes,
        "roundtrip_ok": True,
    }


def run_7zip(seven_zip: str, source: Path, workdir: Path) -> dict:
    """Encode and independently verify one source with the 7-Zip baseline."""

    source = source.resolve()
    archive = workdir / "baseline.7z"
    encoded = run_measured(
        [seven_zip, *SEVEN_ZIP_ARGS, str(archive), str(source)],
    )
    decoded = run_measured([seven_zip, "e", "-so", str(archive)])
    if hashlib.sha256(decoded.stdout).hexdigest() != sha256_file(source):
        raise BenchmarkError("7-Zip round trip SHA-256 mismatch")
    return {
        "size": archive.stat().st_size,
        "encode_seconds": round(encoded.elapsed_seconds, 2),
        "decode_seconds": round(decoded.elapsed_seconds, 2),
        "encode_peak_rss_bytes": encoded.peak_rss_bytes,
        "decode_peak_rss_bytes": decoded.peak_rss_bytes,
        "roundtrip_ok": True,
    }


def benchmark_entry(
    entry: dict,
    seven_zip: str,
    source: Path,
    provenance: dict,
    entry_cache_key: str,
) -> dict:
    """Measure one already-verified corpus entry."""

    with tempfile.TemporaryDirectory(prefix="blc1-bench-") as tmp:
        workdir = Path(tmp)
        blc1 = run_blc1(source, workdir)
        seven = run_7zip(seven_zip, source, workdir)
    delta_pct = (blc1["size"] - seven["size"]) / seven["size"] * 100
    return {
        "id": entry["id"],
        "track": entry["track"],
        "tier": entry["tier"],
        "split": entry["split"],
        "input_size": source.stat().st_size,
        "input_sha256": entry["sha256"],
        "cache_key": entry_cache_key,
        "provenance": provenance,
        "blc1": blc1,
        "seven_zip": seven,
        "delta_pct": round(delta_pct, 3),
    }


def result_is_success(result: dict) -> bool:
    """Return whether a result contains two verified lossless measurements."""

    return (
        "error" not in result
        and result.get("blc1", {}).get("roundtrip_ok") is True
        and result.get("seven_zip", {}).get("roundtrip_ok") is True
    )


def cache_is_valid(result: dict, expected_key: str) -> bool:
    """Return whether a cached result is complete and matches this run."""

    return result_is_success(result) and result.get("cache_key") == expected_key


def _summarize_group(label: str, results: list[dict]) -> None:
    """Print deterministic size metrics for one result group."""

    if not results:
        return
    deltas = [result["delta_pct"] for result in results]
    total_in = sum(result["input_size"] for result in results)
    total_blc1 = sum(result["blc1"]["size"] for result in results)
    total_7z = sum(result["seven_zip"]["size"] for result in results)
    aggregate = (total_blc1 - total_7z) / total_7z * 100
    worst = max(results, key=lambda result: result["delta_pct"])
    wins = sum(result["delta_pct"] < 0 for result in results)
    print(f"\n{label}: {len(results)} files, {wins}/{len(results)} BLC1 wins")
    print(f"input: {total_in:,} bytes")
    print(f"aggregate: BLC1 {total_blc1:,} vs 7-Zip {total_7z:,} -> {aggregate:+.3f}%")
    print(f"mean per-file delta: {sum(deltas) / len(deltas):+.3f}%")
    print(f"worst case: {worst['id']} at {worst['delta_pct']:+.3f}%")


def summarize(results: list[dict]) -> None:
    """Print held-out, training, and combined summaries without mixing claims."""

    usable = [result for result in results if result_is_success(result)]
    if not usable:
        print("no successful results")
        return
    _summarize_group(
        "held-out eval (headline)",
        [result for result in usable if result["split"] == "eval"],
    )
    _summarize_group(
        "train (diagnostic)",
        [result for result in usable if result["split"] == "train"],
    )
    _summarize_group("combined (coverage only)", usable)


def _load_results(path: Path) -> dict[str, dict]:
    """Load a result list indexed by entry id with basic schema validation."""

    if not path.exists():
        return {}
    loaded = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, list) or not all(
        isinstance(item, dict) for item in loaded
    ):
        raise BenchmarkError(f"invalid results file: {path}")
    if not all(isinstance(item.get("id"), str) for item in loaded):
        raise BenchmarkError(f"result without a valid id: {path}")
    return {item["id"]: item for item in loaded}


def _write_results(path: Path, results: list[dict]) -> None:
    """Atomically write benchmark results."""

    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def _ordered_results(results: dict[str, dict], entries: list[dict]) -> list[dict]:
    """Return available results in manifest order without dropping unselected rows."""

    return [results[entry["id"]] for entry in entries if entry["id"] in results]


def _error_message(error: Exception) -> str:
    """Return a concise subprocess or benchmark failure message."""

    if isinstance(error, subprocess.CalledProcessError):
        stderr = error.stderr or b""
        if isinstance(stderr, bytes):
            stderr = stderr.decode(errors="replace")
        if stderr.strip():
            return stderr.strip().splitlines()[-1]
    return str(error)


def _error_result(
    entry: dict, message: str, provenance: dict, entry_cache_key: str
) -> dict:
    """Build one persistable failed benchmark result."""

    return {
        "id": entry["id"],
        "track": entry["track"],
        "tier": entry["tier"],
        "split": entry["split"],
        "input_size": entry["size"],
        "input_sha256": entry["sha256"],
        "cache_key": entry_cache_key,
        "provenance": provenance,
        "error": message,
    }


def main() -> int:
    """Run selected benchmarks and fail unless every selected entry passes."""

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--profile", default="lite", choices=["lite", "full"])
    parser.add_argument("--only", default=None, help="comma-separated id prefixes")
    parser.add_argument("--force", action="store_true", help="re-run valid results")
    parser.add_argument("--seven-zip", default=str(CORPUS_DIR / "tools" / "7z.exe"))
    args = parser.parse_args()

    try:
        identity = seven_zip_identity(Path(args.seven_zip))
        provenance = build_provenance(identity)
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except (BenchmarkError, OSError, json.JSONDecodeError) as error:
        print(str(error), file=sys.stderr)
        return 1
    profile_entries = [
        entry
        for entry in manifest["entries"]
        if args.profile in entry["profiles"] or args.profile == "full"
    ]
    entries = profile_entries
    if args.only:
        wanted = {part.strip() for part in args.only.split(",")}
        entries = [
            entry
            for entry in entries
            if any(entry["id"].startswith(prefix) for prefix in wanted)
        ]
    if not entries:
        print("no manifest entries selected", file=sys.stderr)
        return 1

    RESULTS_DIR.mkdir(exist_ok=True)
    results_path = RESULTS_DIR / f"{args.profile}.json"
    try:
        results = _load_results(results_path)
    except (BenchmarkError, OSError, json.JSONDecodeError) as error:
        print(str(error), file=sys.stderr)
        return 1

    for entry in entries:
        entry_key = cache_key(entry, provenance)
        try:
            source = validate_source(entry)
        except BenchmarkError as error:
            result = _error_result(entry, str(error), provenance, entry_key)
            results[entry["id"]] = result
            print(f"{entry['id']:>16}: FAILED: {error}", flush=True)
            continue
        cached = results.get(entry["id"])
        if cached is not None and not args.force and cache_is_valid(cached, entry_key):
            print(f"{entry['id']:>16}: cached (provenance verified)")
            continue
        cache_status = "stale cache; " if cached is not None and not args.force else ""
        print(f"{entry['id']:>16}: {cache_status}encoding…", flush=True)
        try:
            result = benchmark_entry(
                entry, args.seven_zip, source, provenance, entry_key
            )
        except (BenchmarkError, OSError, subprocess.CalledProcessError) as error:
            result = _error_result(entry, _error_message(error), provenance, entry_key)
            results[entry["id"]] = result
            _write_results(results_path, _ordered_results(results, profile_entries))
            print(f"{entry['id']:>16}: FAILED: {result['error']}", flush=True)
            continue
        results[entry["id"]] = result
        _write_results(results_path, _ordered_results(results, profile_entries))
        print(
            f"{entry['id']:>16}: BLC1 {result['blc1']['size']:,} "
            f"({result['blc1']['encode_seconds']}s)  "
            f"7z {result['seven_zip']['size']:,} "
            f"({result['seven_zip']['encode_seconds']}s)  "
            f"delta {result['delta_pct']:+.3f}%  roundtrip verified",
            f"  peak RSS BLC1 {result['blc1']['encode_peak_rss_bytes'] / 2**20:.1f} MiB"
            f" / 7z {result['seven_zip']['encode_peak_rss_bytes'] / 2**20:.1f} MiB",
            flush=True,
        )

    ordered = _ordered_results(results, entries)
    _write_results(results_path, _ordered_results(results, profile_entries))
    summarize(ordered)
    return (
        0
        if len(ordered) == len(entries) and all(map(result_is_success, ordered))
        else 1
    )


if __name__ == "__main__":
    sys.exit(main())
