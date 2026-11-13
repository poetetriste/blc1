"""Render provenance-verified public-corpus results as Markdown.

The held-out ``eval`` split is the only headline metric. Training and combined
figures remain visible as diagnostics and coverage information. ``--write``
refuses incomplete, stale-schema, or non-lossless result sets.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import platform
import sys
from pathlib import Path

if __package__:
    from corpus.benchmark import (
        BENCHMARK_DEPENDENCIES,
        EXPECTED_SEVEN_ZIP_VERSION,
        RESULT_SCHEMA,
        benchmark_settings,
        cache_key,
        codec_source_fingerprint,
        sha256_file,
    )
else:
    from benchmark import (  # type: ignore[no-redef]
        BENCHMARK_DEPENDENCIES,
        EXPECTED_SEVEN_ZIP_VERSION,
        RESULT_SCHEMA,
        benchmark_settings,
        cache_key,
        codec_source_fingerprint,
        sha256_file,
    )

CORPUS_DIR = Path(__file__).resolve().parent
REPO_ROOT = CORPUS_DIR.parent
RESULTS_DIR = CORPUS_DIR / "results"
MANIFEST_PATH = CORPUS_DIR / "manifest.json"
BENCHMARK_PATH = REPO_ROOT / "BENCHMARK.md"

BEGIN_MARKER = "<!-- PUBLIC-CORPUS:BEGIN -->"
END_MARKER = "<!-- PUBLIC-CORPUS:END -->"


def result_failure(result: dict) -> str | None:
    """Return why one result is not publishable, or None when it is valid."""

    if "error" in result:
        return str(result["error"])
    if result.get("blc1", {}).get("roundtrip_ok") is not True:
        return "BLC1 round trip was not verified"
    if result.get("seven_zip", {}).get("roundtrip_ok") is not True:
        return "7-Zip round trip was not verified"
    for codec in ("blc1", "seven_zip"):
        measurement = result.get(codec, {})
        for field in ("encode_seconds", "decode_seconds"):
            value = measurement.get(field)
            if type(value) not in (int, float) or value < 0:
                return f"{codec} {field} is missing or invalid"
        for field in ("encode_peak_rss_bytes", "decode_peak_rss_bytes"):
            value = measurement.get(field)
            if type(value) is not int or value <= 0:
                return f"{codec} {field} is missing or invalid"
    provenance = result.get("provenance")
    if not isinstance(provenance, dict) or provenance.get("schema") != RESULT_SCHEMA:
        return "missing current benchmark provenance"
    if not isinstance(result.get("cache_key"), str):
        return "missing benchmark cache key"
    return None


def validation_errors(results: list[dict], entries: list[dict]) -> list[str]:
    """Return all completeness and integrity failures for a selected profile."""

    by_id = {result.get("id"): result for result in results}
    errors: list[str] = []
    current_source_sha = codec_source_fingerprint()
    current_manifest_sha = sha256_file(MANIFEST_PATH)
    current_dependencies = {
        name: importlib.metadata.version(name) for name in BENCHMARK_DEPENDENCIES
    }
    expected_settings = benchmark_settings()
    for entry in entries:
        result = by_id.get(entry["id"])
        if result is None:
            errors.append(f"{entry['id']}: result is missing")
            continue
        failure = result_failure(result)
        if failure is not None:
            errors.append(f"{entry['id']}: {failure}")
            continue
        if result.get("input_sha256") != entry["sha256"]:
            errors.append(f"{entry['id']}: result input hash does not match manifest")
            continue
        provenance = result["provenance"]
        if provenance.get("codec_source_sha256") != current_source_sha:
            errors.append(f"{entry['id']}: result is stale for current codec sources")
        if provenance.get("manifest_sha256") != current_manifest_sha:
            errors.append(f"{entry['id']}: result is stale for current manifest")
        if provenance.get("python") != platform.python_version():
            errors.append(f"{entry['id']}: result uses a different Python version")
        if provenance.get("dependencies") != current_dependencies:
            errors.append(f"{entry['id']}: result uses different codec dependencies")
        if provenance.get("settings") != expected_settings:
            errors.append(f"{entry['id']}: result uses different benchmark settings")
        if provenance.get("seven_zip", {}).get("version") != EXPECTED_SEVEN_ZIP_VERSION:
            errors.append(f"{entry['id']}: result uses a different 7-Zip version")
        if result.get("cache_key") != cache_key(entry, provenance):
            errors.append(f"{entry['id']}: result cache key is invalid")
    return errors


def _summary_lines(title: str, results: list[dict], purpose: str) -> list[str]:
    """Render one deterministic metric group."""

    if not results:
        return [f"### {title}", "", "No completed entries.", ""]
    total_in = sum(result["input_size"] for result in results)
    total_blc1 = sum(result["blc1"]["size"] for result in results)
    total_7z = sum(result["seven_zip"]["size"] for result in results)
    aggregate = (total_blc1 - total_7z) / total_7z * 100
    mean = sum(result["delta_pct"] for result in results) / len(results)
    worst = max(results, key=lambda result: result["delta_pct"])
    best = min(results, key=lambda result: result["delta_pct"])
    wins = sum(result["delta_pct"] < 0 for result in results)
    return [
        f"### {title}",
        "",
        purpose,
        "",
        f"- Samples: {len(results)}; BLC1 wins: {wins}/{len(results)}.",
        f"- Input: {total_in:,} bytes.",
        f"- Aggregate: BLC1 {total_blc1:,} vs 7-Zip {total_7z:,}: "
        f"**{aggregate:+.3f}%**.",
        f"- Mean per-file delta: {mean:+.3f}%.",
        f"- Worst: {worst['id']} at {worst['delta_pct']:+.3f}%; "
        f"best: {best['id']} at {best['delta_pct']:+.3f}%.",
        "",
    ]


def render_section(results: list[dict], profile: str) -> str:
    """Render a complete public-corpus Markdown section."""

    manifest = {
        entry["id"]: entry
        for entry in json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))["entries"]
    }
    ok = [result for result in results if result_failure(result) is None]
    failed = [result for result in results if result_failure(result) is not None]
    lines = [
        BEGIN_MARKER,
        "",
        f"## Public corpus ({profile} profile)",
        "",
        "Every input is fetched from a pinned upstream release and verified against",
        "`corpus/manifest.json`. Both BLC1 and the 7-Zip baseline are decoded and",
        "SHA-256 checked. Cache reuse is bound to input hashes, codec sources,",
        "dependencies, settings, and the exact 7-Zip executable.",
        "",
    ]
    eval_results = [result for result in ok if result["split"] == "eval"]
    train_results = [result for result in ok if result["split"] == "train"]
    lines += _summary_lines(
        "Held-out evaluation — headline",
        eval_results,
        "These project families are excluded from codec and parameter tuning.",
    )
    lines += _summary_lines(
        "Training split — diagnostic",
        train_results,
        "These entries may guide implementation and tuning; they are not the headline.",
    )
    lines += _summary_lines(
        "Combined profile — coverage only",
        ok,
        "The combined number describes corpus coverage and is not a held-out claim.",
    )
    if ok:
        lines += [
            "### Per-file results",
            "",
            "| Entry | Split | Track | Compiler | Input bytes | BLC1 | 7-Zip | BLC1 delta |",
            "|---|---|---|---|---:|---:|---:|---:|",
        ]
        for result in sorted(ok, key=lambda item: item["input_size"]):
            entry = manifest[result["id"]]
            lines.append(
                f"| {entry['project']} {entry['version']} | {result['split']} "
                f"| {result['track']} | {entry['compiler']} "
                f"| {result['input_size']:,} | {result['blc1']['size']:,} "
                f"| {result['seven_zip']['size']:,} "
                f"| {result['delta_pct']:+.3f}% |"
            )
        total_encode = sum(result["blc1"]["encode_seconds"] for result in ok)
        total_decode = sum(result["blc1"]["decode_seconds"] for result in ok)
        total_7z_encode = sum(result["seven_zip"]["encode_seconds"] for result in ok)
        total_7z_decode = sum(result["seven_zip"]["decode_seconds"] for result in ok)
        blc1_encode_peak = max(result["blc1"]["encode_peak_rss_bytes"] for result in ok)
        blc1_decode_peak = max(result["blc1"]["decode_peak_rss_bytes"] for result in ok)
        seven_encode_peak = max(
            result["seven_zip"]["encode_peak_rss_bytes"] for result in ok
        )
        seven_decode_peak = max(
            result["seven_zip"]["decode_peak_rss_bytes"] for result in ok
        )
        provenance = ok[0]["provenance"]
        revision = provenance.get("codec_revision") or "unavailable"
        seven_zip = provenance["seven_zip"]
        lines += [
            "",
            f"Measured encoder wall time: BLC1 {total_encode:.0f}s total vs 7-Zip "
            f"{total_7z_encode:.1f}s. Timing is environment-specific and is reported, "
            "not used as a leadership claim.",
            f"Measured decoder wall time: BLC1 {total_decode:.1f}s total vs 7-Zip "
            f"{total_7z_decode:.1f}s.",
            "Peak sampled process-tree RSS across files: "
            f"BLC1 encode {blc1_encode_peak / 2**20:.1f} MiB, "
            f"decode {blc1_decode_peak / 2**20:.1f} MiB; "
            f"7-Zip encode {seven_encode_peak / 2**20:.1f} MiB, "
            f"decode {seven_decode_peak / 2**20:.1f} MiB.",
            "RSS is the sum of the root process and descendants sampled every 10 ms.",
            "",
            "### Resource measurements",
            "",
            "| Entry | BLC1 enc s | BLC1 dec s | BLC1 enc MiB | BLC1 dec MiB "
            "| 7-Zip enc s | 7-Zip dec s | 7-Zip enc MiB | 7-Zip dec MiB |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for result in sorted(ok, key=lambda item: item["input_size"]):
            entry = manifest[result["id"]]
            blc1 = result["blc1"]
            seven = result["seven_zip"]
            lines.append(
                f"| {entry['project']} {entry['version']} "
                f"| {blc1['encode_seconds']:.2f} | {blc1['decode_seconds']:.2f} "
                f"| {blc1['encode_peak_rss_bytes'] / 2**20:.1f} "
                f"| {blc1['decode_peak_rss_bytes'] / 2**20:.1f} "
                f"| {seven['encode_seconds']:.2f} | {seven['decode_seconds']:.2f} "
                f"| {seven['encode_peak_rss_bytes'] / 2**20:.1f} "
                f"| {seven['decode_peak_rss_bytes'] / 2**20:.1f} |"
            )
        lines += [
            "",
            "Provenance: codec revision "
            f"`{revision[:12]}`, source fingerprint "
            f"`{provenance['codec_source_sha256'][:12]}…`, Python "
            f"{provenance['python']}, 7-Zip {seven_zip['version']} "
            f"(`{seven_zip['sha256'][:12]}…`).",
            "",
        ]
    if failed:
        lines.append("Failed or unverified entries (never included in metrics):")
        for result in failed:
            lines.append(f"- {result.get('id', '<unknown>')}: {result_failure(result)}")
        lines.append("")
    lines += [
        "The section is regenerated only from a complete, provenance-verified result set",
        "by `python corpus/report.py --write`.",
        "",
        END_MARKER,
    ]
    return "\n".join(lines)


def splice(section: str) -> None:
    """Replace the generated public-corpus section in BENCHMARK.md."""

    text = BENCHMARK_PATH.read_text(encoding="utf-8")
    if BEGIN_MARKER in text and END_MARKER in text:
        head = text.split(BEGIN_MARKER)[0]
        tail = text.split(END_MARKER, 1)[1]
        updated = head + section + tail
    else:
        updated = text.rstrip() + "\n\n" + section + "\n"
    BENCHMARK_PATH.write_text(updated, encoding="utf-8")


def main() -> int:
    """Render or write a report, failing closed on incomplete evidence."""

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--profile", default="lite", choices=["lite", "full"])
    parser.add_argument("--write", action="store_true", help="splice into BENCHMARK.md")
    args = parser.parse_args()

    results_path = RESULTS_DIR / f"{args.profile}.json"
    if not results_path.exists():
        print(f"no results file: {results_path}", file=sys.stderr)
        return 1
    try:
        results = json.loads(results_path.read_text(encoding="utf-8"))
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        print(f"cannot load benchmark evidence: {error}", file=sys.stderr)
        return 1
    entries = [
        entry
        for entry in manifest["entries"]
        if args.profile in entry["profiles"] or args.profile == "full"
    ]
    errors = validation_errors(results, entries)
    section = render_section(results, args.profile)
    if errors:
        print("report validation failed:", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        if not args.write:
            print(section)
        return 1
    if args.write:
        splice(section)
        print(f"updated {BENCHMARK_PATH}")
    else:
        print(section)
    return 0


if __name__ == "__main__":
    sys.exit(main())
