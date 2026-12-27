import XCTest

final class BlindStudyTests: XCTestCase {
    private func fixture(_ crown: Bool = true) -> BlindStudy {
        BlindStudy(fingerprint: "fixture", crown: crown, fit: "Snug", direction: "Up")
    }

    private func report(_ trial: BlindTrial, end: Double = 14, status: String = "completed") -> EnergyTestReport {
        var meta = trial.metadata
        meta.merge(["simulator": "false", "pickerPreviews": "0", "selectionPreviews": "0",
                    "sourceFingerprint": "fixture", "sourceRevision": "fixture", "hardwareModel": "fixture",
                    "watchOS": "fixture", "appBuild": "17", "displayMode": "ambient", "numberSystem": "decimal",
                    "menuHidden": "false", "builtSDK": "fixture",
                    "requestType": ["soft": "1", "wave": "1", "thud": "4"][trial.pattern] ?? "8"]) { _, new in new }
        let samples = [0, 15].map { t in
            EnergyTestSample(elapsedSeconds: Double(t), batteryLevel: 0.5, powerState: "unplugged",
                             scenePhase: "active", luminanceReduced: false, thermalState: 0,
                             scrollEvents: t, hapticRequests: t, replaySteps: 0)
        }
        var report = EnergyTestReport(schemaVersion: 1, runID: UUID().uuidString, startedAt: Date(),
                                      finishedAt: Date(), configuration: trial.configuration,
                                      metadata: meta, status: status, issues: [], samples: samples)
        report.hapticTimings = (0...14).map { i in
            let t = Double(i) * end / 14
            return HapticRequestTiming(callbackElapsedSeconds: t, requestElapsedSeconds: t + 0.001,
                                       oldPosition: i, newPosition: i + 1, pattern: trial.pattern, requestsHaptic: true)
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
            for side in ["A", "B"] {
                let trial = try XCTUnwrap(study.trial)
                XCTAssertEqual(trial.cue, "\(side) · Spin \(trial.pace)")
                XCTAssertEqual(trial.label, "Pair \(i) \(side)")
                XCTAssertFalse(study.answer("Same"))
                let capture = report(trial)
                if let export {
                    try encoder.encode(capture).write(to: export.appendingPathComponent(capture.runID + ".json"))
                }
                XCTAssertTrue(study.capture(capture))
                XCTAssertFalse(study.capture(capture))
                study = try JSONDecoder().decode(BlindStudy.self, from: JSONEncoder().encode(study))
            }
            for answer in ["Unsure", "No preference", "A", "Equal"] {
                XCTAssertNil(study.trial)
                XCTAssertFalse(study.answer("invalid"))
                XCTAssertTrue(study.answer(answer))
            }
            XCTAssertEqual(study.index, i)
        }
        XCTAssertNil(study.trial)
        XCTAssertFalse(study.answer("Same"))
        study.confirmRestoration()
        XCTAssertTrue(study.restored)
        if let export {
            try encoder.encode(study).write(to: export.appendingPathComponent("study.json"))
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
        XCTAssertEqual(study.trial?.side, "A")
    }
}
