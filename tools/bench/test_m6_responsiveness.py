#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Offline unit tests & V-01/V-02 counterexamples for m6_responsiveness.py."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import m6_responsiveness as mr  # noqa: E402


def _make_manifest(tmp: Path, render="av", topology="merged", profile="debug", hz=60, dpi=1.0, iv="m6-036+"):
    bins = {}
    for name in ("auto_bin", "auto_ui_tool_bin", "auto_ape_bin"):
        p = tmp / f"{name}.exe"
        if not p.exists():
            p.write_bytes(f"stub-{name}".encode())
        bins[name] = {"path": str(p), "exists": True, "sha256": mr.sha256_file(p), "size": p.stat().st_size, "profile": profile}
    return {
        "schema": mr.SCHEMA_VERSION,
        "render": render,
        "topology": topology,
        "build_profile": profile,
        "interaction_version": iv,
        "cache_policy": "warm",
        "binaries": bins,
        "env": {"refresh_hz": hz, "dpi_scale": dpi},
    }


def _ev(stage: str, mono_ms: float, seq: int = 0, rev: int = 1, fid: int = 1, win: str = "main", doc: int = 1, gen: int = 1, **extra):
    d = {
        "stage": stage,
        "window_id": win,
        "doc_id": doc,
        "gen": gen,
        "input_seq": seq,
        "revision": rev,
        "frame_id": fid,
        "mono_ns": int(mono_ms * 1_000_000),
    }
    d.update(extra)
    return d


class M6ResponsivenessTests(unittest.TestCase):
    def test_v01_comparability_accepts_matching_and_rejects_every_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            base = _make_manifest(tmp)
            cand = _make_manifest(tmp)
            cal_ok = {"status": "ok", "gate_off_emitted_events": 0}
            self.assertTrue(mr.check_comparability(base, cand, cal_ok, cal_ok)["comparable"])

            cases = [
                ("render", _make_manifest(tmp, render="rs"), "render"),
                ("topology", _make_manifest(tmp, topology="split"), "topology"),
                ("profile", _make_manifest(tmp, profile="release"), "build_profile"),
                ("hz", _make_manifest(tmp, hz=120), "env.refresh_hz"),
                ("iv", _make_manifest(tmp, iv="m5-034"), "interaction_version"),
            ]
            for label, bad_cand, expected_field in cases:
                with self.subTest(label=label):
                    res = mr.check_comparability(base, bad_cand, cal_ok, cal_ok)
                    self.assertFalse(res["comparable"])
                    self.assertTrue(any(expected_field in m for m in res["mismatches"]), res["mismatches"])

            # Swapped binary hash on disk must be caught
            swapped = tmp / "auto_ui_tool_bin.exe"
            swapped.write_bytes(b"TAMPERED")
            res_hash = mr.check_comparability(base, cand, cal_ok, cal_ok)
            self.assertFalse(res_hash["comparable"])
            self.assertTrue(any("sha256" in m for m in res_hash["mismatches"]), res_hash["mismatches"])

            # Failed calibration or gate-off leak must be rejected
            res_cal = mr.check_comparability(_make_manifest(tmp), _make_manifest(tmp), {"status": "missing_observability", "gate_off_emitted_events": 0}, cal_ok)
            self.assertFalse(res_cal["comparable"])
            self.assertTrue(any("calibration_a.status" in m for m in res_cal["mismatches"]))

            res_leak = mr.check_comparability(_make_manifest(tmp), _make_manifest(tmp), {"status": "ok", "gate_off_emitted_events": 2}, cal_ok)
            self.assertFalse(res_leak["comparable"])
            self.assertTrue(any("gate_off_emitted_events" in m for m in res_leak["mismatches"]))

    def test_v02_hand_calculated_nearest_rank_quantiles_and_small_sample(self):
        vals = [float(x) for x in range(20, 0, -1)]  # 1..20 shuffled descending
        self.assertEqual(mr.nearest_rank(vals, 0.50), 10.0)
        self.assertEqual(mr.nearest_rank(vals, 0.95), 19.0)
        self.assertEqual(mr.nearest_rank(vals, 1.00), 20.0)
        s20 = mr.summarize_samples(vals)
        self.assertFalse(s20["small_sample"])
        self.assertEqual(s20["median"], 10.0)
        self.assertEqual(s20["p95"], 19.0)
        self.assertEqual(s20["max"], 20.0)

        s5 = mr.summarize_samples([4.0, 2.0, 9.0, 1.0, 5.0])
        self.assertTrue(s5["small_sample"])
        self.assertIsNone(s5["p95"])
        self.assertEqual(s5["median"], 4.0)
        self.assertEqual(s5["max"], 9.0)
        self.assertEqual(s5["values"], [4.0, 2.0, 9.0, 1.0, 5.0])

    def test_v02_coalesced_frames_and_duplicate_frames(self):
        evs = [
            _ev("input_recv", 10.0, seq=1, rev=0),
            _ev("edit_commit", 12.0, seq=1, rev=1),
            _ev("input_recv", 14.0, seq=2, rev=1),
            _ev("edit_commit", 15.0, seq=2, rev=2),
            _ev("draw_end", 20.0, rev=2, fid=10),
            _ev("draw_end", 21.0, rev=2, fid=10),  # duplicate frame_id=10
            _ev("present_proxy", 22.0, rev=2, fid=10),
        ]
        ana = mr.analyze_events(evs, "main", 1, 1)
        self.assertTrue(ana["valid"], ana["invalid_reasons"])
        self.assertEqual(ana["paired_count"], 2)
        self.assertEqual(ana["counts"]["coalesced_inputs"], 1)
        self.assertEqual(ana["counts"]["duplicate_frame"], 1)
        self.assertEqual(ana["input_to_draw_ms"]["values"], [10.0, 6.0])
        self.assertEqual(ana["input_to_present_proxy_ms"]["values"], [12.0, 8.0])

    def test_v02_rejects_wrong_window_stale_revision_zero_time_out_of_order(self):
        evs = [
            _ev("input_recv", 10.0, seq=1, rev=0),
            _ev("input_recv", 11.0, seq=2, rev=0, win="other"),
            _ev("edit_commit", 0.0, seq=1, rev=1),
            _ev("edit_commit", 12.0, seq=1, rev=5),
            _ev("edit_commit", 13.0, seq=2, rev=3),  # stale revision < 5
            _ev("draw_end", 11.5, rev=5, fid=2),  # out of order mono < 13.0
        ]
        ana = mr.analyze_events(evs, "main", 1, 1)
        self.assertFalse(ana["valid"])
        self.assertEqual(ana["counts"]["wrong_window"], 1)
        self.assertEqual(ana["counts"]["zero_timestamp"], 1)
        self.assertEqual(ana["counts"]["stale_revision"], 1)
        self.assertEqual(ana["counts"]["out_of_order"], 1)

    def test_v02_rejects_missing_records_clock_drift_and_buffer_overflow(self):
        evs = [
            _ev("input_recv", 10.0, seq=1, rev=0),
            _ev("edit_commit", 12.0, seq=1, rev=1, clock_drift_ns=9_000_000),  # > 5ms bound
            _ev("overflow", 15.0, dropped_events=3),
        ]
        ana = mr.analyze_events(evs, "main", 1, 1)
        self.assertFalse(ana["valid"])
        self.assertEqual(ana["counts"]["clock_drift_exceeded"], 1)
        self.assertEqual(ana["counts"]["buffer_overflow"], 3)
        self.assertGreaterEqual(ana["counts"]["missing_stage"], 1)

    def test_v02_scroll_rejects_static_redraw_and_zero_displacement(self):
        static_evs = [
            _ev("scroll_viewport", 10.0, first_visible_line=0, last_visible_line=40, scroll_offset_y=0),
            _ev("scroll_viewport", 26.0, first_visible_line=0, last_visible_line=40, scroll_offset_y=0),
        ]
        ana_static = mr.analyze_events(static_evs, "main", 1, 1, require_scroll=True)
        self.assertFalse(ana_static["valid"])
        self.assertFalse(ana_static["scroll"]["valid"])
        self.assertIn("scroll_no_viewport_displacement", ana_static["invalid_reasons"])

        moving_evs = [
            _ev("scroll_viewport", 0.0 + 100.0, first_visible_line=0, last_visible_line=40, scroll_offset_y=0),
            _ev("scroll_viewport", 100.0 + 500.0, first_visible_line=10, last_visible_line=50, scroll_offset_y=200),
            _ev("scroll_viewport", 100.0 + 1000.0, first_visible_line=20, last_visible_line=60, scroll_offset_y=400),
        ]
        ana_mov = mr.analyze_events(moving_evs, "main", 1, 1, require_scroll=True)
        self.assertTrue(ana_mov["valid"], ana_mov["invalid_reasons"])
        self.assertTrue(ana_mov["scroll"]["valid"])
        self.assertAlmostEqual(ana_mov["scroll"]["effective_fps"], 2.0, places=2)

    def test_v07_aa_freeze_limits_and_paired_compare_detects_regression_and_low_samples(self):
        aa = [(10.0, 10.4), (11.0, 10.7), (9.8, 10.1), (10.2, 10.0), (10.5, 10.9)]
        limits = mr.freeze_limits(aa, clock_err_ms=0.2, target_improvement_ms=1.0)
        cfg = limits["metrics"]["input_to_draw_ms.p95"]
        self.assertAlmostEqual(cfg["min_detectable_diff_ms"], 0.4, places=3)

        good_pairs = [
            {"baseline": {"input_to_draw_ms.p95": 10.0}, "candidate": {"input_to_draw_ms.p95": 8.2}}
            for _ in range(5)
        ]
        r_good = mr.evaluate_paired_compare(good_pairs, limits)
        self.assertTrue(r_good["valid"])
        self.assertTrue(r_good["metrics"]["input_to_draw_ms.p95"]["significant_improvement"])

        reg_pairs = [
            {"baseline": {"input_to_draw_ms.p95": 10.0}, "candidate": {"input_to_draw_ms.p95": 11.5}}
            for _ in range(5)
        ]
        r_reg = mr.evaluate_paired_compare(reg_pairs, limits)
        self.assertFalse(r_reg["valid"])
        self.assertTrue(r_reg["metrics"]["input_to_draw_ms.p95"]["regressed"])

        r_low = mr.evaluate_paired_compare(good_pairs[:3], limits)
        self.assertFalse(r_low["valid"])

    def test_corpus_deterministic_markers_and_50mib_boundary_classification(self):
        with tempfile.TemporaryDirectory() as td1, tempfile.TemporaryDirectory() as td2:
            c1 = mr.generate_corpus(Path(td1), seed=37001, compact=True)
            c2 = mr.generate_corpus(Path(td2), seed=37001, compact=True)
            for name in c1["files"]:
                self.assertEqual(c1["files"][name]["sha256"], c2["files"][name]["sha256"], name)
            raw_1m = Path(c1["files"]["size_1m_compact"]["path"]).read_bytes()
            self.assertIn(mr.HEAD_MARKER, raw_1m)
            self.assertIn(mr.MID_MARKER, raw_1m)
            self.assertIn(mr.TAIL_MARKER, raw_1m)
            self.assertEqual(c1["files"]["empty"]["size"], 0)
            self.assertTrue(c1["files"]["bom_utf8"]["bom"])
            self.assertEqual(c1["files"]["crlf"]["eol"], "crlf")
            self.assertFalse(c1["files"]["no_trailing_lf"]["trailing_eol"])
            self.assertEqual(c1["paged_threshold_bytes"], 52_428_800)

    def test_verify_recomputes_from_raw_jsonl_and_catches_tampered_summary(self):
        with tempfile.TemporaryDirectory() as td:
            rdir = Path(td)
            def write_run(fname: str, draw_delay_ms: float):
                lines = []
                for seq in range(1, 21):
                    t0 = seq * 100.0
                    lines.append(mr.EVENT_PREFIX + json.dumps(_ev("input_recv", t0, seq=seq, rev=seq - 1)))
                    lines.append(mr.EVENT_PREFIX + json.dumps(_ev("edit_commit", t0 + 1.0, seq=seq, rev=seq)))
                    lines.append(mr.EVENT_PREFIX + json.dumps(_ev("draw_end", t0 + draw_delay_ms, seq=seq, rev=seq, fid=seq)))
                (rdir / fname).write_text("\n".join(lines) + "\n", encoding="utf-8")

            pairs_meta = []
            for i in range(5):
                bf = f"base_{i}.jsonl"
                cf = f"cand_{i}.jsonl"
                write_run(bf, 12.0)
                write_run(cf, 9.0)
                pairs_meta.append({
                    "baseline": {"raw_jsonl": bf, "window_id": "main", "doc_id": 1, "gen": 1, "metrics": {"input_to_draw_ms.p95": 12.0}},
                    "candidate": {"raw_jsonl": cf, "window_id": "main", "doc_id": 1, "gen": 1, "metrics": {"input_to_draw_ms.p95": 9.0}},
                })
            limits = mr.freeze_limits([(12.0, 12.1)] * 5, clock_err_ms=0.2, target_improvement_ms=1.0)
            lpath = rdir / "limits.json"
            lpath.write_text(json.dumps(limits), encoding="utf-8")
            spath = rdir / "summary.json"
            spath.write_text(json.dumps({"pairs": pairs_meta}), encoding="utf-8")
            self.assertEqual(mr.main(["verify", "--results", str(rdir), "--limits", str(lpath)]), mr.EXIT_OK)

            # Tamper claimed p95 -> verify must reject
            pairs_meta[0]["candidate"]["metrics"]["input_to_draw_ms.p95"] = 2.0
            spath.write_text(json.dumps({"pairs": pairs_meta}), encoding="utf-8")
            self.assertEqual(mr.main(["verify", "--results", str(rdir), "--limits", str(lpath)]), mr.EXIT_FAIL)


if __name__ == "__main__":
    unittest.main()
