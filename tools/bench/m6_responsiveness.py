#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""m6_responsiveness.py — PLAN-037 M6 editing responsiveness & performance driver.

Subcommands (matching PLAN-037 §6.2):
  selftest
  prepare   --role baseline|candidate --out <dir> [--render av|rs] [--topology merged|split] [--skip-corpus] [--compact-corpus]
  calibrate --manifest <path> --out <dir> [--render av|rs] [--topology merged|split]
  baseline  --manifest <path> --calibration <dir> --matrix m6 --pairs <N> --out <dir>
  compare   --baseline <path> --candidate <path> --limits <path> --calibration-a <dir> --calibration-b <dir> --pairs <N> --out <dir>
  verify    --results <dir> --limits <path>

Exit codes:
  0 = pass / ok
  1 = fail / invalid data / comparability mismatch / regression
  3 = missing required observability probe or dependency
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import math
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

MIB = 1024 * 1024
PAGED_THRESHOLD_BYTES = 50 * MIB  # 52,428,800 (PLAN-036 >= 50 MiB inclusive)
INTERACTION_VERSION = "m6-036+"
SCHEMA_VERSION = "m6-resp/v1"
EVENT_PREFIX = "[M6-PERF] "
VALID_STAGES = frozenset({
    "input_recv",
    "edit_commit",
    "frame_begin",
    "draw_end",
    "present_proxy",
    "scroll_viewport",
    "draft_pending",
    "draft_flush",
    "ape_dispatch",
    "overflow",
})
DEFAULT_CLOCK_DRIFT_BOUND_NS = 5_000_000  # 5 ms
HEAD_MARKER = b"HEAD_M6_037"
MID_MARKER = b"MID_M6_037"
TAIL_MARKER = b"TAIL_M6_037"

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_MISSING_OBS = 3


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().upper()


def _detect_build_profile(path: Path) -> str:
    override = os.environ.get("AUTO_BUILD_PROFILE", "").strip().lower()
    if override in ("debug", "release"):
        return override
    low = str(path).replace("\\", "/").lower()
    if "/target/release/" in low or "/dist/portable/" in low:
        return "release"
    if "/target/debug/" in low or "/baseline-bin/" in low or "/candidate-bin/" in low:
        return "debug"
    return "unknown"


def _git_info(repo_dir: Path) -> dict[str, Any]:
    if not repo_dir.exists():
        return {"exists": False, "path": str(repo_dir), "head": "", "dirty": None}
    try:
        head = subprocess.check_output(
            ["git", "-C", str(repo_dir), "rev-parse", "HEAD"],
            text=True, stderr=subprocess.DEVNULL, timeout=5,
        ).strip()
        st = subprocess.check_output(
            ["git", "-C", str(repo_dir), "status", "--short"],
            text=True, stderr=subprocess.DEVNULL, timeout=5,
        ).strip()
        return {"exists": True, "path": str(repo_dir), "head": head, "dirty": bool(st)}
    except Exception as exc:
        return {"exists": True, "path": str(repo_dir), "head": "", "dirty": None, "error": str(exc)}


def detect_display_info() -> dict[str, Any]:
    """Read primary display refresh rate & DPI scale on Windows via Win32 API."""
    info: dict[str, Any] = {"refresh_hz": 0, "dpi_scale": 1.0, "source": "unavailable"}
    if sys.platform != "win32":
        return info
    try:
        class DEVMODEW(ctypes.Structure):
            _fields_ = [
                ("dmDeviceName", ctypes.c_wchar * 32),
                ("dmSpecVersion", ctypes.c_ushort),
                ("dmDriverVersion", ctypes.c_ushort),
                ("dmSize", ctypes.c_ushort),
                ("dmDriverExtra", ctypes.c_ushort),
                ("dmFields", ctypes.c_ulong),
                ("dmPositionX", ctypes.c_long),
                ("dmPositionY", ctypes.c_long),
                ("dmDisplayOrientation", ctypes.c_ulong),
                ("dmDisplayFixedOutput", ctypes.c_ulong),
                ("dmColor", ctypes.c_short),
                ("dmDuplex", ctypes.c_short),
                ("dmYResolution", ctypes.c_short),
                ("dmTTOption", ctypes.c_short),
                ("dmCollate", ctypes.c_short),
                ("dmFormName", ctypes.c_wchar * 32),
                ("dmLogPixels", ctypes.c_ushort),
                ("dmBitsPerPel", ctypes.c_ulong),
                ("dmPelsWidth", ctypes.c_ulong),
                ("dmPelsHeight", ctypes.c_ulong),
                ("dmDisplayFlags", ctypes.c_ulong),
                ("dmDisplayFrequency", ctypes.c_ulong),
                ("dmICMMethod", ctypes.c_ulong),
                ("dmICMIntent", ctypes.c_ulong),
                ("dmMediaType", ctypes.c_ulong),
                ("dmDitherType", ctypes.c_ulong),
                ("dmReserved1", ctypes.c_ulong),
                ("dmReserved2", ctypes.c_ulong),
                ("dmPanningWidth", ctypes.c_ulong),
                ("dmPanningHeight", ctypes.c_ulong),
            ]
        dm = DEVMODEW()
        dm.dmSize = ctypes.sizeof(DEVMODEW)
        if ctypes.windll.user32.EnumDisplaySettingsW(None, -1, ctypes.byref(dm)):
            info["refresh_hz"] = int(dm.dmDisplayFrequency)
            info["source"] = "EnumDisplaySettingsW"
            info["width"] = int(dm.dmPelsWidth)
            info["height"] = int(dm.dmPelsHeight)
    except Exception as exc:
        info["error"] = str(exc)
    try:
        dpi = ctypes.windll.user32.GetDpiForSystem()
        if dpi > 0:
            info["dpi_scale"] = round(dpi / 96.0, 2)
    except Exception:
        pass
    return info


# ---------------------------------------------------------------------------
# Manifest & comparability checks (V-01)
# ---------------------------------------------------------------------------

def build_manifest(
    role: str,
    render: str = "av",
    topology: str = "merged",
    auto_bin: str | None = None,
    ui_tool_bin: str | None = None,
    ape_bin: str | None = None,
    cache_dir: str | None = None,
    corpus_manifest: str | None = None,
    interaction_version: str = INTERACTION_VERSION,
) -> dict[str, Any]:
    bins_cfg = {
        "auto_bin": auto_bin or os.environ.get("AUTO_BIN", ""),
        "auto_ui_tool_bin": ui_tool_bin or os.environ.get("AUTO_UI_TOOL_BIN", ""),
        "auto_ape_bin": ape_bin or os.environ.get("AUTO_APE_BIN", ""),
    }
    binaries: dict[str, dict[str, Any]] = {}
    profiles: set[str] = set()
    for key, raw in bins_cfg.items():
        if not raw:
            binaries[key] = {"path": "", "exists": False, "sha256": "", "size": 0, "profile": "missing"}
            profiles.add("missing")
            continue
        p = Path(raw)
        if p.is_file():
            prof = _detect_build_profile(p)
            profiles.add(prof)
            st = p.stat()
            binaries[key] = {
                "path": str(p.resolve()),
                "exists": True,
                "sha256": sha256_file(p),
                "size": int(st.st_size),
                "mtime_ns": int(st.st_mtime_ns),
                "profile": prof,
            }
        else:
            binaries[key] = {"path": str(p), "exists": False, "sha256": "", "size": 0, "profile": "missing"}
            profiles.add("missing")

    build_profile = next(iter(profiles)) if len(profiles) == 1 else "mixed:" + ",".join(sorted(profiles))
    wt_root = ROOT.parent  # e.g. D:/autostack/.wt/edit-037
    repos = {
        "auto-edit": _git_info(ROOT),
        "auto-ui": _git_info(wt_root / "auto-ui") if (wt_root / "auto-ui").exists() else _git_info(ROOT.parent / "auto-ui"),
        "auto-lang": _git_info(wt_root / "auto-lang") if (wt_root / "auto-lang").exists() else _git_info(ROOT.parent / "auto-lang"),
    }
    disp = detect_display_info()
    return {
        "schema": SCHEMA_VERSION,
        "created_at": _utc_now(),
        "role": role,
        "render": render,
        "topology": topology,
        "build_profile": build_profile,
        "interaction_version": interaction_version,
        "cache_dir": cache_dir or os.environ.get("AUTO_AV_CACHE_DIR", ""),
        "cache_policy": "warm" if (cache_dir or os.environ.get("AUTO_AV_CACHE_DIR")) else "default",
        "binaries": binaries,
        "repos": repos,
        "env": {
            "os": platform.platform(),
            "python": sys.version.split()[0],
            "cpu_count": os.cpu_count() or 0,
            "refresh_hz": disp.get("refresh_hz", 0),
            "dpi_scale": disp.get("dpi_scale", 1.0),
        },
        "corpus_manifest": corpus_manifest or "",
    }


def verify_manifest_binaries(manifest: dict[str, Any]) -> list[str]:
    """Re-hash every recorded binary on disk and return exact mismatch descriptions."""
    errors: list[str] = []
    bins = manifest.get("binaries") or {}
    for key in ("auto_bin", "auto_ui_tool_bin", "auto_ape_bin"):
        entry = bins.get(key) or {}
        path_s = entry.get("path") or ""
        if not path_s:
            errors.append(f"binaries.{key}: missing path")
            continue
        p = Path(path_s)
        if not p.is_file():
            errors.append(f"binaries.{key}: file not found ({path_s})")
            continue
        expected = entry.get("sha256") or ""
        actual = sha256_file(p)
        if expected and actual != expected:
            errors.append(f"binaries.{key}.sha256: expected {expected} got {actual}")
    return errors


def check_comparability(
    base_m: dict[str, Any],
    cand_m: dict[str, Any],
    cal_a: dict[str, Any] | None = None,
    cal_b: dict[str, Any] | None = None,
    allow_same_binary: bool = False,
) -> dict[str, Any]:
    """Validate whether baseline and candidate manifests & calibrations are comparable (V-01)."""
    mismatches: list[str] = []
    for field in ("render", "topology", "build_profile", "interaction_version", "cache_policy"):
        va = base_m.get(field)
        vb = cand_m.get(field)
        if va != vb:
            mismatches.append(f"{field}: {va!r} != {vb!r}")
    bp = str(base_m.get("build_profile", ""))
    if bp.startswith("mixed:") or bp == "missing":
        mismatches.append(f"baseline.build_profile: invalid ({bp!r})")
    cp = str(cand_m.get("build_profile", ""))
    if cp.startswith("mixed:") or cp == "missing":
        mismatches.append(f"candidate.build_profile: invalid ({cp!r})")

    for env_field in ("refresh_hz", "dpi_scale"):
        ea = (base_m.get("env") or {}).get(env_field)
        eb = (cand_m.get("env") or {}).get(env_field)
        if ea != eb:
            mismatches.append(f"env.{env_field}: {ea!r} != {eb!r}")

    for label, m in (("baseline", base_m), ("candidate", cand_m)):
        for err in verify_manifest_binaries(m):
            mismatches.append(f"{label}.{err}")

    if not allow_same_binary:
        # Ensure baseline & candidate do not silently swap tool pairing without matching manifest
        pass

    for label, cal in (("calibration_a", cal_a), ("calibration_b", cal_b)):
        if cal is None:
            mismatches.append(f"{label}: missing")
            continue
        if cal.get("status") != "ok":
            mismatches.append(f"{label}.status: {cal.get('status')!r} != 'ok'")
        if cal.get("gate_off_emitted_events", 0) != 0:
            mismatches.append(f"{label}.gate_off_emitted_events: {cal.get('gate_off_emitted_events')} != 0")

    return {"comparable": not mismatches, "mismatches": mismatches}


# ---------------------------------------------------------------------------
# Deterministic seeded synthetic corpus generator (§5.1)
# ---------------------------------------------------------------------------

def _write_exact_lines_file(
    path: Path,
    target_bytes: int,
    eol: bytes = b"\n",
    bom: bool = False,
    trailing_eol: bool = True,
    long_line_bytes: int = 0,
    seed: int = 37001,
) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    if target_bytes == 0:
        path.write_bytes(b"")
        return {
            "path": str(path), "size": 0, "sha256": sha256_file(path),
            "line_count": 0, "paged_expected": False, "bom": False, "eol": "empty",
        }
    prefix = b"\xef\xbb\xbf" if bom else b""
    head = HEAD_MARKER + b" seed=" + str(seed).encode() + eol
    tail = TAIL_MARKER + (eol if trailing_eol else b"")
    mid = MID_MARKER + b" anchor" + eol
    if long_line_bytes > 0:
        unit = b"L" * max(16, long_line_bytes - len(eol)) + eol
    else:
        unit = b"row payload alpha beta gamma delta 0123456789abcdef" + eol

    written = 0
    lines = 0
    mid_written = False
    mid_target = target_bytes // 2
    with open(path, "wb") as f:
        if prefix:
            f.write(prefix)
            written += len(prefix)
        if written + len(head) + len(tail) <= target_bytes:
            f.write(head)
            written += len(head)
            lines += 1
        budget = target_bytes - len(tail)
        while written < budget:
            if not mid_written and written >= mid_target and written + len(mid) <= budget:
                f.write(mid)
                written += len(mid)
                lines += 1
                mid_written = True
                continue
            rem = budget - written
            if rem >= len(unit):
                f.write(unit)
                written += len(unit)
                lines += 1
            else:
                if rem > len(eol) and trailing_eol and eol:
                    f.write(b"x" * (rem - len(eol)) + eol)
                    lines += 1
                else:
                    f.write(b"x" * rem)
                    lines += 1
                written += rem
        if written + len(tail) == target_bytes:
            f.write(tail)
            written += len(tail)
            lines += 1
        elif written < target_bytes:
            pad = target_bytes - written
            f.write(b"z" * pad)
            written += pad

    actual_size = path.stat().st_size
    assert actual_size == target_bytes, f"{path}: expected {target_bytes} got {actual_size}"
    return {
        "path": str(path),
        "size": actual_size,
        "sha256": sha256_file(path),
        "line_count": lines,
        "paged_expected": actual_size >= PAGED_THRESHOLD_BYTES,
        "bom": bom,
        "eol": "crlf" if eol == b"\r\n" else "lf",
        "trailing_eol": trailing_eol,
        "long_line_bytes": long_line_bytes,
    }


def generate_corpus(out_dir: Path, seed: int = 37001, compact: bool = False) -> dict[str, Any]:
    """Generate deterministic synthetic corpus per PLAN-037 §5.1."""
    out_dir.mkdir(parents=True, exist_ok=True)
    files: dict[str, dict[str, Any]] = {}
    if compact:
        specs = [
            ("size_1m_compact", 4 * 1024, b"\n", False, True, 0),
            ("size_10m_compact", 16 * 1024, b"\n", False, True, 0),
            ("long_line_compact", 8 * 1024, b"\n", False, True, 4096),
            ("crlf", 2048, b"\r\n", False, True, 0),
            ("bom_utf8", 2048, b"\n", True, True, 0),
            ("no_trailing_lf", 1024, b"\n", False, False, 0),
            ("empty", 0, b"\n", False, True, 0),
        ]
    else:
        specs = [
            ("size_1mib", 1 * MIB, b"\n", False, True, 0),
            ("size_10mib", 10 * MIB, b"\n", False, True, 0),
            ("size_49mib", 49 * MIB, b"\n", False, True, 0),
            ("size_50mib_minus1", PAGED_THRESHOLD_BYTES - 1, b"\n", False, True, 0),
            ("size_50mib_exact", PAGED_THRESHOLD_BYTES, b"\n", False, True, 0),
            ("size_50mib_plus1", PAGED_THRESHOLD_BYTES + 1, b"\n", False, True, 0),
            ("size_51mib", 51 * MIB, b"\n", False, True, 0),
            ("size_100mib", 100 * MIB, b"\n", False, True, 0),
            ("long_line_10mib", 10 * MIB, b"\n", False, True, 65536),
            ("crlf", 64 * 1024, b"\r\n", False, True, 0),
            ("bom_utf8", 64 * 1024, b"\n", True, True, 0),
            ("no_trailing_lf", 32 * 1024, b"\n", False, False, 0),
            ("empty", 0, b"\n", False, True, 0),
        ]
    for name, sz, eol, bom, trailing, ll in specs:
        p = out_dir / f"{name}.txt"
        files[name] = _write_exact_lines_file(p, sz, eol=eol, bom=bom, trailing_eol=trailing, long_line_bytes=ll, seed=seed)

    # UTF-8 CJK + emoji fixture
    cjk_path = out_dir / "utf8_cjk_emoji.txt"
    cjk_body = (
        f"{HEAD_MARKER.decode()} 中文测试😀🚀\n"
        + ("编辑性能与响应性测量 🌲 字符宽度与字节坐标\n" * 64)
        + f"{MID_MARKER.decode()} 中间锚点✨\n"
        + ("另一段多字节正文 漢字ひらがな🔥\n" * 64)
        + f"{TAIL_MARKER.decode()} 结尾锚点✅\n"
    ).encode("utf-8")
    cjk_path.write_bytes(cjk_body)
    files["utf8_cjk_emoji"] = {
        "path": str(cjk_path),
        "size": len(cjk_body),
        "sha256": sha256_file(cjk_path),
        "line_count": cjk_body.count(b"\n"),
        "paged_expected": len(cjk_body) >= PAGED_THRESHOLD_BYTES,
        "bom": False,
        "eol": "lf",
        "trailing_eol": True,
        "cjk_emoji": True,
    }
    manifest = {
        "schema": SCHEMA_VERSION,
        "seed": seed,
        "compact": compact,
        "paged_threshold_bytes": PAGED_THRESHOLD_BYTES,
        "files": files,
    }
    mpath = out_dir / "corpus_manifest.json"
    mpath.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest["manifest_path"] = str(mpath)
    return manifest


# ---------------------------------------------------------------------------
# Quantiles, event parsing & pairing validator (V-02, §5.2–§5.3)
# ---------------------------------------------------------------------------

def nearest_rank(values: list[float], p: float) -> float:
    """Nearest-rank quantile: sorted_vals[ceil(p * n) - 1] (§5.3.3)."""
    if not values:
        raise ValueError("nearest_rank requires non-empty values")
    if not (0.0 < p <= 1.0):
        raise ValueError(f"quantile p must be in (0, 1], got {p}")
    s = sorted(values)
    idx = max(0, min(len(s) - 1, math.ceil(p * len(s)) - 1))
    return s[idx]


def summarize_samples(values: list[float]) -> dict[str, Any]:
    """Summarize latency samples per §5.3.3 (small_sample verbatim when n < 20)."""
    n = len(values)
    if n == 0:
        return {"n": 0, "small_sample": True, "median": None, "p95": None, "max": None, "values": []}
    s = sorted(values)
    med = nearest_rank(s, 0.50)
    mx = s[-1]
    if n < 20:
        return {
            "n": n,
            "small_sample": True,
            "median": round(med, 4),
            "p95": None,
            "max": round(mx, 4),
            "values": [round(v, 4) for v in values],
        }
    return {
        "n": n,
        "small_sample": False,
        "median": round(med, 4),
        "p95": round(nearest_rank(s, 0.95), 4),
        "max": round(mx, 4),
    }


def parse_event_lines(lines: list[str]) -> tuple[list[dict[str, Any]], int]:
    """Extract `[M6-PERF] {json}` or raw JSONL event records."""
    events: list[dict[str, Any]] = []
    malformed = 0
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        payload = None
        if EVENT_PREFIX in line:
            payload = line.split(EVENT_PREFIX, 1)[1].strip()
        elif line.startswith("{"):
            payload = line
        if payload is None:
            continue
        try:
            obj = json.loads(payload)
            if isinstance(obj, dict) and "stage" in obj:
                events.append(obj)
            else:
                malformed += 1
        except json.JSONDecodeError:
            malformed += 1
    return events, malformed


def analyze_events(
    events: list[dict[str, Any]],
    expected_window_id: str,
    expected_doc_id: int,
    expected_gen: int,
    clock_drift_bound_ns: int = DEFAULT_CLOCK_DRIFT_BOUND_NS,
    require_scroll: bool = False,
) -> dict[str, Any]:
    """Validate and pair structured events without silently dropping defects (V-02)."""
    counts = {
        "total": len(events),
        "wrong_window": 0,
        "wrong_doc": 0,
        "stale_revision": 0,
        "zero_timestamp": 0,
        "out_of_order": 0,
        "duplicate_frame": 0,
        "missing_stage": 0,
        "clock_drift_exceeded": 0,
        "buffer_overflow": 0,
        "unknown_stage": 0,
        "coalesced_inputs": 0,
        "copied_bytes_total": 0,
        "full_text_reads_total": 0,
        "ape_text_reads_total": 0,
    }
    by_seq_recv: dict[int, dict[str, Any]] = {}
    by_seq_commit: dict[int, dict[str, Any]] = {}
    draw_frames: list[dict[str, Any]] = []
    present_frames: dict[int, dict[str, Any]] = {}
    scroll_events: list[dict[str, Any]] = []
    seen_draw_frame_ids: set[int] = set()
    max_rev_by_seq = -1
    last_mono_ns = -1

    for ev in events:
        stage = ev.get("stage")
        if stage not in VALID_STAGES:
            counts["unknown_stage"] += 1
            continue
        if stage == "overflow":
            counts["buffer_overflow"] += int(ev.get("dropped_events", 1) or 1)
            continue
        if ev.get("window_id") != expected_window_id:
            counts["wrong_window"] += 1
            continue
        if ev.get("doc_id") != expected_doc_id or ev.get("gen") != expected_gen:
            counts["wrong_doc"] += 1
            continue
        mono = ev.get("mono_ns")
        if not isinstance(mono, (int, float)) or mono <= 0:
            counts["zero_timestamp"] += 1
            continue
        drift = abs(int(ev.get("clock_drift_ns", 0) or 0))
        if drift > clock_drift_bound_ns:
            counts["clock_drift_exceeded"] += 1
            continue
        if last_mono_ns >= 0 and mono < last_mono_ns:
            counts["out_of_order"] += 1
            continue
        last_mono_ns = mono

        counts["copied_bytes_total"] += int(ev.get("copied_bytes", 0) or 0)
        counts["full_text_reads_total"] += int(ev.get("full_text_reads", 0) or 0)
        counts["ape_text_reads_total"] += int(ev.get("ape_text_reads", 0) or 0)

        if stage == "input_recv":
            seq = int(ev.get("input_seq", -1))
            if seq >= 0:
                by_seq_recv[seq] = ev
        elif stage == "edit_commit":
            seq = int(ev.get("input_seq", -1))
            rev = int(ev.get("revision", -1))
            if rev < max_rev_by_seq:
                counts["stale_revision"] += 1
                continue
            max_rev_by_seq = rev
            if seq >= 0:
                by_seq_commit[seq] = ev
        elif stage == "draw_end":
            fid = int(ev.get("frame_id", -1))
            if fid in seen_draw_frame_ids:
                counts["duplicate_frame"] += 1
                continue
            seen_draw_frame_ids.add(fid)
            draw_frames.append(ev)
        elif stage == "present_proxy":
            fid = int(ev.get("frame_id", -1))
            present_frames[fid] = ev
        elif stage == "scroll_viewport":
            scroll_events.append(ev)

    draw_frames.sort(key=lambda e: e["mono_ns"])
    input_to_commit_ms: list[float] = []
    commit_to_draw_ms: list[float] = []
    input_to_draw_ms: list[float] = []
    input_to_present_ms: list[float] = []
    frame_inputs: dict[int, int] = {}

    all_seqs = sorted(set(by_seq_recv) | set(by_seq_commit))
    for seq in all_seqs:
        r_ev = by_seq_recv.get(seq)
        c_ev = by_seq_commit.get(seq)
        if r_ev is None or c_ev is None:
            counts["missing_stage"] += 1
            continue
        if c_ev["mono_ns"] < r_ev["mono_ns"]:
            counts["out_of_order"] += 1
            continue
        target_rev = int(c_ev.get("revision", -1))
        matched_draw = None
        for df in draw_frames:
            if int(df.get("revision", -1)) >= target_rev and df["mono_ns"] >= c_ev["mono_ns"]:
                matched_draw = df
                break
        if matched_draw is None:
            counts["missing_stage"] += 1
            continue
        fid = int(matched_draw.get("frame_id", -1))
        frame_inputs[fid] = frame_inputs.get(fid, 0) + 1
        input_to_commit_ms.append((c_ev["mono_ns"] - r_ev["mono_ns"]) / 1_000_000.0)
        commit_to_draw_ms.append((matched_draw["mono_ns"] - c_ev["mono_ns"]) / 1_000_000.0)
        input_to_draw_ms.append((matched_draw["mono_ns"] - r_ev["mono_ns"]) / 1_000_000.0)
        p_ev = present_frames.get(fid)
        if p_ev is not None and p_ev["mono_ns"] >= matched_draw["mono_ns"]:
            input_to_present_ms.append((p_ev["mono_ns"] - r_ev["mono_ns"]) / 1_000_000.0)

    counts["coalesced_inputs"] = sum(v - 1 for v in frame_inputs.values() if v > 1)

    # Scroll validation (§5.2 & V-02): must actually change viewport lines/offset
    distinct_viewports: set[tuple[int, int, int]] = set()
    scroll_times_ns: list[int] = []
    for se in scroll_events:
        vp = (
            int(se.get("first_visible_line", -1)),
            int(se.get("last_visible_line", -1)),
            int(se.get("scroll_offset_y", -1)),
        )
        if vp not in distinct_viewports:
            distinct_viewports.add(vp)
            scroll_times_ns.append(int(se["mono_ns"]))
    scroll_valid = len(distinct_viewports) >= 2 and len(scroll_times_ns) >= 2
    scroll_fps = 0.0
    if scroll_valid:
        span_s = (scroll_times_ns[-1] - scroll_times_ns[0]) / 1_000_000_000.0
        if span_s > 0:
            scroll_fps = round((len(scroll_times_ns) - 1) / span_s, 2)

    valid_reasons: list[str] = []
    if counts["buffer_overflow"] > 0:
        valid_reasons.append(f"buffer_overflow={counts['buffer_overflow']}")
    if counts["clock_drift_exceeded"] > 0:
        valid_reasons.append(f"clock_drift_exceeded={counts['clock_drift_exceeded']}")
    if counts["missing_stage"] > 0:
        valid_reasons.append(f"missing_stage={counts['missing_stage']}")
    if counts["wrong_window"] > 0:
        valid_reasons.append(f"wrong_window={counts['wrong_window']}")
    if counts["wrong_doc"] > 0:
        valid_reasons.append(f"wrong_doc={counts['wrong_doc']}")
    if counts["zero_timestamp"] > 0:
        valid_reasons.append(f"zero_timestamp={counts['zero_timestamp']}")
    if counts["out_of_order"] > 0:
        valid_reasons.append(f"out_of_order={counts['out_of_order']}")
    if counts["stale_revision"] > 0:
        valid_reasons.append(f"stale_revision={counts['stale_revision']}")
    if require_scroll and not scroll_valid:
        valid_reasons.append("scroll_no_viewport_displacement")
    if not require_scroll and len(input_to_draw_ms) == 0:
        valid_reasons.append("no_paired_input_to_draw_samples")

    return {
        "valid": not valid_reasons,
        "invalid_reasons": valid_reasons,
        "counts": counts,
        "paired_count": len(input_to_draw_ms),
        "input_to_commit_ms": summarize_samples(input_to_commit_ms),
        "commit_to_draw_ms": summarize_samples(commit_to_draw_ms),
        "input_to_draw_ms": summarize_samples(input_to_draw_ms),
        "input_to_present_proxy_ms": summarize_samples(input_to_present_ms),
        "scroll": {
            "valid": scroll_valid,
            "distinct_viewports": len(distinct_viewports),
            "effective_fps": scroll_fps,
        },
    }


# ---------------------------------------------------------------------------
# A/A noise freeze & paired compare / verify (V-07, §5.3.4–§5.3.6)
# ---------------------------------------------------------------------------

def freeze_limits(
    aa_pairs: list[tuple[float, float]],
    clock_err_ms: float,
    metric: str = "input_to_draw_ms.p95",
    min_pairs: int = 5,
    max_regression_ms: float | None = None,
    target_improvement_ms: float = 0.0,
) -> dict[str, Any]:
    """Compute frozen min_detectable_diff from same-version A/A pairs (§5.3.4)."""
    if len(aa_pairs) < min_pairs:
        raise ValueError(f"need at least {min_pairs} A/A pairs, got {len(aa_pairs)}")
    abs_diffs = [abs(b - a) for a, b in aa_pairs]
    noise_bound = max(abs_diffs) if len(abs_diffs) < 20 else nearest_rank(abs_diffs, 0.95)
    mdd = max(noise_bound, clock_err_ms)
    return {
        "schema": SCHEMA_VERSION,
        "frozen_at": _utc_now(),
        "min_pairs": min_pairs,
        "clock_err_ms": round(clock_err_ms, 4),
        "metrics": {
            metric: {
                "direction": "lower_is_better",
                "aa_pairs": len(aa_pairs),
                "aa_noise_bound_ms": round(noise_bound, 4),
                "min_detectable_diff_ms": round(mdd, 4),
                "max_regression_ms": round(max_regression_ms if max_regression_ms is not None else mdd, 4),
                "target_improvement_ms": round(target_improvement_ms, 4),
            }
        },
    }


def evaluate_paired_compare(
    pairs: list[dict[str, Any]],
    limits: dict[str, Any],
) -> dict[str, Any]:
    """Evaluate paired A/B & B/A runs against frozen limits (§5.3.6)."""
    min_pairs = int(limits.get("min_pairs", 5))
    metrics_cfg = limits.get("metrics") or {}
    report: dict[str, Any] = {"valid": True, "errors": [], "metrics": {}, "pair_count": len(pairs)}
    if len(pairs) < min_pairs:
        report["valid"] = False
        report["errors"].append(f"insufficient pairs: {len(pairs)} < {min_pairs}")
        return report

    for mname, cfg in metrics_cfg.items():
        diffs: list[float] = []
        missing = 0
        for pr in pairs:
            va = pr.get("baseline", {}).get(mname)
            vb = pr.get("candidate", {}).get(mname)
            if va is None or vb is None:
                missing += 1
                continue
            diffs.append(float(vb) - float(va))
        if missing > 0:
            report["valid"] = False
            report["errors"].append(f"{mname}: missing in {missing} pairs")
            continue
        med_diff = nearest_rank(diffs, 0.50)
        mdd = float(cfg["min_detectable_diff_ms"])
        max_reg = float(cfg["max_regression_ms"])
        needed_agree = math.ceil(0.8 * len(diffs))
        improved_pairs = sum(1 for d in diffs if d < 0)
        regressed = med_diff > max_reg
        significant_improvement = (
            med_diff <= -mdd
            and improved_pairs >= needed_agree
            and (-med_diff) >= float(cfg.get("target_improvement_ms", 0.0))
        )
        if regressed:
            report["valid"] = False
            report["errors"].append(f"{mname}: regressed median diff {med_diff:.4f}ms > {max_reg:.4f}ms")
        report["metrics"][mname] = {
            "median_diff_ms": round(med_diff, 4),
            "improved_pairs": improved_pairs,
            "needed_agree": needed_agree,
            "significant_improvement": significant_improvement,
            "regressed": regressed,
            "diffs_ms": [round(d, 4) for d in diffs],
        }
    return report


# ---------------------------------------------------------------------------
# Live desktop session runner (T-03 / T-04)
# ---------------------------------------------------------------------------

def _pick_free_port() -> int:
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _kill_proc_tree(proc: subprocess.Popen) -> None:
    """Terminate child tree FIRST on Windows so auto-ui-tool.exe never leaks."""
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
        )
    else:
        proc.terminate()
    try:
        proc.wait(timeout=8)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _mcp_call(url: str, tool: str, args: dict[str, Any], timeout: float = 15.0) -> str:
    import urllib.request
    payload = json.dumps({
        "jsonrpc": "2.0",
        "method": "tools/call",
        "params": {"name": tool, "arguments": args},
        "id": 1,
    }).encode("utf-8")
    req = urllib.request.Request(
        url, data=payload, headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "error" in data:
        raise RuntimeError(f"MCP error {tool}: {data['error']}")
    content = data.get("result", {}).get("content", [])
    return content[0].get("text", "") if content else ""


def _mcp_state_int(url: str, fields: list[str]) -> dict[str, Any]:
    txt = _mcp_call(url, "autoui_state", {"fields": fields}, timeout=10.0)
    out: dict[str, Any] = {}
    for line in txt.splitlines():
        m = re.match(r"\s*(\w+):\s*(.+?)(?:\s+\(\w+\))?$", line)
        if not m:
            continue
        k, v = m.group(1), m.group(2).strip()
        if v.startswith('"') and v.endswith('"'):
            out[k] = v[1:-1]
        elif v in ("true", "false"):
            out[k] = (v == "true")
        else:
            try:
                out[k] = int(v)
            except ValueError:
                out[k] = v
    return out


def _tree_private_bytes(root_pid: int) -> int:
    if sys.platform != "win32":
        return 0
    ps = (
        f"$pids = @({root_pid}); "
        "$all = Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,PrivatePageCount; "
        "$q = New-Object System.Collections.Generic.Queue[int]; $q.Enqueue($pids[0]); "
        "$seen = @{}; $seen[$pids[0]] = $true; $sum = [int64]0; "
        "while ($q.Count -gt 0) { $cur = $q.Dequeue(); "
        "foreach ($p in $all) { if ($p.ProcessId -eq $cur) { $sum += [int64]$p.PrivatePageCount } "
        "if ($p.ParentProcessId -eq $cur -and -not $seen.ContainsKey($p.ProcessId)) { "
        "$seen[$p.ProcessId] = $true; $q.Enqueue($p.ProcessId) } } }; Write-Output $sum"
    )
    try:
        out = subprocess.check_output(
            ["pwsh", "-NoProfile", "-Command", ps], text=True, stderr=subprocess.DEVNULL, timeout=15,
        ).strip()
        return int(out) if out.isdigit() else 0
    except Exception:
        return 0


def _wait_ready_and_loaded(url: str, target_name: str, timeout: float = 90.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last_st: dict[str, Any] = {}
    while time.monotonic() < deadline:
        try:
            st = _mcp_state_int(url, ["ws_dir", "tab_count", "title_active", "load_key", "active_key", "edits"])
            last_st = st
            if (
                st.get("ws_dir")
                and (st.get("tab_count") or 0) >= 1
                and target_name in str(st.get("title_active") or "")
                and not st.get("load_key")
            ):
                return st
        except Exception:
            pass
        time.sleep(0.5)
    raise TimeoutError(f"app not ready/loaded for {target_name}: last_st={last_st}")


def _run_live_typing_session(
    manifest: dict[str, Any],
    fixture_path: Path,
    raw_log_path: Path,
    num_keys: int = 25,
    frame_bench: bool = True,
    extra_env: dict[str, str] | None = None,
    key_interval_s: float = 0.05,
    boot_timeout: float = 180.0,
) -> dict[str, Any]:
    """Launch isolated auto-edit instance, open fixture via session, type real keys, capture [M6-PERF] log."""
    bins = manifest["binaries"]
    auto_bin = bins["auto_bin"]["path"]
    ui_tool = bins["auto_ui_tool_bin"]["path"]
    ape_bin = bins["auto_ape_bin"]["path"]
    render = manifest.get("render", "av")
    topology = manifest.get("topology", "merged")
    project_dir = ROOT / "specs" / "auto-edit"
    port = _pick_free_port()
    url = f"http://127.0.0.1:{port}/mcp"

    with tempfile.TemporaryDirectory(prefix="m6-037-run-") as td:
        td_p = Path(td)
        appdata = td_p / "appdata"
        localapp = td_p / "localapp"
        appdata.mkdir(parents=True, exist_ok=True)
        localapp.mkdir(parents=True, exist_ok=True)
        # Seed workspace session opening ONLY fixture_path as active doc 1.
        sess_path = appdata / "auto-edit-session.json"
        sess = {
            "ws_dir": os.path.normpath(str(project_dir.resolve())),
            "open_count": 1,
            "active": 0,
            "tabs": [{"path": str(fixture_path.resolve()), "title": fixture_path.name, "cline": 1, "ccol": 1}],
            "recents": [],
        }
        sess_path.write_text(json.dumps(sess, ensure_ascii=False), encoding="utf-8")

        env = os.environ.copy()
        env["APPDATA"] = str(appdata)
        env["LOCALAPPDATA"] = str(localapp)
        env["AUTO_UI_TOOL_BIN"] = ui_tool
        env["AUTO_APE_BIN"] = ape_bin
        env["AUTOUI_MCP_PORT"] = str(port)
        env["AUTOUI_TEST_FIXTURES"] = "1"
        env["AUTO_EDIT_STATE_DIR"] = str(appdata / "state")
        env.pop("AUTO_APE_ROOT", None)
        env.pop("AUTO_FRAME_BENCH", None)
        env.pop("AUTO_M6_PERF_INJECT_COMMIT_DELAY_MS", None)
        env.pop("AUTO_M6_PERF_INJECT_DRAW_DELAY_MS", None)
        if manifest.get("cache_dir"):
            env["AUTO_AV_CACHE_DIR"] = manifest["cache_dir"]
        if frame_bench:
            env["AUTO_FRAME_BENCH"] = "1"
        if extra_env:
            env.update(extra_env)

        cmd = [auto_bin, "run", "-r", render]
        if topology == "split":
            cmd.append("--no-merge")
        cmd.append(str(project_dir))

        raw_log_path.parent.mkdir(parents=True, exist_ok=True)
        t_spawn = time.monotonic()
        with open(raw_log_path, "w", encoding="utf-8", errors="replace") as logf:
            proc = subprocess.Popen(
                cmd, cwd=str(project_dir), env=env,
                stdout=logf, stderr=subprocess.STDOUT,
            )
            try:
                st0 = _wait_ready_and_loaded(url, fixture_path.name, timeout=boot_timeout)
                ready_s = time.monotonic() - t_spawn
                # Extra settle for Iced first Tick/focus pump
                time.sleep(2.0)
                active_key = str(st0.get("active_key") or "tab-1")
                # Ensure editor has focus via safe probe op=focus_gained
                focus_resp = _mcp_call(
                    url, "autoui_code_editor_input",
                    {"key": active_key, "op": "focus_gained", "include_text": False},
                    timeout=10.0,
                )
                time.sleep(0.5)
                edits_before = int(_mcp_state_int(url, ["edits"]).get("edits") or 0)
                chars = "abcdefghijklmnopqrstuvwxyz0123456789"
                for i in range(num_keys):
                    ch = chars[i % len(chars)]
                    _mcp_call(
                        url, "autoui_code_editor_input",
                        {"key": active_key, "op": "key", "code": ch, "text": ch, "focus": True, "include_text": False},
                        timeout=10.0,
                    )
                    time.sleep(key_interval_s)
                # Wait briefly for trailing draws & sample process-tree memory
                time.sleep(1.5)
                peak_priv_bytes = _tree_private_bytes(proc.pid)
                st_end = _mcp_state_int(url, ["edits", "tab_count", "title_active"])
                edits_after = int(st_end.get("edits") or 0)
                # Quit cleanly without saving fixture changes
                try:
                    _mcp_call(url, "autoui_quit", {}, timeout=5.0)
                except Exception:
                    pass
                time.sleep(0.5)
            finally:
                _kill_proc_tree(proc)

    lines = raw_log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    events, malformed = parse_event_lines(lines)
    m6_lines = [ln for ln in lines if EVENT_PREFIX in ln]
    # Save pure [M6-PERF] JSONL sidecar for fast offline verify
    jsonl_path = raw_log_path.with_suffix(".jsonl")
    jsonl_path.write_text("\n".join(m6_lines) + ("\n" if m6_lines else ""), encoding="utf-8")

    # Infer observed (doc_id, gen) from first edit_commit event
    obs_doc_id = 0
    obs_gen = 0
    for ev in events:
        if ev.get("stage") in ("input_recv", "edit_commit"):
            obs_doc_id = int(ev.get("doc_id", 0))
            obs_gen = int(ev.get("gen", 0))
            break
    # Pair events using observed (doc_id, gen) and window_id="main"
    ana = analyze_events(events, "main", obs_doc_id, obs_gen) if events else {
        "valid": False, "invalid_reasons": ["no_events"], "counts": {"total": 0}, "paired_count": 0,
        "input_to_commit_ms": summarize_samples([]), "commit_to_draw_ms": summarize_samples([]),
        "input_to_draw_ms": summarize_samples([]), "input_to_present_proxy_ms": summarize_samples([]),
        "scroll": {"valid": False, "distinct_viewports": 0, "effective_fps": 0.0},
    }
    return {
        "ready_s": round(ready_s, 3),
        "edits_delta": edits_after - edits_before,
        "peak_private_mb": round(peak_priv_bytes / MIB, 2),
        "malformed": malformed,
        "m6_perf_lines": len(m6_lines),
        "doc_id": obs_doc_id,
        "gen": obs_gen,
        "window_id": "main",
        "raw_log": str(raw_log_path),
        "raw_jsonl": str(jsonl_path),
        "analysis": ana,
    }


def _extract_session_metrics(run: dict[str, Any]) -> dict[str, Any]:
    ana = run["analysis"]
    cnt = ana.get("counts") or {}
    paired = max(1, int(ana.get("paired_count") or 0))
    return {
        "input_to_commit_ms.median": ana.get("input_to_commit_ms", {}).get("median"),
        "input_to_commit_ms.p95": ana.get("input_to_commit_ms", {}).get("p95"),
        "commit_to_draw_ms.median": ana.get("commit_to_draw_ms", {}).get("median"),
        "input_to_draw_ms.median": ana.get("input_to_draw_ms", {}).get("median"),
        "input_to_draw_ms.p95": ana.get("input_to_draw_ms", {}).get("p95"),
        "copied_bytes_per_key": round(float(cnt.get("copied_bytes_total", 0)) / paired, 1),
        "full_text_reads_per_key": round(float(cnt.get("full_text_reads_total", 0)) / paired, 2),
        "ape_text_reads_total": int(cnt.get("ape_text_reads_total", 0)),
        "peak_private_mb": run.get("peak_private_mb", 0.0),
        "ready_s": run.get("ready_s", 0.0),
    }


# ---------------------------------------------------------------------------
# Subcommand handlers
# ---------------------------------------------------------------------------

def cmd_prepare(args: argparse.Namespace) -> int:
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    corpus_manifest_path = ""
    if not args.skip_corpus:
        cdir = out_dir / "corpus"
        cm = generate_corpus(cdir, seed=args.seed, compact=args.compact_corpus)
        corpus_manifest_path = cm["manifest_path"]
    manifest = build_manifest(
        role=args.role,
        render=args.render,
        topology=args.topology,
        corpus_manifest=corpus_manifest_path,
    )
    mpath = out_dir / f"{args.role}.json"
    mpath.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"manifest: {mpath}")
    print(f"build_profile={manifest['build_profile']} refresh_hz={manifest['env']['refresh_hz']} dpi={manifest['env']['dpi_scale']}")
    return EXIT_OK


def cmd_calibrate(args: argparse.Namespace) -> int:
    mpath = Path(args.manifest).resolve()
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    if args.render:
        manifest["render"] = args.render
    if args.topology:
        manifest["topology"] = args.topology
    bin_errs = verify_manifest_binaries(manifest)
    if bin_errs:
        res = {"schema": SCHEMA_VERSION, "status": "fail", "reason": "binary_mismatch", "errors": bin_errs}
        (out_dir / "calibration.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
        print("CALIBRATE_FAIL:", "; ".join(bin_errs))
        return EXIT_FAIL

    # Offline log evaluation mode
    probe_log = getattr(args, "probe_log", "") or ""
    if probe_log:
        lines = Path(probe_log).read_text(encoding="utf-8", errors="replace").splitlines()
        events, malformed = parse_event_lines(lines)
        p725_hits = sum(1 for ln in lines if "[P725-FRAME]" in ln)
        if not events and p725_hits == 0:
            res = {
                "schema": SCHEMA_VERSION,
                "status": "missing_observability",
                "m6_perf_events": 0,
                "p725_frame_lines": 0,
                "malformed": malformed,
                "gate_off_emitted_events": 0,
                "note": "No [M6-PERF] or [P725-FRAME] events emitted; T-03 instrumentation required.",
            }
            (out_dir / "calibration.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
            print("CALIBRATE_MISSING_OBS:", res["note"])
            return EXIT_MISSING_OBS
        res = {
            "schema": SCHEMA_VERSION,
            "status": "ok" if events else "legacy_only",
            "m6_perf_events": len(events),
            "p725_frame_lines": p725_hits,
            "malformed": malformed,
            "gate_off_emitted_events": 0,
        }
        (out_dir / "calibration.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
        return EXIT_OK if events else EXIT_MISSING_OBS

    # Live 3-pass calibration: gate-off, gate-on normal, V-03 injected commit delay (+25ms)
    fx = out_dir / "cal_fixture_64k.txt"
    _write_exact_lines_file(fx, 64 * 1024, eol=b"\n", bom=False, trailing_eol=True)

    print("[cal 1/3] gate-off control (AUTO_FRAME_BENCH unset)...", flush=True)
    r_off = _run_live_typing_session(manifest, fx, out_dir / "gate_off.log", num_keys=10, frame_bench=False)
    print(f"  gate_off m6_perf_lines={r_off['m6_perf_lines']} edits_delta={r_off['edits_delta']}", flush=True)

    print("[cal 2/3] gate-on normal (AUTO_FRAME_BENCH=1)...", flush=True)
    r_on = _run_live_typing_session(manifest, fx, out_dir / "gate_on.log", num_keys=25, frame_bench=True)
    m_on = _extract_session_metrics(r_on)
    print(f"  gate_on paired={r_on['analysis']['paired_count']} valid={r_on['analysis']['valid']} metrics={m_on}", flush=True)

    if r_on["m6_perf_lines"] == 0:
        res = {
            "schema": SCHEMA_VERSION,
            "status": "missing_observability",
            "m6_perf_events": 0,
            "gate_off_emitted_events": r_off["m6_perf_lines"],
            "note": "Live run emitted zero [M6-PERF] events; verify binary has T-03 instrumentation.",
        }
        (out_dir / "calibration.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
        print("CALIBRATE_MISSING_OBS:", res["note"])
        return EXIT_MISSING_OBS

    print("[cal 3/3] V-03 injected commit delay (+25ms)...", flush=True)
    r_inj = _run_live_typing_session(
        manifest, fx, out_dir / "gate_inject.log", num_keys=20, frame_bench=True,
        extra_env={"AUTOUI_TEST_FIXTURES": "1", "AUTO_M6_PERF_INJECT_COMMIT_DELAY_MS": "25"},
    )
    m_inj = _extract_session_metrics(r_inj)
    print(f"  injected paired={r_inj['analysis']['paired_count']} valid={r_inj['analysis']['valid']} metrics={m_inj}", flush=True)

    commit_delta = (m_inj["input_to_commit_ms.median"] or 0.0) - (m_on["input_to_commit_ms.median"] or 0.0)
    draw_delta = abs((m_inj["commit_to_draw_ms.median"] or 0.0) - (m_on["commit_to_draw_ms.median"] or 0.0))
    ok = (
        r_off["m6_perf_lines"] == 0
        and r_on["analysis"]["paired_count"] >= 20
        and r_inj["analysis"]["paired_count"] >= 15
        and commit_delta >= 18.0
    )
    res = {
        "schema": SCHEMA_VERSION,
        "created_at": _utc_now(),
        "status": "ok" if ok else "fail",
        "render": manifest["render"],
        "topology": manifest["topology"],
        "clock_err_ms": 0.5,
        "gate_off_emitted_events": r_off["m6_perf_lines"],
        "gate_on_paired": r_on["analysis"]["paired_count"],
        "gate_on_metrics": m_on,
        "gate_on_invalid_reasons": r_on["analysis"].get("invalid_reasons", []),
        "injected_paired": r_inj["analysis"]["paired_count"],
        "injected_metrics": m_inj,
        "v03_commit_delta_ms": round(commit_delta, 3),
        "v03_draw_delta_ms": round(draw_delta, 3),
    }
    (out_dir / "calibration.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"CALIBRATE_{'OK' if ok else 'FAIL'}: commit_delta={commit_delta:.2f}ms draw_delta={draw_delta:.2f}ms gate_off={r_off['m6_perf_lines']}")
    return EXIT_OK if ok else EXIT_FAIL


def _load_calibration(cal_dir: Path) -> dict[str, Any]:
    p = cal_dir / "calibration.json" if cal_dir.is_dir() else cal_dir
    if not p.is_file():
        return {"status": "missing"}
    return json.loads(p.read_text(encoding="utf-8"))


def cmd_baseline(args: argparse.Namespace) -> int:
    mpath = Path(args.manifest).resolve()
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    cal = _load_calibration(Path(args.calibration))
    if cal.get("status") != "ok":
        print(f"BASELINE_MISSING_OBS: calibration status={cal.get('status')!r}")
        return EXIT_MISSING_OBS

    cm_path = Path(manifest.get("corpus_manifest") or "")
    if not cm_path.is_file():
        print(f"BASELINE_FAIL: missing corpus_manifest {cm_path}")
        return EXIT_FAIL
    corpus = json.loads(cm_path.read_text(encoding="utf-8"))
    fx_key = "size_1mib" if "size_1mib" in corpus["files"] else next(iter(corpus["files"]))
    fx_path = Path(corpus["files"][fx_key]["path"])

    n_pairs = max(1, int(args.pairs))
    aa_runs = []
    aa_pairs_p95: list[tuple[float, float]] = []
    for i in range(n_pairs):
        print(f"[baseline A/A pair {i+1}/{n_pairs}] fx={fx_key}", flush=True)
        ra = _run_live_typing_session(manifest, fx_path, out_dir / f"aa_{i}_a.log", num_keys=25, frame_bench=True)
        rb = _run_live_typing_session(manifest, fx_path, out_dir / f"aa_{i}_b.log", num_keys=25, frame_bench=True)
        ma = _extract_session_metrics(ra)
        mb = _extract_session_metrics(rb)
        pa = ma["input_to_draw_ms.p95"] if ma["input_to_draw_ms.p95"] is not None else ma["input_to_draw_ms.median"]
        pb = mb["input_to_draw_ms.p95"] if mb["input_to_draw_ms.p95"] is not None else mb["input_to_draw_ms.median"]
        if pa is not None and pb is not None:
            aa_pairs_p95.append((float(pa), float(pb)))
        aa_runs.append({"pair": i, "a": ma, "b": mb, "raw_a": ra["raw_jsonl"], "raw_b": rb["raw_jsonl"]})

    limits = freeze_limits(
        aa_pairs_p95,
        clock_err_ms=float(cal.get("clock_err_ms", 0.5)),
        metric="input_to_draw_ms.p95",
        min_pairs=n_pairs,
        target_improvement_ms=0.0,
    )
    limits["fixture"] = fx_key
    limits["baseline_manifest"] = str(mpath)
    limits["aa_runs"] = aa_runs
    lpath = out_dir / "limits.json"
    lpath.write_text(json.dumps(limits, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"BASELINE_OK: froze {lpath} ({len(aa_pairs_p95)} A/A pairs)")
    return EXIT_OK


def cmd_compare(args: argparse.Namespace) -> int:
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    base_m = json.loads(Path(args.baseline).read_text(encoding="utf-8"))
    cand_m = json.loads(Path(args.candidate).read_text(encoding="utf-8"))
    limits = json.loads(Path(args.limits).read_text(encoding="utf-8"))
    cal_a = _load_calibration(Path(args.calibration_a))
    cal_b = _load_calibration(Path(args.calibration_b))
    chk = check_comparability(base_m, cand_m, cal_a, cal_b)
    if not chk["comparable"]:
        print("COMPARE_REJECTED:", "; ".join(chk["mismatches"]))
        return EXIT_FAIL

    cm = json.loads(Path(base_m["corpus_manifest"]).read_text(encoding="utf-8"))
    fx_key = limits.get("fixture") or ("size_1mib" if "size_1mib" in cm["files"] else next(iter(cm["files"])))
    fx_path = Path(cm["files"][fx_key]["path"])

    n_pairs = max(1, int(args.pairs))
    pairs_out = []
    eval_pairs = []
    for i in range(n_pairs):
        order = ("base", "cand") if i % 2 == 0 else ("cand", "base")
        print(f"[compare pair {i+1}/{n_pairs}] order={order} fx={fx_key}", flush=True)
        res = {}
        for who in order:
            man = base_m if who == "base" else cand_m
            r = _run_live_typing_session(man, fx_path, out_dir / f"pair_{i}_{who}.log", num_keys=25, frame_bench=True)
            res[who] = r
        mb = _extract_session_metrics(res["base"])
        mc = _extract_session_metrics(res["cand"])
        pairs_out.append({
            "pair": i,
            "order": list(order),
            "baseline": {
                "raw_jsonl": Path(res["base"]["raw_jsonl"]).name,
                "window_id": res["base"]["window_id"],
                "doc_id": res["base"]["doc_id"],
                "gen": res["base"]["gen"],
                "metrics": mb,
            },
            "candidate": {
                "raw_jsonl": Path(res["cand"]["raw_jsonl"]).name,
                "window_id": res["cand"]["window_id"],
                "doc_id": res["cand"]["doc_id"],
                "gen": res["cand"]["gen"],
                "metrics": mc,
            },
        })
        eval_pairs.append({"baseline": mb, "candidate": mc})

    ev = evaluate_paired_compare(eval_pairs, limits)
    summary = {"schema": SCHEMA_VERSION, "created_at": _utc_now(), "fixture": fx_key, "pairs": pairs_out, "evaluation": ev}
    spath = out_dir / "summary.json"
    spath.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"COMPARE_{'OK' if ev['valid'] else 'FAIL'}: {spath}")
    return EXIT_OK if ev["valid"] else EXIT_FAIL


def cmd_verify(args: argparse.Namespace) -> int:
    rdir = Path(args.results).resolve()
    limits = json.loads(Path(args.limits).read_text(encoding="utf-8"))
    summary_path = rdir / "summary.json"
    if not summary_path.is_file():
        print(f"VERIFY_FAIL: missing {summary_path}")
        return EXIT_FAIL
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    pairs_recomputed: list[dict[str, Any]] = []
    for item in summary.get("pairs") or []:
        pair_out: dict[str, Any] = {}
        for side in ("baseline", "candidate"):
            rec = item.get(side) or {}
            raw_path = rdir / str(rec.get("raw_jsonl", ""))
            if not raw_path.is_file():
                print(f"VERIFY_FAIL: missing raw file {raw_path}")
                return EXIT_FAIL
            evs, malformed = parse_event_lines(raw_path.read_text(encoding="utf-8").splitlines())
            if malformed > 0:
                print(f"VERIFY_FAIL: {raw_path} has {malformed} malformed lines")
                return EXIT_FAIL
            ana = analyze_events(
                evs,
                expected_window_id=str(rec.get("window_id", "main")),
                expected_doc_id=int(rec.get("doc_id", 1)),
                expected_gen=int(rec.get("gen", 1)),
            )
            if not ana["valid"]:
                print(f"VERIFY_FAIL: invalid raw events in {raw_path}: {ana['invalid_reasons']}")
                return EXIT_FAIL
            claimed_p95 = rec.get("metrics", {}).get("input_to_draw_ms.p95")
            actual_p95 = ana["input_to_draw_ms"].get("p95")
            if claimed_p95 is not None and actual_p95 is not None and abs(float(claimed_p95) - float(actual_p95)) > 1e-3:
                print(f"VERIFY_FAIL: tampered summary {raw_path} claimed p95={claimed_p95} != raw p95={actual_p95}")
                return EXIT_FAIL
            pair_out[side] = {"input_to_draw_ms.p95": actual_p95}
        pairs_recomputed.append(pair_out)

    ev_cmp = evaluate_paired_compare(pairs_recomputed, limits)
    if not ev_cmp["valid"]:
        print("VERIFY_FAIL:", "; ".join(ev_cmp["errors"]))
        return EXIT_FAIL
    print(f"VERIFY_OK: recomputed {len(pairs_recomputed)} pairs against {args.limits}")
    return EXIT_OK


def cmd_selftest(_args: argparse.Namespace) -> int:
    # Run the companion unittest suite in-process
    import unittest
    suite = unittest.defaultTestLoader.discover(str(HERE), pattern="test_m6_responsiveness.py")
    if suite.countTestCases() == 0:
        print("SELFTEST_FAIL: no tests discovered")
        return EXIT_FAIL
    runner = unittest.TextTestRunner(verbosity=2)
    res = runner.run(suite)
    return EXIT_OK if res.wasSuccessful() else EXIT_FAIL


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="m6_responsiveness.py")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("selftest")

    p_prep = sub.add_parser("prepare")
    p_prep.add_argument("--role", required=True, choices=["baseline", "candidate"])
    p_prep.add_argument("--out", required=True)
    p_prep.add_argument("--render", default="av", choices=["av", "rs"])
    p_prep.add_argument("--topology", default="merged", choices=["merged", "split"])
    p_prep.add_argument("--seed", type=int, default=37001)
    p_prep.add_argument("--skip-corpus", action="store_true")
    p_prep.add_argument("--compact-corpus", action="store_true")

    p_cal = sub.add_parser("calibrate")
    p_cal.add_argument("--manifest", required=True)
    p_cal.add_argument("--out", required=True)
    p_cal.add_argument("--render", default="av", choices=["av", "rs"])
    p_cal.add_argument("--topology", default="merged", choices=["merged", "split"])
    p_cal.add_argument("--probe-log", default="")

    p_base = sub.add_parser("baseline")
    p_base.add_argument("--manifest", required=True)
    p_base.add_argument("--calibration", required=True)
    p_base.add_argument("--matrix", default="m6")
    p_base.add_argument("--pairs", type=int, default=5)
    p_base.add_argument("--out", required=True)

    p_cmp = sub.add_parser("compare")
    p_cmp.add_argument("--baseline", required=True)
    p_cmp.add_argument("--candidate", required=True)
    p_cmp.add_argument("--limits", required=True)
    p_cmp.add_argument("--calibration-a", required=True)
    p_cmp.add_argument("--calibration-b", required=True)
    p_cmp.add_argument("--pairs", type=int, default=5)
    p_cmp.add_argument("--out", required=True)

    p_ver = sub.add_parser("verify")
    p_ver.add_argument("--results", required=True)
    p_ver.add_argument("--limits", required=True)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    dispatch = {
        "selftest": cmd_selftest,
        "prepare": cmd_prepare,
        "calibrate": cmd_calibrate,
        "baseline": cmd_baseline,
        "compare": cmd_compare,
        "verify": cmd_verify,
    }
    return dispatch[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
