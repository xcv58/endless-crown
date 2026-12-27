import SwiftUI

@main
struct CrownSpinApp: App {
    var body: some Scene {
        WindowGroup {
            #if ENERGY_TESTING && BLIND_COMPARISON
            BlindComparisonView()
            #else
            ContentView()
            #endif
        }
    }
}
