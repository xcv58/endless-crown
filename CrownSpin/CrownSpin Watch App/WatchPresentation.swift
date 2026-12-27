/// Owns the main screen's mutually exclusive presentations.
struct WatchPresentation {
    enum Sheet: Hashable, Identifiable {
        case menu, effects

        var id: Self { self }
    }

    enum MenuPage: Hashable {
        case effects, numbers, statistics, guide, mode
        #if ENERGY_TESTING
        case energyTests
        #endif
    }

    // Only the menu owns a navigation stack. The long-press picker is a separate sheet.
    var menuPath: [MenuPage] = []

    private enum Phase {
        case idle
        case sheet(Sheet)
        case dismissingSheet(confirmReset: Bool)
        case confirmingReset
    }

    private var phase = Phase.idle

    var sheet: Sheet? {
        guard case let .sheet(sheet) = phase else { return nil }
        return sheet
    }

    var isConfirmingReset: Bool {
        if case .confirmingReset = phase { return true }
        return false
    }

    @discardableResult
    mutating func present(_ sheet: Sheet) -> Bool {
        guard case .idle = phase else { return false }
        phase = .sheet(sheet)
        return true
    }

    mutating func requestReset() {
        guard case .sheet(.menu) = phase, menuPath.isEmpty else { return }
        phase = .dismissingSheet(confirmReset: true)
    }

    mutating func dismissSheet() {
        guard case .sheet = phase else { return }
        phase = .dismissingSheet(confirmReset: false)
    }

    mutating func sheetDidDismiss() {
        // Leave the selected page visible throughout the sheet's dismissal.
        menuPath.removeAll()
        switch phase {
        case .dismissingSheet(confirmReset: true):
            phase = .confirmingReset
        case .dismissingSheet(confirmReset: false), .sheet:
            phase = .idle
        case .idle, .confirmingReset:
            break
        }
    }

    mutating func dismissReset() {
        guard case .confirmingReset = phase else { return }
        phase = .idle
    }
}
