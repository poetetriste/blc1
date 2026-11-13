"""Run a separate maximum-ratio benchmark against PAQ8PX or cmix.

This track is intentionally separate from the practical BLC1 versus 7-Zip
benchmark. Every row records exact identities and settings, measures both
directions, and requires a byte-exact SHA-256 round trip.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from corpus import benchmark

RESULT_SCHEMA = "blc1-maximum-ratio-result/1"
PAQ8PX_REVISION = "c84f576fc2c522194cd320743708652a154daf6b"
CMIX_REVISION = "c443679c0773b8ae5b05423827804063d82ae7a8"
PAQ8PX_RELEASE_SHA256 = (
    "f5be98bff57db88e0bf1dc4ab309a87ab7c48fa169cc21d2fb89dd8180162f1c"
)
PAQ8PX_EXECUTABLE_SHA256 = (
    "4e530a62a69f7f5928f494d85492898ad21b43e3a2e9c2953a3307d5c5bb5ed4"
)
CMIX_EXECUTABLE_SHA256 = (
    "6f839d5e89f1bff0d43700f089439cabca3a93797feaaf397e7a5fc220fa660c"
)
CMIX_TOOLCHAIN_SHA256 = (
    "552191b5754c49a5a20723276a6fc56541ea1922c4c50b7b669022333fc1b40f"
)


class MaximumRatioError(RuntimeError):
    """Raised when maximum-ratio evidence is invalid or incomplete."""


@dataclass(frozen=True, slots=True)
class ToolSpec:
    """Describe one pinned external maximum-ratio compressor."""

    name: str
    version: str
    revision: str
    source_url: str
    encode_arguments: tuple[str, ...]
    decode_arguments: tuple[str, ...]
    executable_sha256: str
    distribution_sha256: str | None = None
    build: dict[str, str] | None = None


def tool_spec(name: str, mode: str) -> ToolSpec:
    """Return exact self-contained settings for an external compressor.

    Args:
        name: External codec name.
        mode: PAQ8PX calibration or maximum mode.

    Raises:
        MaximumRatioError: If the tool or mode is unsupported.

    Returns:
        Pinned tool metadata and command arguments.
    """

    if name == "paq8px":
        if mode == "calibration":
            encode = ("-8",)
        elif mode == "maximum":
            encode = ("-12L", "-lstmlayers=5")
        else:
            raise MaximumRatioError(f"unsupported PAQ8PX mode: {mode}")
        return ToolSpec(
            name="paq8px",
            version="217",
            revision=PAQ8PX_REVISION,
            source_url="https://github.com/hxim/paq8px",
            encode_arguments=encode,
            decode_arguments=("-d",),
            executable_sha256=PAQ8PX_EXECUTABLE_SHA256,
            distribution_sha256=PAQ8PX_RELEASE_SHA256,
        )
    if name == "cmix":
        if mode != "maximum":
            raise MaximumRatioError("cmix supports only the maximum mode")
        return ToolSpec(
            name="cmix",
            version="21",
            revision=CMIX_REVISION,
            source_url="https://github.com/byronknoll/cmix",
            encode_arguments=("-c",),
            decode_arguments=("-d",),
            executable_sha256=CMIX_EXECUTABLE_SHA256,
            build={
                "toolchain": "llvm-mingw 20261104 / LLVM 23.1.5 / UCRT x86_64",
                "toolchain_sha256": CMIX_TOOLCHAIN_SHA256,
                "flags": "-std=c++14 -O3 -Wall -static",
            },
        )
    raise MaximumRatioError(f"unsupported maximum-ratio tool: {name}")


def inspect_tool(executable: Path, spec: ToolSpec) -> dict:
    """Validate and fingerprint an external compressor executable.

    Args:
        executable: User-selected executable path.
        spec: Expected tool identity.

    Raises:
        MaximumRatioError: If the executable is missing or has another version.

    Returns:
        Reproducible executable identity.
    """

    resolved = executable.resolve()
    if not resolved.is_file():
        raise MaximumRatioError(f"{spec.name} executable not found: {resolved}")
    try:
        completed = subprocess.run(  # noqa: S603 - explicit benchmark tool
            [str(resolved)], capture_output=True, timeout=30
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise MaximumRatioError(f"cannot inspect {spec.name}: {error}") from error
    output = (completed.stdout + completed.stderr).decode(errors="replace")
    pattern = r"paq8px\s+v(\d+)" if spec.name == "paq8px" else r"cmix\s+version\s+(\d+)"
    match = re.search(pattern, output, re.IGNORECASE)
    if match is None or match.group(1) != spec.version:
        found = match.group(1) if match else "unknown"
        raise MaximumRatioError(f"{spec.name} {spec.version} required, found {found}")
    executable_sha256 = benchmark.sha256_file(resolved)
    if executable_sha256 != spec.executable_sha256:
        raise MaximumRatioError(
            f"unexpected {spec.name} executable SHA-256: {executable_sha256}"
        )
    return {
        "name": spec.name,
        "version": spec.version,
        "revision": spec.revision,
        "source_url": spec.source_url,
        "executable_name": resolved.name,
        "executable_sha256": executable_sha256,
        "distribution_sha256": spec.distribution_sha256,
        "build": spec.build,
    }


def benchmark_settings(spec: ToolSpec) -> dict:
    """Return exact settings included in provenance and cache keys."""

    return {
        "blc1": ["python", "-m", "bincompress", "encode", "--jobs", "2"],
        spec.name: {
            "encode": list(spec.encode_arguments),
            "decode": list(spec.decode_arguments),
            "external_dictionary": False,
            "external_pretraining": False,
        },
        "memory_sampling": {
            "metric": "rss_sum_process_tree",
            "interval_ms": int(benchmark.MEMORY_SAMPLE_INTERVAL_SECONDS * 1000),
        },
    }


def harness_source_fingerprint() -> str:
    """Hash the maximum-ratio runner independently of the codec sources."""

    return benchmark.sha256_file(Path(__file__).resolve())


def build_provenance(identity: dict, spec: ToolSpec) -> dict:
    """Build implementation and environment provenance for this track."""

    status = benchmark._git_output("status", "--porcelain")
    return {
        "schema": RESULT_SCHEMA,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "codec_revision": benchmark._git_output("rev-parse", "HEAD"),
        "working_tree_dirty": bool(status) if status is not None else None,
        "codec_source_sha256": benchmark.codec_source_fingerprint(),
        "harness_source_sha256": harness_source_fingerprint(),
        "manifest_sha256": benchmark.sha256_file(benchmark.MANIFEST_PATH),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "logical_cpu_count": os.cpu_count(),
        "competitor": identity,
        "settings": benchmark_settings(spec),
    }


def cache_key(entry: dict, provenance: dict) -> str:
    """Return a stable key for one input, codec revision, and external tool."""

    material = {
        "schema": RESULT_SCHEMA,
        "entry": {
            "id": entry["id"],
            "size": entry["size"],
            "sha256": entry["sha256"],
        },
        "codec_source_sha256": provenance["codec_source_sha256"],
        "harness_source_sha256": provenance["harness_source_sha256"],
        "manifest_sha256": provenance["manifest_sha256"],
        "python": provenance["python"],
        "competitor": provenance["competitor"],
        "settings": provenance["settings"],
    }
    encoded = json.dumps(material, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def run_external(executable: Path, spec: ToolSpec, source: Path, workdir: Path) -> dict:
    """Encode, decode, and verify one source with an external compressor."""

    archive = workdir / f"archive.{spec.name}"
    restored = workdir / "external-restored.bin"
    encoded = benchmark.run_measured(
        [str(executable.resolve()), *spec.encode_arguments, str(source), str(archive)]
    )
    decoded = benchmark.run_measured(
        [
            str(executable.resolve()),
            *spec.decode_arguments,
            str(archive),
            str(restored),
        ]
    )
    if benchmark.sha256_file(restored) != benchmark.sha256_file(source):
        raise MaximumRatioError(f"{spec.name} round trip SHA-256 mismatch")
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
    executable: Path,
    spec: ToolSpec,
    provenance: dict,
    entry_cache_key: str,
) -> dict:
    """Measure BLC1 and one maximum-ratio tool on a verified input."""

    source = benchmark.validate_source(entry).resolve()
    with tempfile.TemporaryDirectory(prefix="blc1-maxratio-") as temporary:
        workdir = Path(temporary)
        blc1 = benchmark.run_blc1(source, workdir)
        competitor = run_external(executable, spec, source, workdir)
    delta_pct = (blc1["size"] - competitor["size"]) / competitor["size"] * 100
    return {
        "id": entry["id"],
        "track": entry["track"],
        "tier": entry["tier"],
        "split": entry["split"],
        "input_size": entry["size"],
        "input_sha256": entry["sha256"],
        "cache_key": entry_cache_key,
        "provenance": provenance,
        "blc1": blc1,
        "competitor": competitor,
        "delta_pct": round(delta_pct, 3),
    }


def result_is_success(result: dict) -> bool:
    """Return whether a row has two verified lossless measurements."""

    return (
        "error" not in result
        and result.get("blc1", {}).get("roundtrip_ok") is True
        and result.get("competitor", {}).get("roundtrip_ok") is True
    )


def _load_results(path: Path) -> dict[str, dict]:
    """Load a result list indexed by input id."""

    if not path.exists():
        return {}
    loaded = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, list) or not all(
        isinstance(item, dict) and isinstance(item.get("id"), str) for item in loaded
    ):
        raise MaximumRatioError(f"invalid results file: {path}")
    return {item["id"]: item for item in loaded}


def _write_results(path: Path, results: list[dict]) -> None:
    """Atomically write maximum-ratio evidence."""

    path.parent.mkdir(exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def _ordered_results(results: dict[str, dict], entries: list[dict]) -> list[dict]:
    """Return available rows in manifest order."""

    return [results[entry["id"]] for entry in entries if entry["id"] in results]


def _default_executable(tool: str) -> Path:
    """Return the conventional ignored local path for a benchmark tool."""

    if tool == "paq8px":
        return benchmark.REPO_ROOT / "tools" / "paq8px-v217" / "paq8px.exe"
    return benchmark.REPO_ROOT / "tools" / "cmix-v21" / "cmix.exe"


def main() -> int:
    """Run selected maximum-ratio rows and fail on incomplete evidence."""

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tool", choices=["paq8px", "cmix"], default="paq8px")
    parser.add_argument("--mode", choices=["calibration", "maximum"], default="maximum")
    parser.add_argument("--profile", choices=["lite", "full"], default="lite")
    parser.add_argument("--only", help="comma-separated id prefixes")
    parser.add_argument("--executable")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    try:
        spec = tool_spec(args.tool, args.mode)
        executable = (
            Path(args.executable) if args.executable else _default_executable(args.tool)
        )
        identity = inspect_tool(executable, spec)
        provenance = build_provenance(identity, spec)
        manifest = json.loads(benchmark.MANIFEST_PATH.read_text(encoding="utf-8"))
    except (MaximumRatioError, OSError, json.JSONDecodeError) as error:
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

    result_path = benchmark.RESULTS_DIR / f"maxratio-{args.tool}-{args.mode}.json"
    try:
        results = _load_results(result_path)
    except (MaximumRatioError, OSError, json.JSONDecodeError) as error:
        print(str(error), file=sys.stderr)
        return 1

    for entry in entries:
        entry_key = cache_key(entry, provenance)
        cached = results.get(entry["id"])
        if (
            cached is not None
            and not args.force
            and result_is_success(cached)
            and cached.get("cache_key") == entry_key
        ):
            print(f"{entry['id']:>16}: cached (provenance verified)")
            continue
        print(f"{entry['id']:>16}: encoding with BLC1 and {args.tool}…", flush=True)
        try:
            result = benchmark_entry(entry, executable, spec, provenance, entry_key)
        except (
            MaximumRatioError,
            benchmark.BenchmarkError,
            OSError,
            subprocess.CalledProcessError,
        ) as error:
            result = {
                "id": entry["id"],
                "input_size": entry["size"],
                "input_sha256": entry["sha256"],
                "cache_key": entry_key,
                "provenance": provenance,
                "error": benchmark._error_message(error),
            }
            results[entry["id"]] = result
            _write_results(result_path, _ordered_results(results, profile_entries))
            print(f"{entry['id']:>16}: FAILED: {result['error']}", flush=True)
            continue
        results[entry["id"]] = result
        _write_results(result_path, _ordered_results(results, profile_entries))
        print(
            f"{entry['id']:>16}: BLC1 {result['blc1']['size']:,}; "
            f"{args.tool} {result['competitor']['size']:,}; "
            f"BLC1 delta {result['delta_pct']:+.3f}%; round trip verified",
            flush=True,
        )

    ordered = _ordered_results(results, entries)
    return (
        0
        if len(ordered) == len(entries) and all(map(result_is_success, ordered))
        else 1
    )


if __name__ == "__main__":
    sys.exit(main())
