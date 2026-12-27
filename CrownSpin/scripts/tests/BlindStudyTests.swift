import XCTest

final class BlindStudyTests: XCTestCase {
    private func fixture(_ crown: Bool = true) -> BlindStudy {
        BlindStudy(fingerprint: "fixture", crown: crown, fit: "Snug", direction: "Up")
    }

    private func report(_ trial: BlindTrial, end: Double = 7.5, status: String = "completed") -> EnergyTestReport {
        var meta = trial.metadata
        meta.merge(["simulator": "false", "pickerPreviews": "0", "selectionPreviews": "0",
                    "sourceFingerprint": "fixture", "sourceRevision": "fixture", "hardwareModel": "fixture",
                    "watchOS": "fixture", "appBuild": "17", "displayMode": "ambient", "numberSystem": "decimal",
                    "menuHidden": "false", "builtSDK": "fixture",
                    "requestType": ["soft": "1", "wave": "1", "thud": "4"][trial.pattern] ?? "8",
                    "secondRequestType": ["soft": "1", "wave": "1", "thud": "4"][trial.secondPattern] ?? "8"]) { _, new in new }
        let samples = [0, 8].map { t in
            EnergyTestSample(elapsedSeconds: Double(t), batteryLevel: 0.5, powerState: "unplugged",
                             scenePhase: "active", luminanceReduced: false, thermalState: 0,
                             scrollEvents: 2 * t, hapticRequests: 2 * t, replaySteps: 0)
        }
        var report = EnergyTestReport(schemaVersion: 1, runID: UUID().uuidString, startedAt: Date(),
                                      finishedAt: Date(), configuration: trial.configuration,
                                      metadata: meta, status: status, issues: [], samples: samples)
        report.hapticTimings = (0...15).map { i in
            let t = Double(i) * end / 15
            return HapticRequestTiming(callbackElapsedSeconds: t, requestElapsedSeconds: t + 0.001,
                                       oldPosition: i, newPosition: i + 1, pattern: t < 4 ? trial.pattern : trial.secondPattern, requestsHaptic: true)
        }
        return report
    }

    func testCounterbalanceInEveryBlockAndBothInitialSettings() throws {
        for crown in [false, true] {
            let study = fixture(crown)
            XCTAssertEqual(study.pairs.count, 32)
            for i in 0..<4 {
                let block = study.pairs[(i * 8)..<(i * 8 + 8)]
                XCTAssertTrue(block.allSatisfy { $0.crown == (i < 2 ? crown : !crown) })
                XCTAssertTrue(block.allSatisfy { $0.pace == ([0, 3].contains(i) ? "slow" : "fast") })
                let expected = BlindStudy.comparisons.flatMap { [$0, Array($0.reversed())] }
                XCTAssertEqual(block.map { $0.effects.joined() }.sorted(), expected.map { $0.joined() }.sorted())
            }
        }
    }

    func testEntireSessionMaskedAndResumable() throws {
        var study = fixture()
        let export = ProcessInfo.processInfo.environment["CROWN_TEST_FIXTURE"].map { URL(fileURLWithPath: $0) }
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .iso8601
        for i in 1...32 {
            let trial = try XCTUnwrap(study.trial)
            XCTAssertEqual(trial.cue, "Spin \(trial.pace)")
            XCTAssertEqual(trial.label, "Pair \(i)")
            XCTAssertFalse(study.answer("Same"))
            let capture = report(trial)
            if let export {
                try encoder.encode(capture).write(to: export.appendingPathComponent(capture.runID + ".json"))
            }
            XCTAssertTrue(study.capture(capture))
            XCTAssertFalse(study.capture(capture))
            study = try JSONDecoder().decode(BlindStudy.self, from: JSONEncoder().encode(study))
            XCTAssertNil(study.trial)
            XCTAssertFalse(study.answer("A"))
            XCTAssertTrue(study.answer(BlindStudy.choices[i % 3]))
            XCTAssertFalse(study.answer("Same"))
            XCTAssertEqual(study.index, i)
        }
        XCTAssertNil(study.trial)
        XCTAssertFalse(study.answer("Same"))
        study.confirmRestoration()
        XCTAssertTrue(study.restored)
        if let export {
            try encoder.encode(study).write(to: export.appendingPathComponent("continuous.json"))
        }
    }

    func testInvalidCapturesNeverAdvance() throws {
        var study = fixture()
        let trial = try XCTUnwrap(study.trial)
        XCTAssertFalse(study.capture(report(trial, end: 4)))
        XCTAssertFalse(study.capture(report(trial, status: "interrupted")))
        var missing = report(trial)
        missing.hapticTimings?.removeLast()
        XCTAssertFalse(study.capture(missing))
        XCTAssertFalse(study.capture(report(try XCTUnwrap(fixture().trial))))
        study.confirmRestoration()
        XCTAssertFalse(study.restored)
        XCTAssertEqual(study.trial?.number, 1)
        var gap = report(trial)
        gap.hapticTimings?.removeSubrange(6...9)
        XCTAssertFalse(study.capture(gap))
        XCTAssertTrue(study.capture(report(trial)))
    }

    func testContinuousBoundaryUsesCallbackTimeAndDoesNotInsertARest() throws {
        for second in ["clicks", "thud"] {
            let trial = BlindTrial(number: 9, pace: "fast", crown: true, pattern: "clicks",
                                  secondPattern: second, studyID: UUID(), fit: "Snug", direction: "Up")
            let config = trial.configuration
            XCTAssertEqual(config.durationSeconds, 8)
            XCTAssertEqual(config.expectedPattern(at: 0), "clicks")
            XCTAssertEqual(config.expectedPattern(at: 3.99999), "clicks")
            XCTAssertEqual(config.expectedPattern(at: 4), second)
            XCTAssertEqual(config.expectedPattern(at: 7.99999), second)
            XCTAssertNil(config.expectedPattern(at: 8))
            XCTAssertTrue(trial.accepts(report(trial)))
            var wrong = report(trial)
            wrong.hapticTimings?[8] = HapticRequestTiming(callbackElapsedSeconds: 4,
                requestElapsedSeconds: 4.001, oldPosition: 8, newPosition: 9,
                pattern: "wave", requestsHaptic: true)
            XCTAssertFalse(trial.accepts(wrong))
            var ordinary = config
            ordinary.secondPattern = nil
            XCTAssertFalse(ordinary.validationIssues.isEmpty)
        }
    }

    func testMigrationPreservesCompletedPairsAndRejectsPartialData() throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: dir) }
        let url = dir.appendingPathComponent("study.json")
        let initial = fixture()
        var data = try XCTUnwrap(JSONSerialization.jsonObject(with: JSONEncoder().encode(initial)) as? [String: Any])
        var pairs = try XCTUnwrap(data["pairs"] as? [[String: Any]])
        for i in 0..<8 {
            let runs = [UUID().uuidString, UUID().uuidString]
            pairs[i]["captures"] = runs
            pairs[i]["answers"] = ["Different", "A", "B", "Unsure"]
            for run in runs { try Data().write(to: dir.appendingPathComponent(run + ".json")) }
        }
        var partial = pairs
        partial[8]["captures"] = [UUID().uuidString]
        data["pairs"] = partial
        try JSONSerialization.data(withJSONObject: data).write(to: url)
        XCTAssertThrowsError(try BlindStudy.load(fingerprint: "new", in: dir))
        XCTAssertFalse(FileManager.default.fileExists(atPath: dir.appendingPathComponent("continuous.json").path))
        data["pairs"] = pairs
        let old = try JSONSerialization.data(withJSONObject: data)
        try old.write(to: url)
        var migrated = try XCTUnwrap(BlindStudy.load(fingerprint: "new", in: dir))
        XCTAssertEqual(migrated.legacy?.completed, 8)
        XCTAssertEqual(migrated.legacy?.fingerprint, "fixture")
        XCTAssertEqual(migrated.pairs.map(\.effects), initial.pairs.map(\.effects))
        XCTAssertEqual(migrated.trial?.number, 9)
        XCTAssertEqual(migrated.pairs[7].answers, ["Different", "A", "B", "Unsure"])
        XCTAssertEqual(try BlindStudy.load(fingerprint: "new", in: dir)?.trial?.number, 9)
        XCTAssertFalse(migrated.answer("Same"))
        XCTAssertThrowsError(try BlindStudy.load(fingerprint: "other", in: dir))
        XCTAssertEqual(try Data(contentsOf: url), old)
    }
}
