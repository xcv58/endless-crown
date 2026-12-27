import XCTest

final class WatchInteractionTests: XCTestCase {
    func testBackKeepsMenuPresentedAndSelectionClosesTheEntireSheet() {
        let pages: [WatchPresentation.MenuPage] = [.effects, .numbers, .statistics, .guide, .mode]
        for page in pages {
            var presentation = WatchPresentation()
            XCTAssertTrue(presentation.present(.menu))
            presentation.menuPath.append(page)
            XCTAssertEqual(presentation.sheet, .menu)
            XCTAssertFalse(presentation.present(.effects))
            presentation.menuPath.removeLast()
            XCTAssertEqual(presentation.sheet, .menu)
            presentation.menuPath.append(page)
            presentation.dismissSheet()
            XCTAssertNil(presentation.sheet)
            XCTAssertEqual(presentation.menuPath, [page])
            presentation.sheetDidDismiss()
            XCTAssertTrue(presentation.menuPath.isEmpty)
            XCTAssertTrue(presentation.present(.menu))
        }
    }

    func testLongPressPickerClosesWithoutOpeningMenu() {
        var presentation = WatchPresentation()
        XCTAssertTrue(presentation.present(.effects))
        XCTAssertTrue(presentation.menuPath.isEmpty)
        presentation.dismissSheet()
        presentation.sheetDidDismiss()
        XCTAssertNil(presentation.sheet)
        XCTAssertTrue(presentation.present(.menu))
    }

    func testResetConfirmationFollowsMenuDismissal() {
        var presentation = WatchPresentation()
        presentation.present(.menu)
        presentation.requestReset()
        XCTAssertFalse(presentation.isConfirmingReset)
        presentation.sheetDidDismiss()
        XCTAssertTrue(presentation.isConfirmingReset)
        XCTAssertFalse(presentation.present(.effects))
        presentation.dismissReset()
        XCTAssertTrue(presentation.present(.effects))
        presentation.dismissSheet()
        XCTAssertFalse(presentation.present(.menu))
        presentation.sheetDidDismiss()
        XCTAssertTrue(presentation.present(.menu))
    }

    func testStartupAndRecenteringDoNotProduceScrollInput() {
        var state = CrownScrollState(center: 500)
        XCTAssertNil(state.receivedPosition(499))
        state.initialPositionDidSettle()
        XCTAssertNil(state.receivedPosition(499))
        XCTAssertEqual(state.receivedPosition(99), 99)
        state.beganScrolling()
        state.recentered(at: 500)
        XCTAssertNil(state.receivedPosition(500))
        XCTAssertTrue(state.isScrolling)
        XCTAssertEqual(state.receivedPosition(501), 501)
    }

    func testIdleAndDisappearanceEndTheCurrentBurst() {
        var state = CrownScrollState(center: 500)
        state.initialPositionDidSettle()
        state.beganScrolling()
        state.becameIdle()
        XCTAssertEqual(state.phase, .idle)
        state.beganScrolling()
        state.leftScreen()
        state.becameIdle()
        XCTAssertEqual(state.phase, .positioning)
        XCTAssertNil(state.receivedPosition(499))
    }
}
