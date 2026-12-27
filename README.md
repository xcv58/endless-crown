# Endless Crown

A quiet fidget for Apple Watch. Turn the Digital Crown in either direction and feel the clicks as you scroll through a list that never ends.

## Features

- Start with Clicks, try Soft for a lighter touch, or choose Thud for a firmer tap. Random changes the feel as you scroll.
- Choose Standard, Ambient, or Haptics Only to keep the numbers visible, dim the display, or fidget without looking.
- Pick up where you left off. Settings and statistics stay on your Watch.
- Open Endless Crown from your watch face and see your current number and haptic count with the complication.

## Usage

1. Rotate the Digital Crown to feel haptic feedback
2. Tap a number or the effect chip to cycle effects
3. Long-press a number or the effect chip to open the Effects picker
4. Double-tap a number or the effect chip to open the menu, which includes Statistics and Reset Counter
5. Choose **Mode** in the menu to select Standard, Ambient, or Haptics Only

Haptics Only hides the app's numbers and controls while preserving scrolling and haptic feedback. Tap the black view to reveal dim controls; the next scroll returns to black. The selected mode is saved, and existing Ambient or Standard (formerly High Contrast) preferences carry over. watchOS may still display its system clock. Battery savings have not been measured.

## Requirements

- watchOS 10.0+
- Apple Watch with Digital Crown

## Building

1. Open `CrownSpin.xcodeproj` in Xcode 15+
2. Select the `CrownSpin Watch App` scheme for simulator/device testing, or the `CrownSpin` scheme for App Store archives
3. Build and run

The public app name is Endless Crown. The Xcode project, schemes, bundle IDs, and targets still use CrownSpin internally so existing signing and App Store provisioning profiles remain valid.

For repeatable physical-Watch battery measurements, see [the energy-test harness](docs/energy-tests.md). Its controls and logging are enabled only in diagnostic builds with `ENERGY_TESTING`.

## Project Structure

```
CrownSpin/
├── CrownSpin Watch App/
│   ├── CrownSpinApp.swift      # App entry point
│   ├── ContentView.swift       # Main fidget view
│   ├── DisplayMode.swift       # Display modes and preference migration
│   ├── HapticPattern.swift     # Pattern definitions
│   ├── HapticStats.swift       # Local usage statistics
│   ├── CrownSpinComplication.swift # Complication widget
│   └── Assets.xcassets/        # App assets
├── CrownSpin Complication/    # WidgetKit extension entry point
├── CrownSpinTests/            # Unit tests
└── README.md
```

## Agentic Orchestration

This repository ships with a lightweight agent orchestrator inspired by the agent swarm workflow you outlined. Zoe lives in `.clawdbot/` and handles:

- Prompt synthesis from `README.md` and `AppStoreMetadata.md`.
- Tmux-based agent runs (Codex or Claude).
- Task tracking in `.clawdbot/active-tasks.json`.
- Monitoring (`check-agents.sh`) and cleanup (`cleanup-orphans.sh`).
- OpenClaw notifications when a task reaches your definition of done.

See `docs/agent-swarm.md` for documentation and command examples.

## License

MIT License
