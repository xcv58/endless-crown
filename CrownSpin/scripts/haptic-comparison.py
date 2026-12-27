#!/usr/bin/env python3
"""Prepare masked builds and collect a user-operated fast-Crown comparison. Local only."""
import argparse
import base64
from collections import Counter
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import plistlib
import random
import shutil
import subprocess
import uuid

spec = importlib.util.spec_from_file_location("energy", Path(__file__).with_name("energy-tests.py"))
energy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(energy)

VARIANTS = {
    "before": ["HAPTIC_LEGACY_STATS", "HAPTIC_LEGACY_TIMER",
               "HAPTIC_LEGACY_MENU_TIMER", "HAPTIC_LEGACY_PERSISTENCE"],
    "after": [],
    "stats-only": ["HAPTIC_LEGACY_TIMER", "HAPTIC_LEGACY_MENU_TIMER", "HAPTIC_LEGACY_PERSISTENCE"],
    "timer-only": ["HAPTIC_LEGACY_STATS", "HAPTIC_LEGACY_MENU_TIMER", "HAPTIC_LEGACY_PERSISTENCE"],
    # Same statistics observation and overhead changes as the normal Release app.
    "overhead-only": ["HAPTIC_LEGACY_STATS"],
}
PATTERNS = ["clicks", "ping", "soft", "drift", "pulse", "wave", "doubleTap", "gallop",
            "heartbeat", "staccato", "waltz", "buzz", "heavy", "thud"]


def save(session, manifest):
    path = session / "comparison.json"
    path.write_text(json.dumps(manifest, indent=2))
    path.chmod(0o600)


def environment(developer_dir):
    result = {key: value for key, value in os.environ.items()
              if not key.startswith("DEVICECTL_CHILD_") and
              key not in {"CROWN_ENERGY_REQUEST", "CROWN_HAPTIC_COMPARISON", "CROWN_START_DIAGNOSTICS"}}
    result["DEVELOPER_DIR"] = str(developer_dir)
    return result


def prepare(args):
    energy.build_cache.validate_output(args.output)
    if args.rebuild_session:
        energy.build_cache.validate_output(args.rebuild_session)
    order = args.variants.split(",")
    if len(order) != 2 or len(set(order)) != 2 or any(v not in VARIANTS for v in order):
        raise ValueError("Specify two distinct comparison variants.")
    if args.rebuild_session:
        session = args.rebuild_session.resolve()
        previous = json.loads((session / "comparison.json").read_text())
        if any("launchedAt" in trial for trial in previous["trials"]):
            raise ValueError("Cannot replace builds after a physical trial has been launched.")
        if set(order) != {t["variant"] for t in previous["trials"]}:
            raise ValueError("Rebuilding must retain the same variants.")
        order = [t["variant"] for t in previous["trials"]]
        shutil.copyfile(session / "comparison.json", session / f"comparison-prior-{uuid.uuid4()}.json")
    else:
        session = args.output.resolve() / str(uuid.uuid4())
        session.mkdir(parents=True)
        random.SystemRandom().shuffle(order)
    source = energy.source_fingerprint()
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=energy.ROOT, text=True).strip()
    manifest = {"schemaVersion": 1, "sessionID": session.name, "status": "building",
                "device": args.device, "developerDir": str(args.developer_dir.resolve()),
                "sourceFingerprint": source, "durationSeconds": args.seconds,
                "trials": [{"label": f"Trial {i + 1}", "variant": v} for i, v in enumerate(order)],
                "purpose": "Physical Crown haptic feel and request timing; not battery measurement"}
    save(session, manifest)
    print(f"Comparison session: {session}", flush=True)
    for index, trial in enumerate(manifest["trials"], 1):
        if energy.source_fingerprint() != source:
            raise ValueError("Sources changed during preparation. Start a fresh comparison.")
        build = session / f"trial-{index}-build"
        flags = ["ENERGY_TESTING"] + VARIANTS[trial["variant"]]
        fingerprint = hashlib.sha256((source + "\0" + " ".join(flags)).encode()).hexdigest()
        command = ["xcodebuild", "-project", str(energy.PROJECT), "-scheme", "CrownSpin Watch App",
                   "-configuration", "Release", "-destination", f"id={args.device}",
                   "-derivedDataPath", str(build),
                   "SWIFT_ACTIVE_COMPILATION_CONDITIONS=$(inherited) " + " ".join(flags),
                   f"ENERGY_SOURCE_REVISION={revision}", f"ENERGY_SOURCE_FINGERPRINT={fingerprint}", "build"]
        print(f"Building {trial['label']}…", flush=True)
        log_path = session / f"trial-{index}-build.log"
        if log_path.exists():
            shutil.copyfile(log_path, session / f"trial-{index}-build-prior-{uuid.uuid4()}.log")
        with log_path.open("w") as log:
            build = energy.build_cache.build_products(command, output=session / "products", env=environment(args.developer_dir),
                log=log, fresh=getattr(args, "fresh_build", False), profile="app")
        app = build / "Build/Products/Release-watchos/CrownSpin Watch App.app"
        info = plistlib.loads((app / "Info.plist").read_bytes())
        if info.get("EnergySourceFingerprint") != fingerprint:
            raise ValueError("Built app has the wrong comparison fingerprint.")
        trial.update(app=str(app), fingerprint=fingerprint, status="built")
        save(session, manifest)
    manifest["status"] = "ready"
    save(session, manifest)
    (args.output.resolve() / "latest-session.txt").write_text(str(session) + "\n")
    print("Both signed builds are ready. Version mapping stays hidden until results are collected.", flush=True)


def install(args):
    session = args.session.resolve()
    manifest = json.loads((session / "comparison.json").read_text())
    trial = manifest["trials"][args.trial - 1]
    env = environment(Path(manifest["developerDir"]))
    request = {"trialLabel": trial["label"], "pattern": args.pattern,
               "durationSeconds": manifest["durationSeconds"]}
    launch_environment = {"CROWN_HAPTIC_COMPARISON":
                          base64.b64encode(json.dumps(request).encode()).decode()}
    print(f"Installing {trial['label']} ({args.pattern}, {manifest['durationSeconds']:g} seconds)…", flush=True)
    with (session / f"trial-{args.trial}-install.log").open("w") as log:
        subprocess.run(["xcrun", "devicectl", "device", "install", "app", "--device", manifest["device"],
                        trial["app"], "--timeout", "120"], env=env, stdout=log, stderr=subprocess.STDOUT, check=True)
    trial.update(pattern=args.pattern, status="installed")
    trial.pop("launchedAt", None)
    save(session, manifest)
    launch = ["xcrun", "devicectl", "device", "process", "launch", "--device", manifest["device"],
              "--terminate-existing", "--activate", "--environment-variables", json.dumps(launch_environment),
              "--json-output", str(session / f"trial-{args.trial}-launch.json"), energy.BUNDLE_ID]
    launched_at = datetime.now(timezone.utc).isoformat()
    with (session / f"trial-{args.trial}-launch.log").open("w") as log:
        subprocess.run(launch, env=env, stdout=log, stderr=subprocess.STDOUT, check=True)
    trial.update(launchedAt=launched_at, status="launched")
    save(session, manifest)
    print(f"Ready: tap Start {trial['label']} on the Watch; wait for Scroll fast, then use the Crown until Saved appears.")


def percentile(values, percent):
    if not values:
        return None
    ordered = sorted(values)
    index = (len(ordered) - 1) * percent / 100
    low, high = math.floor(index), math.ceil(index)
    return ordered[low] + (ordered[high] - ordered[low]) * (index - low)


def timing_metrics(report, *, continuous=False):
    issues = energy.validate(report, continuous_pair=continuous)
    if issues:
        raise ValueError("Invalid physical run: " + " ".join(issues))
    if report["configuration"].get("captureHapticTiming") is not True:
        raise ValueError("Request timing was not enabled.")
    timings = report.get("hapticTimings")
    if not isinstance(timings, list) or not timings:
        raise ValueError("No haptic timing records.")
    endpoint = report["samples"][-1]
    if len(timings) != endpoint["scrollEvents"] or \
            sum(t.get("requestsHaptic") is True for t in timings) != endpoint["hapticRequests"]:
        raise ValueError("Timing records disagree with activity counters.")
    previous = -1
    for t in timings:
        callback, request = t.get("callbackElapsedSeconds"), t.get("requestElapsedSeconds")
        if not energy.number(callback) or not energy.number(request) or \
                not 0 <= callback <= request <= endpoint["elapsedSeconds"] or callback < previous or \
                t.get("pattern") != report["configuration"][
                    "secondPattern" if continuous and callback >= 4 else "pattern"] or \
                not isinstance(t.get("requestsHaptic"), bool) or \
                not isinstance(t.get("newPosition"), int) or isinstance(t["newPosition"], bool) or \
                (t.get("oldPosition") is not None and
                 (not isinstance(t["oldPosition"], int) or isinstance(t["oldPosition"], bool))):
            raise ValueError("Invalid request timestamp, effect, or selection position.")
        previous = request
    if continuous:
        times = [t["callbackElapsedSeconds"] for t in timings]
        split = sum(t < 4 for t in times)
        if (split < 3 or len(times) - split < 3 or times[0] != 0 or not 6.5 <= times[-1] < 8
                or any(b - a > 1.5 for a, b in zip(times, times[1:]))
                or not all(t["requestsHaptic"] for t in timings)
                or abs(endpoint["elapsedSeconds"] - 8) > .5 or endpoint["replaySteps"]):
            raise ValueError("Incomplete continuous capture.")
        # Use the full four seconds per half. Never include the cross-boundary interval.
        return [interval_metrics(half, len(half), len(half), 4) for half in (timings[:split], timings[split:])]
    # Retain all raw events, but exclude the first two seconds from timing statistics.
    steady = [t for t in timings if t["requestsHaptic"] and t["requestElapsedSeconds"] >= 2]
    return interval_metrics(steady, endpoint["scrollEvents"], endpoint["hapticRequests"], endpoint["elapsedSeconds"])


def interval_metrics(steady, scroll_events, requests, seconds):
    intervals = [(b["requestElapsedSeconds"] - a["requestElapsedSeconds"]) * 1000
                 for a, b in zip(steady, steady[1:])]
    latency = [(t["requestElapsedSeconds"] - t["callbackElapsedSeconds"]) * 1000 for t in steady]
    deltas = [abs(t["newPosition"] - t["oldPosition"]) for t in steady if t["oldPosition"] is not None]
    return {"scrollEvents": scroll_events, "hapticRequests": requests,
            "durationSeconds": seconds, "steadyRequests": len(steady),
            "requestIntervalMs": {f"p{p}": percentile(intervals, p) for p in (10, 50, 90, 99)},
            "requestIntervalsUnder100msPercent": 100 * sum(v < 100 for v in intervals) / len(intervals) if intervals else None,
            "callbackToRequestMs": {f"p{p}": percentile(latency, p) for p in (50, 90, 99)},
            "selectionJumpsLargerThanOne": sum(delta > 1 for delta in deltas),
            "totalAbsoluteSelectionDelta": sum(deltas),
            "motorDeliveryMeasured": False}


def collect(args):
    session = args.session.resolve()
    manifest = json.loads((session / "comparison.json").read_text())
    trial = manifest["trials"][args.trial - 1]
    if "launchedAt" not in trial:
        raise ValueError("This trial has not been installed and launched.")
    destination = session / f"trial-{args.trial}-reports"
    destination.mkdir(exist_ok=True)
    with (session / f"trial-{args.trial}-fetch.log").open("w") as log:
        subprocess.run(["xcrun", "devicectl", "device", "copy", "from", "--device", manifest["device"],
                        "--domain-type", "appDataContainer", "--domain-identifier", energy.BUNDLE_ID,
                        "--source", "Documents/EnergyTests", "--destination", str(destination), "--timeout", "30"],
                       env=environment(Path(manifest["developerDir"])), stdout=log, stderr=subprocess.STDOUT, check=True)
    launched = datetime.fromisoformat(trial["launchedAt"])
    matches = []
    for path in destination.rglob("*.json"):
        r = json.loads(path.read_text())
        if r.get("metadata", {}).get("comparisonTrial") == trial["label"] and \
                r["metadata"].get("sourceFingerprint") == trial["fingerprint"] and \
                datetime.fromisoformat(r["startedAt"].replace("Z", "+00:00")) >= launched:
            matches.append((r["startedAt"], path, r))
    if not matches:
        raise ValueError("No matching capture yet. Complete the on-Watch trial before collecting.")
    _, path, report = max(matches, key=lambda item: item[0])
    metrics = timing_metrics(report)
    trial.update(status="collected", report=str(path), metrics=metrics, notes=args.notes)
    save(session, manifest)
    print(json.dumps({"trial": trial["label"], "metrics": metrics}, indent=2))


def summarize(args):
    manifest = json.loads((args.session / "comparison.json").read_text())
    if any(t.get("status") != "collected" for t in manifest["trials"]):
        raise ValueError("Collect both physical captures before comparing.")
    reports = [json.loads(Path(t["report"]).read_text()) for t in manifest["trials"]]
    if energy.comparison_key(reports[0]) != energy.comparison_key(reports[1]):
        raise ValueError("Watch, effect, workload, or recorded settings differ between trials.")
    result = {"trials": [{"trial": t["label"], **({"variant": t["variant"]} if args.reveal else {}),
                           "metrics": t["metrics"], "notes": t.get("notes", "")} for t in manifest["trials"]],
              "limitations": ["Manual Crown speed is not controlled; one pair is a diagnostic check, not causal proof.",
                              "Selection deltas are scroll-position observations, not physical Crown angles.",
                              "Request times and intervals do not measure motor output or felt pulse count.",
                              "This comparison is excluded from battery analyses."]}
    output = args.session / ("revealed-summary.json" if args.reveal else "masked-summary.json")
    output.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))


def build_blind(args):
    """One dedicated app for all pairs. No launch secrets or effect names on the command line."""
    retained = energy.build(args, blind=True)
    app = retained / "Build/Products/Release-watchos/CrownSpin Watch App.app"
    if args.install:
        if not args.device:
            raise ValueError("Specify a paired physical Watch to install.")
        env = energy.clean_device_environment()
        subprocess.run(["xcrun", "devicectl", "device", "install", "app", "--device", args.device,
                        str(app), "--timeout", "120"], env=env, check=True)
        subprocess.run(["xcrun", "devicectl", "device", "process", "launch", "--device", args.device,
                        "--terminate-existing", "--activate", "--timeout", "60", energy.BUNDLE_ID],
                       env=env, check=True)


def collect_blind(args):
    # Keep each fetch independent. Never combine a partial transfer with files from a previous visit.
    destination = energy.build_cache.validate_output(args.output) / str(uuid.uuid4())
    destination.mkdir(mode=0o700, parents=True)
    subprocess.run(["xcrun", "devicectl", "device", "copy", "from", "--device", args.device,
                    "--domain-type", "appDataContainer", "--domain-identifier", energy.BUNDLE_ID,
                    "--source", "Documents/BlindCrown", "--destination", str(destination), "--timeout", "120"],
                   env=energy.clean_device_environment(), check=True)
    files = list(destination.rglob("continuous.json")) or list(destination.rglob("study.json"))
    if len(files) != 1:
        raise ValueError("Expected one study. Complete Watch setup first.")
    print(f"Local session: {files[0].parent}")
    print(blind_results(files[0].parent, reveal=False))


BLIND_PAIRS = [("clicks", "clicks"), ("clicks", "waltz"), ("soft", "wave"), ("clicks", "thud")]
REQUESTS = {"clicks": "8", "waltz": "8", "soft": "1", "wave": "1", "thud": "4"}
CHOICES = [("Same", "Different", "Unsure"), ("A", "B", "No preference"),
           ("A", "B", "Equal", "Unsure"), ("A", "B", "Equal", "Unsure")]


def validate_schedule(study):
    crown = study["originalCrown"]
    if (type(crown) is not bool or len(study["pairs"]) != 32 or
            study["fit"] not in ("Snug", "Loose") or study["direction"] not in ("Up", "Down") or
            not study["fingerprint"] or str(uuid.UUID(study["id"])).upper() != study["id"]):
        raise ValueError("Invalid study setup.")
    expected = Counter(order for pair in BLIND_PAIRS for order in (pair, pair[::-1]))
    for i, pace in enumerate(("slow", "fast", "fast", "slow")):
        block = study["pairs"][8 * i:8 * (i + 1)]
        if (any(p["pace"] != pace or p["crown"] is not (crown if i < 2 else not crown) for p in block)
                or Counter(tuple(p["effects"]) for p in block) != expected):
            raise ValueError("Invalid or unbalanced block.")


def read_study(session):
    active = session / "continuous.json"
    original = session / "study.json"
    if not active.exists():
        return json.loads(original.read_text()), 32
    study = json.loads(active.read_text())
    if "legacy" not in study:
        if original.exists():
            raise ValueError("Missing migration history.")
        return study, 0
    previous = json.loads(original.read_text())
    prefix = study["legacy"]["completed"]
    if (type(prefix) is not int or not 0 <= prefix <= 32 or
            previous["fingerprint"] != study["legacy"]["fingerprint"] or
            any(previous[k] != study[k] for k in ("id", "fit", "direction", "originalCrown")) or
            previous["pairs"][:prefix] != study["pairs"][:prefix] or
            any(len(p["answers"]) != 4 for p in previous["pairs"][:prefix]) or
            any(p["answers"] or p["captures"] for p in previous["pairs"][prefix:]) or
            len(previous["pairs"]) != len(study["pairs"]) or
            any(a[k] != b[k] for a, b in zip(previous["pairs"], study["pairs"])
                for k in ("effects", "pace", "crown"))):
        raise ValueError("Changed original session.")
    return study, prefix


def blind_results(session, reveal):
    """Only emit progress until every capture and every response has passed verification."""
    try:
        study, prefix = read_study(session)
        validate_schedule(study)
        seen = set()
        baseline = {}
        original_fingerprint = study.get("legacy", {}).get("fingerprint", study["fingerprint"])
        rows = []
        for number, pair in enumerate(study["pairs"], 1):
            continuous = number > prefix
            required, questions = (1, 1) if continuous else (2, 4)
            answers = pair["answers"]
            captures = pair["captures"]
            if (not isinstance(answers, list) or not isinstance(captures, list) or
                    len(captures) > required or len(answers) > questions or (answers and len(captures) != required)
                    or any(a not in options for a, options in zip(answers, CHOICES))
                    or (captures and number != len(rows) + 1)):
                raise ValueError("Invalid or out-of-order pair.")
            metrics = []
            setting = "on" if pair["crown"] else "off"
            for run, side, effect in zip(captures, "AB", pair["effects"]):
                if run in seen or str(uuid.UUID(run)).upper() != run:
                    raise ValueError("Invalid or duplicate capture.")
                seen.add(run)
                report = json.loads((session / (run + ".json")).read_text())
                config, meta = report["configuration"], report["metadata"]
                label = f"Pair {number}" if continuous else f"Pair {number} {side}"
                expected = {"studyID": study["id"],
                            "sourceFingerprint": study["fingerprint"] if continuous else original_fingerprint,
                            "inputDriver": "manual-crown-blind-v2" if continuous else "manual-crown-blind-v1",
                            "diagnosticPurpose": "haptic-timing-only",
                            "pace": pair["pace"], "crownHaptics": setting, "comparisonTrial": label,
                            "fit": study["fit"], "direction": study["direction"], "requestType": REQUESTS[effect],
                            "pickerPreviews": "0", "selectionPreviews": "0"}
                if continuous:
                    expected["secondRequestType"] = REQUESTS[pair["effects"][1]]
                if (report["runID"] != run or config["pattern"] != effect or config["label"] != label
                        or config["scenario"] != "manual" or config["durationSeconds"] != (8 if continuous else 15)
                        or config.get("secondPattern") != (pair["effects"][1] if continuous else None)
                        or any(meta[k] != v for k, v in expected.items())):
                    raise ValueError("Capture does not match assignment.")
                identity = tuple(meta[k] for k in ("hardwareModel", "watchOS", "sourceRevision", "appBuild",
                                                   "displayMode", "numberSystem", "menuHidden", "builtSDK"))
                if (any(v in ("", None, "unknown") for v in identity) or
                        identity != baseline.setdefault(continuous, identity) or
                        any(other[:2] != identity[:2] for other in baseline.values())):
                    raise ValueError("Device, build or display changed.")
                if continuous:
                    metrics = timing_metrics(report, continuous=True)
                    for data, key in zip(metrics, ("requestType", "secondRequestType")):
                        data.update(requestType=meta[key], missedRequests=0, pickerPreviews=0, selectionPreviews=0)
                    continue
                data = timing_metrics(report)
                events = report["hapticTimings"]
                if (len(events) < 5 or events[0]["callbackElapsedSeconds"] > 3
                        or events[-1]["requestElapsedSeconds"] < data["durationSeconds"] - 3
                        or report["samples"][-1]["replaySteps"] or data["scrollEvents"] != data["hapticRequests"]):
                    raise ValueError("Incomplete manual capture.")
                data.update(requestType=meta["requestType"], missedRequests=data["scrollEvents"]-data["hapticRequests"],
                            pickerPreviews=int(meta["pickerPreviews"]), selectionPreviews=int(meta["selectionPreviews"]))
                metrics.append(data)
            if len(answers) == questions:
                rows.append({"number": number, **pair, "metrics": metrics,
                             "protocol": "Continuous" if continuous else "Separate"})
        progress = f"{len(rows)}/32 pairs answered, {len(seen)}/{32+prefix} valid captures. Assignments hidden."
        if not reveal:
            return progress
        if len(rows) != 32 or study["restored"] is not True:
            raise ValueError("Finish the study and confirm settings restoration before revealing.")
    except (ValueError, KeyError, IndexError, TypeError, OSError, AttributeError):
        # Do not echo raw data or names in exceptions, even for corrupted captures.
        raise ValueError("Incomplete or invalid study. Check captures, answers and settings restoration.") from None
    identity = baseline.get(True) or baseline[False]
    return {"pairs": rows, "preferenceByOrder": dict(Counter(row["answers"][1] for row in rows[:prefix])),
            "hardwareModel": identity[0], "watchOS": identity[1], "revision": identity[2],
            "separatePairs": prefix, "separateFingerprint": original_fingerprint if prefix else None,
            "separateRevision": baseline[False][2] if prefix else None,
            "fingerprint": study["fingerprint"], "fit": study["fit"], "direction": study["direction"]}


def summarize_blind(args):
    results = blind_results(args.session, args.reveal)
    if not args.reveal:
        print(results)
        return
    (args.session / "revealed.json").write_text(json.dumps(results, indent=2))
    preference = results["preferenceByOrder"]
    table = ["# Crown comparison", ""]
    if results["separatePairs"]:
        table += [f"Separate spins only — preferred first {preference.get('A', 0)} times, "
                  f"second {preference.get('B', 0)} times, no preference {preference.get('No preference', 0)} times.", ""]
    table += ["| Format | Effects | Pace | Crown Haptics | Same | Different | Unsure |",
              "|---|---|---|---|---:|---:|---:|"]
    for a, b in BLIND_PAIRS:
        for pace in ("slow", "fast"):
            for crown in (True, False):
                for protocol in ("Separate", "Continuous"):
                    counts = Counter(p["answers"][0] for p in results["pairs"] if p["protocol"] == protocol and
                                     p["pace"] == pace and p["crown"] == crown and sorted(p["effects"]) == sorted([a, b]))
                    if counts:
                        table.append(f"| {protocol} | {a.title()} / {b.title()} | {pace} | {'on' if crown else 'off'} | "
                                     f"{counts['Same']} | {counts['Different']} | {counts['Unsure']} |")
    table += ["", "Compare with the identical control and check order preference. "
              "Two observations per cell are descriptive. Request intervals cannot measure motor output.", "",
              "| # | Format | Pace | Setting | A | B | Feel | Prefer | Denser | More gaps | Requests A/B | Median ms A/B |",
              "|---:|---|---|---|---|---|---|---|---|---|---:|---:|"]
    for pair in results["pairs"]:
        metrics = pair["metrics"]
        counts = "/".join(str(m["hapticRequests"]) for m in metrics)
        intervals = "/".join(f"{m['requestIntervalMs']['p50']:.1f}"
                             if m["requestIntervalMs"]["p50"] is not None else "—" for m in metrics)
        answers = pair["answers"] + ["—"] * (4 - len(pair["answers"]))
        values = [str(pair["number"]), pair["protocol"], pair["pace"], "on" if pair["crown"] else "off",
                  *pair["effects"], *answers, counts, intervals]
        table.append("| " + " | ".join(values) + " |")
    (args.session / "results.md").write_text("\n".join(table) + "\n")
    print("Saved results.md and revealed.json locally.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("blind-build", help="Build the on-Watch masked study for local use only")
    p.add_argument("--device")
    p.add_argument("--output", type=Path, default=Path("energy-test-results/blind-build"))
    p.add_argument("--install", action="store_true", help="Install and open using the usual app ID")
    p.add_argument("--allow-provisioning-updates", action="store_true")
    p.set_defaults(function=build_blind, unsigned=False)
    p = commands.add_parser("blind-collect", help="Fetch a fresh local snapshot and show masked progress")
    p.add_argument("--device", required=True)
    p.add_argument("--output", type=Path, default=Path("energy-test-results/blind-sessions"))
    p.set_defaults(function=collect_blind)
    p = commands.add_parser("blind-summary")
    p.add_argument("--session", type=Path, required=True)
    p.add_argument("--reveal", action="store_true")
    p.set_defaults(function=summarize_blind)
    p = commands.add_parser("prepare")
    p.add_argument("--device", required=True)
    p.add_argument("--developer-dir", required=True, type=Path)
    p.add_argument("--seconds", type=float, choices=(15, 20, 30, 45, 60), default=30)
    p.add_argument("--variants", default="before,overhead-only")
    p.add_argument("--output", type=Path, default=Path("energy-test-results/haptic-comparison"))
    p.add_argument("--rebuild-session", type=Path, help="Refresh unlaunched builds while retaining their masked order")
    p.add_argument("--fresh-build", action="store_true", help="Use new internal compiler workspaces")
    p.set_defaults(function=prepare)
    p = commands.add_parser("install")
    p.add_argument("--session", required=True, type=Path)
    p.add_argument("--trial", required=True, type=int, choices=(1, 2))
    p.add_argument("--pattern", required=True, choices=PATTERNS)
    p.set_defaults(function=install)
    p = commands.add_parser("collect")
    p.add_argument("--session", required=True, type=Path)
    p.add_argument("--trial", required=True, type=int, choices=(1, 2))
    p.add_argument("--notes", default="")
    p.set_defaults(function=collect)
    p = commands.add_parser("summarize")
    p.add_argument("--session", required=True, type=Path)
    p.add_argument("--reveal", action="store_true")
    p.set_defaults(function=summarize)
    args = parser.parse_args()
    try:
        args.function(args)
        return 0
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print(f"Error: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
