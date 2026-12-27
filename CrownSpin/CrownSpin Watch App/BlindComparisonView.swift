#if ENERGY_TESTING && BLIND_COMPARISON
import SwiftUI

/// All navigation and rating controls live outside the live scroll view.
struct BlindComparisonView: View {
    @State private var study: BlindStudy?
    @State private var active: BlindTrial?
    @State private var originalCrown: Bool?
    @State private var fit: String?
    @State private var confirmedBlock: Int?
    @State private var error = ""
    @State private var loaded = false
    @Environment(\.scenePhase) private var phase

    private var fingerprint: String {
        Bundle.main.infoDictionary?["EnergySourceFingerprint"] as? String ?? ""
    }

    var body: some View {
        Group {
            if let active {
                ContentView(blindTrial: active, blindFinished: finish)
            } else if !error.isEmpty {
                ScrollView {
                    Text(error)
                    Button("Retry") {
                        error = ""
                        resume()
                    }
                }
            } else if !loaded {
                ProgressView()
            } else if let study {
                nextStep(study)
            } else {
                setup
            }
        }
        .onAppear { if !loaded { resume() } }
        .onChange(of: phase) { _, next in
            if next == .background { confirmedBlock = nil }
        }
    }

    @ViewBuilder private var setup: some View {
        if let originalCrown {
            if let fit {
                choices("Turn direction", ["Up", "Down"]) { direction in
                    save(BlindStudy(fingerprint: fingerprint, crown: originalCrown,
                                    fit: fit, direction: direction))
                }
            } else {
                choices("Band fit", ["Snug", "Loose"]) { fit = $0 }
            }
        } else {
            choices("Crown Haptics now?", ["On", "Off"]) { originalCrown = $0 == "On" }
        }
    }

    @ViewBuilder private func nextStep(_ study: BlindStudy) -> some View {
        if let pair = study.current {
            let block = study.index / 8
            let setting = pair.crown ? "On" : "Off"
            if let trial = study.trial {
                if confirmedBlock != block {
                    ScrollView {
                        Text("Block \(block + 1) of 4").font(.headline)
                        Text("Check Crown Haptics in Settings → Sounds & Haptics.")
                        Text("Turn \(study.direction.lowercased()) · \(study.fit.lowercased()) fit")
                            .font(.footnote).foregroundStyle(.secondary)
                        Button("Confirm \(setting)") { confirmedBlock = block }
                            .buttonStyle(.borderedProminent)
                    }
                } else {
                    VStack(spacing: 5) {
                        Text("Pair \(trial.number) of 32").font(.headline)
                        Text("\(trial.pace.capitalized) · \(study.direction) · 15s")
                        Text("Crown Haptics \(setting)").font(.footnote).foregroundStyle(.secondary)
                        Button("Start \(trial.side)") { active = trial }
                            .buttonStyle(.borderedProminent)
                    }
                }
            } else {
                let question = pair.answers.count
                choices(BlindStudy.questions[question], BlindStudy.choices[question]) { answer in
                    var updated = study
                    if updated.answer(answer) { save(updated) }
                }
                .id(question)
            }
        } else if !study.restored {
            ScrollView {
                Text("All pairs saved").font(.headline)
                Text("Restore Crown Haptics to \(study.originalCrown ? "On" : "Off") in Settings.")
                Button("Restored") {
                    var updated = study
                    updated.confirmRestoration()
                    save(updated)
                }
            }
        } else {
            VStack {
                Image(systemName: "checkmark.circle").font(.largeTitle).foregroundStyle(.green)
                Text("Study complete").font(.headline)
                Text("Ready to collect on your Mac.").font(.footnote)
            }
        }
    }

    private func choices(_ title: String, _ values: [String],
                         select: @escaping (String) -> Void) -> some View {
        VStack(spacing: 6) {
            Text(title).font(.headline).minimumScaleFactor(0.75)
            if values.count == 4 {
                Grid(horizontalSpacing: 6, verticalSpacing: 6) {
                    ForEach([0, 2], id: \.self) { start in
                        GridRow {
                            ForEach(start..<(start + 2), id: \.self) { i in
                                Button(values[i]) { select(values[i]) }.minimumScaleFactor(0.65)
                            }
                        }
                    }
                }
            } else {
                ForEach(values, id: \.self) { value in
                    Button(value) { select(value) }
                }
            }
        }
        .controlSize(.small)
    }

    private func resume() {
        do {
            guard !fingerprint.isEmpty else { throw CocoaError(.fileReadCorruptFile) }
            study = try BlindStudy.load(fingerprint: fingerprint)
            loaded = true
        } catch {
            self.error = "Cannot resume this study. Collect the original session first."
        }
    }

    private func save(_ updated: BlindStudy) {
        do {
            try updated.save()
            study = updated
        } catch {
            self.error = "Could not save. Check Watch storage."
        }
    }

    private func finish(_ report: EnergyTestReport?, _ message: String) {
        guard active != nil, var updated = study else { return }
        active = nil
        guard let report else {
            error = message
            return
        }
        guard updated.capture(report) else {
            error = "Incomplete spin. Keep turning from the cue until the screen changes."
            return
        }
        save(updated)
    }
}
#endif
