import XCTest
@testable import DisplayPipeline

final class TouchGestureTests: XCTestCase {
    private let geometry = DisplayGeometry(pixelSize: CGSize(width: 2880, height: 1620), bounds: CGRect(x: 0, y: 0, width: 1160, height: 675), bezel: 14, topInset: 34)
    private var inside: CGPoint { CGPoint(x: geometry.contentRect.midX, y: geometry.contentRect.midY) }

    func testClickProducesBeganThenEnded() {
        var tracker = TouchGestureTracker()
        let down = tracker.pointerDown(at: inside, geometry: geometry, timestamp: 1)
        let up = tracker.pointerUp(at: inside, geometry: geometry, timestamp: 2)
        XCTAssertEqual(down.map(\.phase), [.began])
        XCTAssertEqual(up.map(\.phase), [.ended])
        XCTAssertEqual(down[0].point, CGPoint(x: 1440, y: 810))
        XCTAssertEqual(up[0].sequence, down[0].sequence + 1)
        XCTAssertFalse(tracker.isActive)
    }

    func testDragStreamsMovesInOrderAndEndsAtReleasePoint() {
        var tracker = TouchGestureTracker()
        _ = tracker.pointerDown(at: inside, geometry: geometry, timestamp: 1)
        var phases: [TouchPhase] = []
        var lastX: CGFloat = 0
        for step in 1...10 {
            let point = CGPoint(x: inside.x + CGFloat(step) * 10, y: inside.y)
            let samples = tracker.pointerMoved(to: point, geometry: geometry, timestamp: Double(step))
            phases += samples.map(\.phase)
            if let last = samples.last { XCTAssertGreaterThan(last.point.x, lastX); lastX = last.point.x }
        }
        XCTAssertEqual(phases, Array(repeating: .moved, count: 10))
        let up = tracker.pointerUp(at: CGPoint(x: inside.x + 200, y: inside.y), geometry: geometry, timestamp: 11)
        XCTAssertEqual(up.map(\.phase), [.moved, .ended])
        XCTAssertEqual(up[0].point, up[1].point)
    }

    func testMoveWithoutPressIsIgnoredAndPressOutsideDoesNotStart() {
        var tracker = TouchGestureTracker()
        XCTAssertTrue(tracker.pointerMoved(to: inside, geometry: geometry, timestamp: 1).isEmpty)
        XCTAssertTrue(tracker.pointerUp(at: inside, geometry: geometry, timestamp: 2).isEmpty)
        XCTAssertTrue(tracker.pointerDown(at: CGPoint(x: 1, y: 1), geometry: geometry, timestamp: 3).isEmpty)
        XCTAssertFalse(tracker.isActive)
    }

    func testLeavingFramebufferReleasesAtTheEdge() {
        var tracker = TouchGestureTracker()
        _ = tracker.pointerDown(at: inside, geometry: geometry, timestamp: 1)
        let outside = CGPoint(x: geometry.contentRect.maxX + 40, y: inside.y)
        let samples = tracker.pointerMoved(to: outside, geometry: geometry, timestamp: 2)
        XCTAssertEqual(samples.map(\.phase), [.moved, .ended])
        XCTAssertEqual(samples.last?.point.x, 2879)
        XCTAssertFalse(tracker.isActive)
        // Further motion and the eventual mouse-up do nothing.
        XCTAssertTrue(tracker.pointerMoved(to: inside, geometry: geometry, timestamp: 3).isEmpty)
        XCTAssertTrue(tracker.pointerUp(at: inside, geometry: geometry, timestamp: 4).isEmpty)
    }

    func testCancelReleasesActiveContactOnce() {
        var tracker = TouchGestureTracker()
        _ = tracker.pointerDown(at: inside, geometry: geometry, timestamp: 1)
        XCTAssertEqual(tracker.cancel(timestamp: 2).map(\.phase), [.cancelled])
        XCTAssertTrue(tracker.cancel(timestamp: 3).isEmpty)
        XCTAssertTrue(tracker.pointerUp(at: inside, geometry: geometry, timestamp: 4).isEmpty)
    }

    func testSecondPressWithoutReleaseCancelsPreviousGesture() {
        var tracker = TouchGestureTracker()
        _ = tracker.pointerDown(at: inside, geometry: geometry, timestamp: 1)
        let again = tracker.pointerDown(at: inside, geometry: geometry, timestamp: 2)
        XCTAssertEqual(again.map(\.phase), [.cancelled, .began])
    }

    func testQueueCoalescesOnlyConsecutiveMoves() {
        var queue = TouchSampleQueue()
        func sample(_ phase: TouchPhase, _ x: CGFloat, _ sequence: Int) -> TouchSample {
            TouchSample(phase: phase, point: CGPoint(x: x, y: 0), sequence: sequence, timestamp: 0)
        }
        queue.enqueue(sample(.began, 0, 1))
        queue.enqueue(sample(.moved, 1, 2))
        queue.enqueue(sample(.moved, 2, 3))
        queue.enqueue(sample(.moved, 3, 4))
        queue.enqueue(sample(.ended, 3, 5))
        queue.enqueue(sample(.began, 5, 6))
        queue.enqueue(sample(.cancelled, 5, 7))
        var drained: [TouchSample] = []
        while let next = queue.dequeue() { drained.append(next) }
        XCTAssertEqual(drained.map(\.phase), [.began, .moved, .ended, .began, .cancelled])
        XCTAssertEqual(drained[1].point.x, 3, "the newest move replaces the older pending ones")
        XCTAssertEqual(drained.map(\.sequence), [1, 4, 5, 6, 7])
    }

    func testTouchEventEncodingUsesPressureForRelease() {
        let began = TouchInputRouter.event(for: TouchSample(phase: .began, point: CGPoint(x: 10, y: 20), sequence: 1, timestamp: 0), display: 1)
        XCTAssertEqual(began.display, 1)
        XCTAssertEqual(began.touches.first?.x, 10)
        XCTAssertEqual(began.touches.first?.y, 20)
        XCTAssertEqual(began.touches.first?.pressure, 1)
        XCTAssertEqual(began.touches.first?.expiration, .neverExpire)
        let cancelled = TouchInputRouter.event(for: TouchSample(phase: .cancelled, point: CGPoint(x: 10, y: 20), sequence: 2, timestamp: 0), display: 2)
        XCTAssertEqual(cancelled.touches.first?.pressure, 0)
        XCTAssertEqual(cancelled.display, 2)
    }
}
