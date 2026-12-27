"""Synthetic fixtures for contract checks; never physical Watch measurements."""
import copy
import argparse
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
import uuid
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("comparison", Path(__file__).parents[1] / "haptic-comparison.py")
comparison = importlib.util.module_from_spec(spec)
spec.loader.exec_module(comparison)


def fixture():
    timings = [{"callbackElapsedSeconds": t - .001, "requestElapsedSeconds": t,
                "oldPosition": 500 + i, "newPosition": 501 + i,
                "pattern": "clicks", "requestsHaptic": True} for i, t in enumerate((1, 2, 2.05, 2.25))]
    return {"schemaVersion": 1, "runID": "fixture", "status": "completed", "issues": [],
            "configuration": {"scenario": "manual", "label": "fixture", "durationSeconds": 30,
                              "stepsPerSecond": 2, "pattern": "clicks", "conditions": "fixture only",
                              "captureHapticTiming": True},
            "metadata": {"simulator": "false"}, "hapticTimings": timings,
            "samples": [{"elapsedSeconds": t, "batteryLevel": .5, "powerState": "unplugged",
                         "scenePhase": "active", "luminanceReduced": False, "thermalState": 0,
                         "scrollEvents": count, "hapticRequests": count, "replaySteps": 0}
                        for t, count in ((0, 0), (30, 4))]}


class HapticComparisonTests(unittest.TestCase):
    def test_trial_only_records_launch_after_success(self):
        with tempfile.TemporaryDirectory() as directory:
            session = Path(directory)
            path = session / "comparison.json"
            path.write_text(json.dumps({"developerDir": "/fixture", "device": "fixture", "durationSeconds": 30,
                                        "trials": [{"label": "Trial 1", "app": "/fixture.app"}]}))
            args = argparse.Namespace(session=session, trial=1, pattern="clicks")
            with patch.object(comparison.subprocess, "run",
                              side_effect=[None, subprocess.CalledProcessError(7, "launch")]):
                with self.assertRaises(subprocess.CalledProcessError):
                    comparison.install(args)
            trial, = json.loads(path.read_text())["trials"]
            self.assertEqual(trial["status"], "installed")
            self.assertNotIn("launchedAt", trial)
            with patch.object(comparison.subprocess, "run"):
                comparison.install(args)
            trial, = json.loads(path.read_text())["trials"]
            self.assertEqual(trial["status"], "launched")
            self.assertIn("launchedAt", trial)

    def test_intervals_exclude_startup_and_do_not_claim_motor_delivery(self):
        result = comparison.timing_metrics(fixture())
        self.assertEqual(result["hapticRequests"], 4)
        self.assertEqual(result["steadyRequests"], 3)
        self.assertAlmostEqual(result["requestIntervalMs"]["p50"], 125)
        self.assertEqual(result["requestIntervalsUnder100msPercent"], 50)
        self.assertAlmostEqual(result["callbackToRequestMs"]["p50"], 1)
        self.assertFalse(result["motorDeliveryMeasured"])

    def test_missing_reordered_and_nonfinite_timestamps_are_rejected(self):
        for mutate in (lambda r: r["hapticTimings"].pop(),
                       lambda r: r["hapticTimings"].reverse(),
                       lambda r: r["hapticTimings"][0].update(requestElapsedSeconds=float("nan")),
                       lambda r: r["hapticTimings"][0].update(requestElapsedSeconds=0),
                       lambda r: r["hapticTimings"][0].update(pattern="buzz")):
            r = copy.deepcopy(fixture())
            mutate(r)
            with self.assertRaises(ValueError):
                comparison.timing_metrics(r)

    def test_interrupted_capture_and_mismatched_requests_are_rejected(self):
        r = fixture()
        r["status"] = "interrupted"
        with self.assertRaises(ValueError):
            comparison.timing_metrics(r)
        r = fixture()
        r["hapticTimings"][0]["requestsHaptic"] = False
        with self.assertRaises(ValueError):
            comparison.timing_metrics(r)


class BlindStudyTests(unittest.TestCase):
    """Exercise the actual report reader without activating or driving a Watch."""

    def setUp(self):
        local = tempfile.TemporaryDirectory()
        self.addCleanup(local.cleanup)
        self.path = Path(local.name)
        self.study = {"id": str(uuid.uuid4()).upper(), "originalCrown": True, "fit": "Snug",
                      "direction": "Up", "fingerprint": "fixture", "pairs": [], "restored": True}
        for i, pace in enumerate(("slow", "fast", "fast", "slow")):
            for pair in comparison.BLIND_PAIRS:
                for order in (pair, pair[::-1]):
                    entry = {"effects": list(order), "pace": pace, "crown": i < 2,
                             "captures": [], "answers": ["Different", "B", "Equal", "Unsure"]}
                    self.study["pairs"].append(entry)
                    for side, effect in zip("AB", order):
                        run = str(uuid.uuid4()).upper()
                        entry["captures"].append(run)
                        report = fixture()
                        label = f"Pair {len(self.study['pairs'])} {side}"
                        report["runID"] = run
                        report["configuration"].update(pattern=effect, durationSeconds=15, label=label)
                        report["metadata"].update(studyID=self.study["id"], sourceFingerprint="fixture",
                            sourceRevision="fixture", inputDriver="manual-crown-blind-v1",
                            diagnosticPurpose="haptic-timing-only", hardwareModel="Watch", watchOS="fixture",
                            appBuild="17", displayMode="ambient", numberSystem="decimal", menuHidden="false",
                            builtSDK="fixture", pace=pace, crownHaptics="on" if i < 2 else "off",
                            comparisonTrial=label, fit="Snug", direction="Up",
                            requestType=comparison.REQUESTS[effect], pickerPreviews="0", selectionPreviews="0")
                        report["samples"][-1].update(elapsedSeconds=15, scrollEvents=5, hapticRequests=5)
                        report["hapticTimings"].append(dict(report["hapticTimings"][-1],
                            callbackElapsedSeconds=13.9, requestElapsedSeconds=14))
                        for event in report["hapticTimings"]:
                            event["pattern"] = effect
                        (self.path / (run + ".json")).write_text(json.dumps(report))
        self.save()

    def save(self):
        (self.path / "study.json").write_text(json.dumps(self.study))

    def test_masking_even_when_complete_and_explicit_reveal(self):
        progress = comparison.blind_results(self.path, False)
        self.assertEqual(progress, "32/32 pairs answered, 64/64 valid captures. Assignments hidden.")
        self.assertFalse((self.path / "revealed.json").exists())
        comparison.summarize_blind(argparse.Namespace(session=self.path, reveal=True))
        result = json.loads((self.path / "revealed.json").read_text())
        self.assertEqual(result["preferenceByOrder"], {"B": 32})
        self.assertEqual(len(result["pairs"]), 32)
        self.assertFalse(result["pairs"][0]["metrics"][0]["motorDeliveryMeasured"])
        self.assertIn("Clicks / Waltz | fast | off | 0 | 2 | 0", (self.path / "results.md").read_text())

    def test_reveal_blocked_for_missing_answer_and_unconfirmed_restoration(self):
        self.study["restored"] = False
        self.save()
        with self.assertRaises(ValueError):
            comparison.blind_results(self.path, True)
        self.study["restored"] = True
        self.study["pairs"][-1]["answers"].pop()
        self.save()
        self.assertIn("31/32", comparison.blind_results(self.path, False))
        with self.assertRaises(ValueError):
            comparison.summarize_blind(argparse.Namespace(session=self.path, reveal=True))
        self.assertFalse((self.path / "results.md").exists())
        self.assertFalse((self.path / "revealed.json").exists())

    def test_rejects_mismatched_capture_or_preview_without_disclosure(self):
        file = self.path / (self.study["pairs"][0]["captures"][0] + ".json")
        original = json.loads(file.read_text())
        for mutate in [lambda r: r.update(status="interrupted"),
                       lambda r: r["metadata"].update(pickerPreviews="1"),
                       lambda r: r["metadata"].update(selectionPreviews="1"),
                       lambda r: r["metadata"].update(sourceFingerprint="other"),
                       lambda r: r["metadata"].update(requestType="4"),
                       lambda r: r["metadata"].update(crownHaptics="off"),
                       lambda r: r["metadata"].update(hardwareModel="other"),
                       lambda r: r["configuration"].update(pattern="waltz"),
                       lambda r: r["hapticTimings"].pop()]:
            report = copy.deepcopy(original)
            mutate(report)
            file.write_text(json.dumps(report))
            with self.assertRaisesRegex(ValueError, "^Incomplete or invalid study. Check captures, answers and settings restoration.$"):
                comparison.blind_results(self.path, True)
        file.unlink()
        with self.assertRaises(ValueError):
            comparison.blind_results(self.path, True)

    def test_no_cross_pair_reuse_and_no_unbalanced_study(self):
        pairs = self.study["pairs"]
        pairs[0]["captures"][1] = pairs[0]["captures"][0]
        self.save()
        with self.assertRaises(ValueError):
            comparison.blind_results(self.path, True)
        pairs[2]["effects"].reverse()
        with self.assertRaises(ValueError):
            comparison.validate_schedule(self.study)

    def continuous_after_eight(self):
        active = copy.deepcopy(self.study)
        active.update(legacy={"fingerprint": "fixture", "completed": 8}, fingerprint="new")
        self.study["restored"] = False
        for i, entry in enumerate(active["pairs"][8:], 9):
            self.study["pairs"][i - 1].update(captures=[], answers=[])
            entry.update(captures=entry["captures"][:1], answers=["Same"])
            file = self.path / (entry["captures"][0] + ".json")
            report = json.loads(file.read_text())
            a, b = entry["effects"]
            report["configuration"].update(durationSeconds=8, label=f"Pair {i}", secondPattern=b)
            report["metadata"].update(inputDriver="manual-crown-blind-v2", sourceFingerprint="new",
                                      sourceRevision="newrev", secondRequestType=comparison.REQUESTS[b],
                                      comparisonTrial=f"Pair {i}")
            report["samples"][-1].update(elapsedSeconds=8, scrollEvents=8, hapticRequests=8)
            report["hapticTimings"] = [dict(report["hapticTimings"][0], callbackElapsedSeconds=t,
                requestElapsedSeconds=t+.001, pattern=a if t < 4 else b) for t in range(8)]
            file.write_text(json.dumps(report))
        self.save()
        (self.path / "continuous.json").write_text(json.dumps(active))
        return active

    def test_mixed_study_with_one_response_and_no_extra_preference_votes(self):
        active = self.continuous_after_eight()
        self.assertIn("40/40 valid captures", comparison.blind_results(self.path, False))
        result = comparison.blind_results(self.path, True)
        self.assertEqual(result["preferenceByOrder"], {"B": 8})
        self.assertEqual(result["separatePairs"], 8)
        self.assertEqual([m["hapticRequests"] for m in result["pairs"][8]["metrics"]], [4, 4])
        comparison.summarize_blind(argparse.Namespace(session=self.path, reveal=True))
        table = (self.path / "results.md").read_text()
        self.assertIn("| 8 | Separate |", table)
        self.assertIn("| 9 | Continuous |", table)
        active["pairs"][-1]["answers"] = []
        (self.path / "continuous.json").write_text(json.dumps(active))
        self.assertIn("31/32", comparison.blind_results(self.path, False))
        with self.assertRaises(ValueError):
            comparison.blind_results(self.path, True)

    def test_wrong_midpoint_incomplete_input_and_edited_history_rejected(self):
        active = self.continuous_after_eight()
        pair = active["pairs"][10]
        file = self.path / (pair["captures"][0] + ".json")
        original = json.loads(file.read_text())
        for mutate in (lambda r: r["hapticTimings"][4].update(pattern=pair["effects"][0]),
                       lambda r: r["hapticTimings"][3].update(callbackElapsedSeconds=2.1),
                       lambda r: r["metadata"].update(secondRequestType="4"),
                       lambda r: r["configuration"].update(durationSeconds=15)):
            report = copy.deepcopy(original)
            mutate(report)
            file.write_text(json.dumps(report))
            with self.assertRaises(ValueError):
                comparison.blind_results(self.path, True)
        file.write_text(json.dumps(original))
        active["pairs"][0]["answers"][0] = "Same"
        (self.path / "continuous.json").write_text(json.dumps(active))
        with self.assertRaises(ValueError):
            comparison.blind_results(self.path, True)


if __name__ == "__main__":
    unittest.main()
