"""Regression tests for public-corpus verification and reporting."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from corpus import benchmark, fetch, maxratio, report


def _entry(data: bytes = b"pinned executable") -> dict:
    """Build one minimal manifest entry for corpus-tool tests."""

    return {
        "id": "sample-x64",
        "project": "Sample",
        "version": "1.0",
        "file": "sample.exe",
        "track": "pe-x64",
        "tier": "S",
        "split": "eval",
        "profiles": ["lite"],
        "compiler": "test",
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def _provenance() -> dict:
    """Build current-schema provenance for report tests."""

    return {
        "schema": benchmark.RESULT_SCHEMA,
        "codec_revision": "a" * 40,
        "codec_source_sha256": "b" * 64,
        "manifest_sha256": "c" * 64,
        "python": "3.12.0",
        "dependencies": {
            "iced-x86": "1.22.0",
            "psutil": "7.2.2",
            "pyppmd": "1.3.1",
        },
        "seven_zip": {"version": "26.06", "sha256": "d" * 64, "name": "7z.exe"},
        "settings": {
            "blc1": ["encode"],
            "seven_zip": ["a"],
            "memory_sampling": {
                "metric": "rss_sum_process_tree",
                "interval_ms": 10,
            },
        },
    }


def _result(entry: dict) -> dict:
    """Build one valid benchmark result for corpus-tool tests."""

    return {
        "id": entry["id"],
        "track": entry["track"],
        "tier": entry["tier"],
        "split": entry["split"],
        "input_size": entry["size"],
        "input_sha256": entry["sha256"],
        "cache_key": "e" * 64,
        "provenance": _provenance(),
        "blc1": {
            "size": 80,
            "encode_seconds": 2.0,
            "decode_seconds": 0.1,
            "encode_peak_rss_bytes": 200,
            "decode_peak_rss_bytes": 100,
            "roundtrip_ok": True,
        },
        "seven_zip": {
            "size": 100,
            "encode_seconds": 1.0,
            "decode_seconds": 0.05,
            "encode_peak_rss_bytes": 50,
            "decode_peak_rss_bytes": 40,
            "roundtrip_ok": True,
        },
        "delta_pct": -20.0,
    }


def test_fetch_check_reports_missing_without_creating_directories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Check-only mode must be non-mutating and fail on a missing input."""

    entry = _entry()
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"entries": [entry]}), encoding="utf-8")
    files = tmp_path / "files"
    downloads = tmp_path / "downloads"
    monkeypatch.setattr(fetch, "MANIFEST_PATH", manifest)
    monkeypatch.setattr(fetch, "FILES_DIR", files)
    monkeypatch.setattr(fetch, "DOWNLOADS_DIR", downloads)
    monkeypatch.setattr(sys, "argv", ["fetch.py", "--check"])

    assert fetch.main() == 1
    assert not files.exists()
    assert not downloads.exists()
    output = capsys.readouterr().out
    assert "MISSING" in output
    assert "0/1 entries verified" in output


def test_fetch_check_preserves_mismatched_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A read-only integrity check must not delete a mismatched local file."""

    entry = _entry()
    files = tmp_path / "files"
    files.mkdir()
    target = files / entry["file"]
    target.write_bytes(b"different")
    monkeypatch.setattr(fetch, "FILES_DIR", files)

    result = fetch.process_entry(entry, check_only=True, seven_zip=None)

    assert not result.ok
    assert "mismatch" in result.message
    assert target.read_bytes() == b"different"


def test_benchmark_rejects_input_not_matching_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Benchmarking cannot proceed on an unpinned local file."""

    entry = _entry()
    files = tmp_path / "files"
    files.mkdir()
    (files / entry["file"]).write_bytes(b"different")
    monkeypatch.setattr(benchmark, "FILES_PATH", files)

    with pytest.raises(benchmark.BenchmarkError, match="size mismatch"):
        benchmark.validate_source(entry)


def test_cache_requires_current_key_and_both_round_trips() -> None:
    """Stale or non-lossless results must never be reused."""

    entry = _entry()
    result = _result(entry)

    assert benchmark.cache_is_valid(result, result["cache_key"])
    assert not benchmark.cache_is_valid(result, "different")
    result["blc1"]["roundtrip_ok"] = False
    assert not benchmark.cache_is_valid(result, "different")


def test_cache_key_changes_with_relevant_provenance() -> None:
    """Codec and baseline identity changes must invalidate cached measurements."""

    entry = _entry()
    provenance = _provenance()
    first = benchmark.cache_key(entry, provenance)
    provenance["codec_source_sha256"] = "f" * 64

    assert benchmark.cache_key(entry, provenance) != first


def test_partial_benchmark_keeps_unselected_results_in_manifest_order() -> None:
    """A filtered run must update rows without deleting unrelated evidence."""

    first = _entry(b"first")
    second = {**_entry(b"second"), "id": "second-x64"}
    results = {
        second["id"]: _result(second),
        first["id"]: _result(first),
    }

    ordered = benchmark._ordered_results(results, [first, second])

    assert [result["id"] for result in ordered] == [first["id"], second["id"]]


def test_measured_command_captures_output_and_peak_memory() -> None:
    """Subprocess measurement records output, time, and nonzero resident memory."""

    measured = benchmark.run_measured([sys.executable, "-c", "print('measured')"])

    assert measured.stdout.strip() == b"measured"
    assert measured.elapsed_seconds >= 0
    assert measured.peak_rss_bytes > 0


def test_measured_command_preserves_subprocess_failure() -> None:
    """Measurement must retain exit status and stderr for fail-closed handling."""

    with pytest.raises(subprocess.CalledProcessError) as caught:
        benchmark.run_measured(
            [
                sys.executable,
                "-c",
                "import sys; sys.stderr.write('failed'); sys.exit(3)",
            ]
        )

    assert caught.value.returncode == 3
    assert caught.value.stderr == b"failed"


def test_report_rejects_false_round_trip_and_missing_provenance() -> None:
    """Invalid results must be named as publication blockers."""

    entry = _entry()
    result = _result(entry)
    result["blc1"]["roundtrip_ok"] = False
    assert report.validation_errors([result], [entry]) == [
        "sample-x64: BLC1 round trip was not verified"
    ]
    result["blc1"]["roundtrip_ok"] = True
    result.pop("provenance")
    assert report.validation_errors([result], [entry]) == [
        "sample-x64: missing current benchmark provenance"
    ]


def test_report_rejects_missing_resource_measurement() -> None:
    """Publication must fail when a successful row lacks measured peak memory."""

    entry = _entry()
    result = _result(entry)
    result["blc1"].pop("encode_peak_rss_bytes")

    assert report.result_failure(result) == (
        "blc1 encode_peak_rss_bytes is missing or invalid"
    )


def test_report_rejects_results_from_stale_codec_sources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Direct report generation must not bypass source-fingerprint validation."""

    entry = _entry()
    result = _result(entry)
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"entries": [entry]}), encoding="utf-8")
    monkeypatch.setattr(report, "MANIFEST_PATH", manifest)
    monkeypatch.setattr(report, "codec_source_fingerprint", lambda: "stale")

    errors = report.validation_errors([result], [entry])

    assert "sample-x64: result is stale for current codec sources" in errors


def test_report_uses_eval_as_headline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The generated report must not present train+eval as held-out evidence."""

    eval_entry = _entry()
    train_entry = {**_entry(b"training"), "id": "train-x64", "split": "train"}
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps({"entries": [eval_entry, train_entry]}), encoding="utf-8"
    )
    monkeypatch.setattr(report, "MANIFEST_PATH", manifest)
    rendered = report.render_section(
        [_result(eval_entry), _result(train_entry)], profile="lite"
    )

    assert "Held-out evaluation — headline" in rendered
    assert "Training split — diagnostic" in rendered
    assert "Combined profile — coverage only" in rendered
    assert "| Sample 1.0 | eval |" in rendered
    assert "| Sample 1.0 | train |" in rendered


def test_ppmd_worker_timeout_rejects_candidate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A hung native worker must be rejected instead of hanging the encoder."""

    from bincompress import ppmd

    def timeout(*args: object, **kwargs: object) -> None:
        raise subprocess.TimeoutExpired(cmd="worker", timeout=1)

    monkeypatch.setattr(ppmd.subprocess, "run", timeout)

    assert ppmd._encode_candidate(8, b"framed") is None


def test_maxratio_settings_are_self_contained() -> None:
    """Published maximum settings must not rely on external training data."""

    spec = maxratio.tool_spec("paq8px", "maximum")
    settings = maxratio.benchmark_settings(spec)

    assert spec.encode_arguments == ("-12L", "-lstmlayers=5")
    assert "-E" not in spec.encode_arguments
    assert "-T" not in spec.encode_arguments
    assert settings["paq8px"]["external_dictionary"] is False
    assert settings["paq8px"]["external_pretraining"] is False


def test_maxratio_cache_key_binds_external_binary() -> None:
    """Changing the competitor executable must invalidate cached evidence."""

    entry = _entry()
    spec = maxratio.tool_spec("paq8px", "calibration")
    provenance = {
        "codec_source_sha256": "a" * 64,
        "harness_source_sha256": "f" * 64,
        "manifest_sha256": "b" * 64,
        "python": "3.12.0",
        "competitor": {"executable_sha256": "c" * 64},
        "settings": maxratio.benchmark_settings(spec),
    }
    first = maxratio.cache_key(entry, provenance)
    provenance["competitor"]["executable_sha256"] = "d" * 64

    assert maxratio.cache_key(entry, provenance) != first


def test_cmix_rejects_nonmaximum_mode() -> None:
    """cmix has no lower-memory profile in the pinned command interface."""

    with pytest.raises(maxratio.MaximumRatioError, match="only the maximum"):
        maxratio.tool_spec("cmix", "calibration")


def test_cmix_build_is_portable_and_pinned() -> None:
    """cmix provenance must name its deterministic native build recipe."""

    spec = maxratio.tool_spec("cmix", "maximum")

    assert spec.executable_sha256 == maxratio.CMIX_EXECUTABLE_SHA256
    assert spec.build is not None
    assert spec.build["flags"] == "-std=c++14 -O3 -Wall -static"
    assert "-Ofast" not in spec.build["flags"]
    assert "-march=native" not in spec.build["flags"]
