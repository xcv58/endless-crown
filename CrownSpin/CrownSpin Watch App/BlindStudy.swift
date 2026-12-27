#if ENERGY_TESTING && BLIND_COMPARISON
import Foundation

/// The mapping stays in the local study file. Only the cue is rendered on the Watch.
struct BlindTrial {
    let number: Int
    let side: String
    let pace: String
    let crown: Bool
    let pattern: String
    let studyID: UUID
    let fit: String
    let direction: String

    var cue: String { "\(side) · Spin \(pace)" }
    var label: String { "Pair \(number) \(side)" }

    var configuration: EnergyTestConfiguration {
        var config = EnergyTestConfiguration()
        config.label = label
        config.durationSeconds = 15
        config.captureHapticTiming = true
        config.pattern = pattern
        config.conditions = "\(pace) · Crown Haptics \(crown ? "on" : "off") · \(fit) · \(direction)"
        return config
    }

    var metadata: [String: String] {
        ["studyID": studyID.uuidString, "comparisonTrial": label,
         "inputDriver": "manual-crown-blind-v1", "diagnosticPurpose": "haptic-timing-only",
         "pace": pace, "crownHaptics": crown ? "on" : "off", "fit": fit, "direction": direction]
    }

    func accepts(_ report: EnergyTestReport) -> Bool {
        guard report.validationIssues.isEmpty, report.configuration.pattern == pattern,
              report.configuration.label == label, report.configuration.scenario == .manual,
              report.configuration.durationSeconds == configuration.durationSeconds,
              report.configuration.captureHapticTiming == true,
              metadata.allSatisfy({ report.metadata[$0.key] == $0.value }),
              report.metadata["pickerPreviews"] == "0", report.metadata["selectionPreviews"] == "0",
              let last = report.samples.last, last.scrollEvents == last.hapticRequests, last.replaySteps == 0,
              let timings = report.hapticTimings, let first = timings.first, let end = timings.last
        else { return false }
        // Reject an accidental flick, a late start or stopping well before the end.
        return timings.count >= 5 && first.callbackElapsedSeconds <= 3 &&
            end.requestElapsedSeconds >= last.elapsedSeconds - 3
    }
}

struct BlindStudy: Codable {
    struct Pair: Codable {
        let pace: String
        let crown: Bool
        let effects: [String]
        var captures: [UUID] = []
        var answers: [String] = []
    }

    static let comparisons = [["clicks", "clicks"], ["clicks", "waltz"],
                              ["soft", "wave"], ["clicks", "thud"]]
    static let questions = ["Did they feel alike?", "Which felt better?", "Which felt denser?", "More gaps?"]
    static let choices = [["Same", "Different", "Unsure"], ["A", "B", "No preference"],
                          ["A", "B", "Equal", "Unsure"], ["A", "B", "Equal", "Unsure"]]

    let id: UUID
    let fingerprint: String
    let originalCrown: Bool
    let fit: String
    let direction: String
    private(set) var pairs: [Pair]
    private(set) var restored = false

    init(fingerprint: String, crown: Bool, fit: String, direction: String) {
        id = UUID()
        self.fingerprint = fingerprint
        originalCrown = crown
        self.fit = fit
        self.direction = direction
        pairs = []
        // Change one condition per block boundary. Each block has both AB and BA.
        for (setting, pace) in [(crown, "slow"), (crown, "fast"), (!crown, "fast"), (!crown, "slow")] {
            var block: [Pair] = []
            for pair in Self.comparisons {
                for order in [pair, Array(pair.reversed())] {
                    block.append(Pair(pace: pace, crown: setting, effects: order))
                }
            }
            pairs += block.shuffled()
        }
    }

    var index: Int { pairs.firstIndex { $0.answers.count < Self.questions.count } ?? pairs.count }
    var current: Pair? { index < pairs.count ? pairs[index] : nil }
    var trial: BlindTrial? {
        guard let pair = current, pair.captures.count < 2 else { return nil }
        return BlindTrial(number: index + 1, side: pair.captures.isEmpty ? "A" : "B",
                          pace: pair.pace, crown: pair.crown, pattern: pair.effects[pair.captures.count],
                          studyID: id, fit: fit, direction: direction)
    }

    mutating func capture(_ report: EnergyTestReport) -> Bool {
        guard let trial, trial.accepts(report), report.metadata["sourceFingerprint"] == fingerprint,
              let run = UUID(uuidString: report.runID),
              !pairs.contains(where: { $0.captures.contains(run) }) else { return false }
        pairs[index].captures.append(run)
        return true
    }

    mutating func answer(_ value: String) -> Bool {
        guard let pair = current, pair.captures.count == 2,
              Self.choices[pair.answers.count].contains(value) else { return false }
        pairs[index].answers.append(value)
        return true
    }

    mutating func confirmRestoration() {
        if current == nil { restored = true }
    }

    static func directory() throws -> URL {
        let documents = try FileManager.default.url(for: .documentDirectory, in: .userDomainMask,
                                                    appropriateFor: nil, create: true)
        let directory = documents.appendingPathComponent("BlindCrown", isDirectory: true)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        return directory
    }

    func save() throws {
        let file = try Self.directory().appendingPathComponent("study.json")
        try JSONEncoder().encode(self).write(to: file, options: .atomic)
    }

    static func load(fingerprint: String) throws -> Self? {
        let file = try directory().appendingPathComponent("study.json")
        guard FileManager.default.fileExists(atPath: file.path) else { return nil }
        let study = try JSONDecoder().decode(Self.self, from: Data(contentsOf: file))
        guard study.fingerprint == fingerprint, study.pairs.count == 32,
              study.pairs.allSatisfy({ pair in
                  pair.captures.count <= 2 && pair.answers.count <= questions.count &&
                  (pair.answers.isEmpty || pair.captures.count == 2) &&
                  comparisons.contains(where: { pair.effects == $0 || pair.effects == Array($0.reversed()) })
              }) else { throw CocoaError(.fileReadCorruptFile) }
        return study
    }
}
#endif
