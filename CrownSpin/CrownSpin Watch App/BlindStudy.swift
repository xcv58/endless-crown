#if ENERGY_TESTING && BLIND_COMPARISON
import Foundation

/// The mapping stays in the local study file. Only the cue is rendered on the Watch.
struct BlindTrial {
    let number: Int
    let pace: String
    let crown: Bool
    let pattern: String
    let secondPattern: String
    let studyID: UUID
    let fit: String
    let direction: String

    var cue: String { "Spin \(pace)" }
    var label: String { "Pair \(number)" }

    var configuration: EnergyTestConfiguration {
        var config = EnergyTestConfiguration()
        config.label = label
        config.durationSeconds = 8
        config.secondPattern = secondPattern
        config.captureHapticTiming = true
        config.pattern = pattern
        config.conditions = "\(pace) · Crown Haptics \(crown ? "on" : "off") · \(fit) · \(direction)"
        return config
    }

    var metadata: [String: String] {
        ["studyID": studyID.uuidString, "comparisonTrial": label,
         "inputDriver": "manual-crown-blind-v2", "diagnosticPurpose": "haptic-timing-only",
         "pace": pace, "crownHaptics": crown ? "on" : "off", "fit": fit, "direction": direction]
    }

    func accepts(_ report: EnergyTestReport) -> Bool {
        guard report.validationIssues.isEmpty, report.configuration.pattern == pattern,
              report.configuration.secondPattern == secondPattern,
              report.configuration.label == label, report.configuration.scenario == .manual,
              report.configuration.durationSeconds == configuration.durationSeconds,
              report.configuration.captureHapticTiming == true,
              metadata.allSatisfy({ report.metadata[$0.key] == $0.value }),
              report.metadata["pickerPreviews"] == "0", report.metadata["selectionPreviews"] == "0",
              let last = report.samples.last, last.scrollEvents == last.hapticRequests, last.replaySteps == 0,
              let timings = report.hapticTimings, let first = timings.first, let end = timings.last
        else { return false }
        // Both halves must have input. An idle break across the switch invalidates the pair too.
        let aCount = timings.prefix { $0.callbackElapsedSeconds < 4 }.count
        return aCount >= 3 && timings.count - aCount >= 3 &&
            first.callbackElapsedSeconds == 0 && end.callbackElapsedSeconds >= 6.5 &&
            abs(last.elapsedSeconds - 8) <= 0.5 &&
            zip(timings, timings.dropFirst()).allSatisfy { $1.callbackElapsedSeconds - $0.callbackElapsedSeconds <= 1.5 }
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
    static let choices = ["Same", "Different", "Unsure"]

    struct Legacy: Codable {
        let fingerprint: String
        let completed: Int
    }

    let id: UUID
    private(set) var legacy: Legacy?
    private(set) var fingerprint: String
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

    var index: Int { pairs.firstIndex { $0.answers.isEmpty } ?? pairs.count }
    var current: Pair? { index < pairs.count ? pairs[index] : nil }
    var trial: BlindTrial? {
        guard let pair = current, pair.captures.isEmpty else { return nil }
        return BlindTrial(number: index + 1, pace: pair.pace, crown: pair.crown,
                          pattern: pair.effects[0], secondPattern: pair.effects[1],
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
        guard let pair = current, pair.captures.count == 1,
              Self.choices.contains(value) else { return false }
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

    func save(in folder: URL? = nil) throws {
        let file = try (folder ?? Self.directory()).appendingPathComponent("continuous.json")
        try JSONEncoder().encode(self).write(to: file, options: .atomic)
    }

    static func load(fingerprint: String, in folder: URL? = nil) throws -> Self? {
        let root = try folder ?? directory()
        let file = root.appendingPathComponent("continuous.json")
        let original = root.appendingPathComponent("study.json")
        let migrating = !FileManager.default.fileExists(atPath: file.path)
        if migrating && !FileManager.default.fileExists(atPath: original.path) { return nil }
        var study = try JSONDecoder().decode(Self.self, from: Data(contentsOf: migrating ? original : file))
        if migrating {
            // Only migrate at a pair boundary. A partially answered pair must never count as complete.
            guard study.legacy == nil, !study.fingerprint.isEmpty,
                  study.pairs.dropFirst(study.index).allSatisfy({ $0.captures.isEmpty && $0.answers.isEmpty })
            else { throw CocoaError(.fileReadCorruptFile) }
            study.legacy = Legacy(fingerprint: study.fingerprint, completed: study.index)
            study.fingerprint = fingerprint
        }
        let prefix = study.legacy?.completed ?? 0
        guard study.fingerprint == fingerprint, study.pairs.count == 32,
              (0...study.index).contains(prefix), !study.restored || study.index == 32,
              study.pairs.enumerated().allSatisfy({ i, pair in
                  guard comparisons.contains(where: { pair.effects == $0 || pair.effects == Array($0.reversed()) })
                  else { return false }
                  if i < prefix { return pair.captures.count == 2 && pair.answers.count == 4 }
                  if i < study.index {
                      return pair.captures.count == 1 && pair.answers.count == 1 && choices.contains(pair.answers[0])
                  }
                  return pair.answers.isEmpty && (i == study.index ? pair.captures.count <= 1 : pair.captures.isEmpty)
              }) else { throw CocoaError(.fileReadCorruptFile) }
        if migrating {
            for run in study.pairs.prefix(prefix).flatMap(\.captures) {
                guard FileManager.default.fileExists(atPath: root.appendingPathComponent(run.uuidString + ".json").path)
                else { throw CocoaError(.fileReadCorruptFile) }
            }
            try study.save(in: root)
        }
        return study
    }
}
#endif
