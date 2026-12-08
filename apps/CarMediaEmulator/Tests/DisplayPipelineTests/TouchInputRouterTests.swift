import EmulatorControlAPI
import XCTest
@testable import DisplayPipeline

/// Records events in delivery order and can be made slow or failing.
final class RecordingTouchSink: TouchSink, @unchecked Sendable {
    private let lock = NSLock()
    private(set) var events: [Android_Emulation_Control_TouchEvent] = []
    var delayNanoseconds: UInt64 = 0
    var failure: Error?
    let delivered = DispatchSemaphore(value: 0)

    func send(_ event: Android_Emulation_Control_TouchEvent) async throws {
        if delayNanoseconds > 0 { try await Task.sleep(nanoseconds: delayNanoseconds) }
        if let failure { throw failure }
        lock.lock(); events.append(event); lock.unlock()
        delivered.signal()
    }

    func waitForEvents(_ count: Int, timeout: TimeInterval = 2) -> Bool {
        let deadline = Date().addingTimeInterval(timeout)
        while Date() < deadline {
            lock.lock(); let current = events.count; lock.unlock()
            if current >= count { return true }
            Thread.sleep(forTimeInterval: 0.005)
        }
        return false
    }

    var phases: [String] {
        lock.lock(); defer { lock.unlock() }
        return events.map { $0.touches.first!.pressure > 0 ? "down(\($0.touches.first!.x),\($0.touches.first!.y))" : "up(\($0.touches.first!.x),\($0.touches.first!.y))" }
    }
}

final class TouchInputRouterTests: XCTestCase {
    private let geometry = DisplayGeometry(pixelSize: CGSize(width: 2880, height: 1620), bounds: CGRect(x: 0, y: 0, width: 1160, height: 675), bezel: 14, topInset: 34)
    private var inside: CGPoint { CGPoint(x: geometry.contentRect.midX, y: geometry.contentRect.midY) }

    /// Regression: a no-op submit (a move/up outside an active gesture, or an unchanged move) that
    /// arrives while the worker is parked must not kill the worker. Previously it woke the worker
    /// with `nil`, which `run()` treated as "stopped", exiting for good and freezing all later input.
    func testNoOpSubmitWhileParkedDoesNotKillWorker() {
        let sink = RecordingTouchSink()
        let router = TouchInputRouter(display: 0, sink: sink)
        // First gesture: delivered, then the worker loops and parks (queue empty).
        router.pointerDown(at: inside, geometry: geometry)
        router.pointerUp(at: inside, geometry: geometry)
        XCTAssertTrue(sink.waitForEvents(2), "first click not delivered")
        Thread.sleep(forTimeInterval: 0.1) // let the worker park

        // Poison: a move with no active gesture produces zero samples -> a no-op submit.
        router.pointerMoved(to: inside, geometry: geometry)
        Thread.sleep(forTimeInterval: 0.05)

        // A brand-new gesture must still be delivered.
        let p2 = CGPoint(x: geometry.contentRect.midX + 80, y: geometry.contentRect.midY + 40)
        router.pointerDown(at: p2, geometry: geometry)
        router.pointerUp(at: p2, geometry: geometry)
        XCTAssertTrue(sink.waitForEvents(4), "input died after a no-op submit: worker exited")
        router.stop()
    }

    func testClickIsDeliveredInOrderToTheRightDisplay() {
        let sink = RecordingTouchSink()
        let router = TouchInputRouter(display: 1, sink: sink)
        router.pointerDown(at: inside, geometry: geometry)
        router.pointerUp(at: inside, geometry: geometry)
        XCTAssertTrue(sink.waitForEvents(2))
        XCTAssertEqual(sink.phases, ["down(1440,810)", "up(1440,810)"])
        XCTAssertEqual(sink.events.map(\.display), [1, 1])
        router.stop()
    }

    func testSlowTransportCoalescesMovesButKeepsBeginAndEnd() {
        let sink = RecordingTouchSink()
        sink.delayNanoseconds = 30_000_000
        let router = TouchInputRouter(display: 0, sink: sink)
        router.pointerDown(at: inside, geometry: geometry)
        for step in 1...40 {
            router.pointerMoved(to: CGPoint(x: inside.x + CGFloat(step), y: inside.y), geometry: geometry)
        }
        router.pointerUp(at: CGPoint(x: inside.x + 40, y: inside.y), geometry: geometry)
        let deadline = Date().addingTimeInterval(3)
        while router.pendingCount > 0 || router.isGestureActive, Date() < deadline { Thread.sleep(forTimeInterval: 0.01) }
        XCTAssertTrue(sink.waitForEvents(3))
        Thread.sleep(forTimeInterval: 0.1)
        let phases = sink.phases
        XCTAssertTrue(phases.first!.hasPrefix("down(1440,"))
        XCTAssertTrue(phases.last!.hasPrefix("up("))
        XCTAssertLessThan(phases.count, 42, "backlog moves must be coalesced")
        XCTAssertGreaterThanOrEqual(phases.count, 3)
        router.stop()
    }

    func testStopReleasesActiveContact() {
        let sink = RecordingTouchSink()
        let router = TouchInputRouter(display: 2, sink: sink)
        router.pointerDown(at: inside, geometry: geometry)
        XCTAssertTrue(sink.waitForEvents(1))
        router.stop()
        XCTAssertTrue(sink.waitForEvents(2))
        XCTAssertEqual(sink.events.last?.touches.first?.pressure, 0)
        // Nothing after stop is accepted.
        router.pointerDown(at: inside, geometry: geometry)
        Thread.sleep(forTimeInterval: 0.05)
        XCTAssertEqual(sink.events.count, 2)
    }

    func testCancelGestureSendsReleaseAndFailuresAreReported() {
        let sink = RecordingTouchSink()
        let router = TouchInputRouter(display: 0, sink: sink)
        router.pointerDown(at: inside, geometry: geometry)
        router.cancelGesture()
        XCTAssertTrue(sink.waitForEvents(2))
        XCTAssertEqual(sink.events.last?.touches.first?.pressure, 0)
        XCTAssertFalse(router.isGestureActive)

        let failed = expectation(description: "failure reported")
        let reported = NSLock()
        var alreadyReported = false
        router.onFailure { _ in
            reported.lock(); defer { reported.unlock() }
            guard !alreadyReported else { return }
            alreadyReported = true
            failed.fulfill()
        }
        sink.failure = URLError(.cannotConnectToHost)
        router.pointerDown(at: inside, geometry: geometry)
        wait(for: [failed], timeout: 2)
        router.onFailure { _ in }
        router.stop()
    }
}
