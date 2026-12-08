import XCTest
@testable import DisplayPipeline

/// Scripted frame source: emits frames on demand, can fail, and records subscriptions.
final class ScriptedFrameSource: FrameSource, @unchecked Sendable {
    private let lock = NSLock()
    private var handlers: [Int: @Sendable (ReceivedFrame) -> Void] = [:]
    private var nextID = 0
    private(set) var requests: [FrameRequest] = []
    private(set) var activeSubscriptions = 0
    var failNextStart: Error?
    private var buffers: [Int: UnsafeMutableRawPointer] = [:]

    func stream(_ request: FrameRequest, handler: @escaping @Sendable (ReceivedFrame) -> Void) async throws {
        lock.lock()
        requests.append(request)
        if let failure = failNextStart {
            failNextStart = nil
            lock.unlock()
            throw failure
        }
        let id = nextID
        nextID += 1
        handlers[id] = handler
        activeSubscriptions += 1
        lock.unlock()
        defer {
            lock.lock()
            handlers[id] = nil
            activeSubscriptions -= 1
            lock.unlock()
        }
        while true {
            try Task.checkCancellation()
            try await Task.sleep(nanoseconds: 5_000_000)
        }
    }

    /// Emits a solid-colour frame to every active subscriber.
    func emit(sequence: UInt32, width: Int, height: Int, value: UInt8) {
        lock.lock()
        let handlers = Array(self.handlers.values)
        lock.unlock()
        let byteCount = width * height * 4
        let buffer = UnsafeMutableRawPointer.allocate(byteCount: byteCount, alignment: 16)
        memset(buffer, Int32(value), byteCount)
        let storage = ScriptedBuffer(buffer)
        let frame = ReceivedFrame(sequence: sequence, width: width, height: height, generatedUnixMicroseconds: MonotonicClock.unixMicroseconds(),
                                  received: MonotonicClock.now(), pixels: UnsafeRawPointer(buffer), byteCount: byteCount, storage: storage)
        handlers.forEach { $0(frame) }
    }

    var subscriptionCount: Int {
        lock.lock(); defer { lock.unlock() }
        return activeSubscriptions
    }
}

final class ScriptedBuffer {
    let pointer: UnsafeMutableRawPointer
    init(_ pointer: UnsafeMutableRawPointer) { self.pointer = pointer }
    deinit { pointer.deallocate() }
}

final class FrameSessionTests: XCTestCase {
    func waitUntil(_ timeout: TimeInterval = 2, _ condition: () -> Bool) -> Bool {
        let deadline = Date().addingTimeInterval(timeout)
        while Date() < deadline {
            if condition() { return true }
            Thread.sleep(forTimeInterval: 0.005)
        }
        return condition()
    }

    func testMailboxKeepsOnlyNewestPendingFrame() {
        let mailbox = LatestValueMailbox<Int>()
        XCTAssertTrue(mailbox.post(1))
        XCTAssertFalse(mailbox.post(2))
        XCTAssertFalse(mailbox.post(3))
        XCTAssertEqual(mailbox.take(), 3)
        XCTAssertNil(mailbox.take())
        XCTAssertEqual(mailbox.replacedCount, 2)
    }

    func testSlowPresenterSeesNewestFrameAndDiagnosticsCountReplacements() {
        let source = ScriptedFrameSource()
        let session = DisplayFrameSession(display: 0, source: source, transport: .grpc, width: 64, height: 36)
        var notifications = 0
        let lock = NSLock()
        session.onFrame { lock.lock(); notifications += 1; lock.unlock() }
        session.start()
        XCTAssertTrue(waitUntil { source.subscriptionCount == 1 })
        for sequence in 0..<5 { source.emit(sequence: UInt32(sequence), width: 64, height: 36, value: UInt8(sequence * 40)) }
        XCTAssertTrue(waitUntil { notifications == 5 })
        let presented = session.mailbox.take()
        XCTAssertNotNil(presented)
        XCTAssertEqual(presented?.trace?.sequence, 4)
        XCTAssertNil(session.mailbox.take(), "no backlog of stale frames")
        session.markPresented(presented!)
        let stats = session.diagnostics.statistics()
        XCTAssertEqual(stats.framesReplacedInMailbox, 4)
        XCTAssertEqual(session.currentState, .streaming)
        // The surface carries the pixels that were copied.
        presented!.surface.lock(options: .readOnly, seed: nil)
        XCTAssertEqual(presented!.surface.baseAddress.load(as: UInt8.self), 160)
        presented!.surface.unlock(options: .readOnly, seed: nil)
        session.stop()
        XCTAssertTrue(waitUntil { source.subscriptionCount == 0 })
    }

    func testResizeReplacesSubscriptionWithoutAccumulating() {
        let source = ScriptedFrameSource()
        let session = DisplayFrameSession(display: 1, source: source, transport: .sharedMemory, width: 100, height: 56)
        session.start()
        XCTAssertTrue(waitUntil { source.subscriptionCount == 1 })
        session.updateFrameSize(width: 200, height: 112)
        session.updateFrameSize(width: 200, height: 112) // no-op
        session.updateFrameSize(width: 300, height: 168)
        // Intermediate sizes may be skipped entirely when superseded before subscribing;
        // what matters is that exactly one subscription with the newest size remains.
        XCTAssertTrue(waitUntil { source.requests.last?.width == 300 && source.subscriptionCount == 1 })
        XCTAssertEqual(source.requests.first?.width, 100)
        XCTAssertLessThanOrEqual(source.requests.count, 3)
        XCTAssertEqual(source.requests.last?.transport, .sharedMemory)
        XCTAssertEqual(source.requests.last?.display, 1)
        session.stop()
        XCTAssertTrue(waitUntil { source.subscriptionCount == 0 })
    }

    func testFailureReconnectsAndReportsState() {
        let source = ScriptedFrameSource()
        source.failNextStart = URLError(.networkConnectionLost)
        let session = DisplayFrameSession(display: 0, source: source, transport: .grpc, width: 64, height: 36)
        var states: [DisplaySessionState] = []
        let lock = NSLock()
        session.onStateChange { state in lock.lock(); states.append(state); lock.unlock() }
        session.start()
        XCTAssertTrue(waitUntil(3) { source.subscriptionCount == 1 })
        lock.lock()
        let observed = states
        lock.unlock()
        XCTAssertEqual(observed.first, .connecting)
        XCTAssertTrue(observed.contains { if case .reconnecting(let attempt, _) = $0 { return attempt == 1 } else { return false } })
        source.emit(sequence: 0, width: 64, height: 36, value: 1)
        XCTAssertTrue(waitUntil { session.currentState == .streaming })
        session.stop()
        XCTAssertEqual(session.currentState, .stopped)
    }

    func testSessionsAreIndependent() {
        let slowSource = ScriptedFrameSource()
        let fastSource = ScriptedFrameSource()
        let slow = DisplayFrameSession(display: 0, source: slowSource, transport: .grpc, width: 64, height: 36)
        let fast = DisplayFrameSession(display: 1, source: fastSource, transport: .grpc, width: 64, height: 36)
        var fastFrames = 0
        let lock = NSLock()
        fast.onFrame { lock.lock(); fastFrames += 1; lock.unlock() }
        slow.start(); fast.start()
        XCTAssertTrue(waitUntil { slowSource.subscriptionCount == 1 && fastSource.subscriptionCount == 1 })
        // The slow display never produces a frame; the fast one keeps flowing with distinct content.
        for sequence in 0..<30 { fastSource.emit(sequence: UInt32(sequence), width: 64, height: 36, value: UInt8(10 + sequence)) }
        XCTAssertTrue(waitUntil { fastFrames == 30 })
        XCTAssertEqual(slow.currentState, .connecting)
        XCTAssertEqual(fast.currentState, .streaming)
        slow.stop()
        XCTAssertTrue(waitUntil { slowSource.subscriptionCount == 0 })
        XCTAssertEqual(fastSource.subscriptionCount, 1, "closing one session leaves the other untouched")
        fast.stop()
    }

    func testIdenticalFramesAreDeduplicated() {
        let source = ScriptedFrameSource()
        let session = DisplayFrameSession(display: 0, source: source, transport: .grpc, width: 64, height: 36)
        var notifications = 0
        let lock = NSLock()
        session.onFrame { lock.lock(); notifications += 1; lock.unlock() }
        session.start()
        XCTAssertTrue(waitUntil { source.subscriptionCount == 1 })
        // Same content repeated: only the first should be presented.
        for sequence in 0..<20 { source.emit(sequence: UInt32(sequence), width: 64, height: 36, value: 99) }
        XCTAssertTrue(waitUntil { session.duplicatesSkipped == 19 })
        lock.lock(); let seen = notifications; lock.unlock()
        XCTAssertEqual(seen, 1, "identical frames must not be redrawn")
        // A different frame is presented again.
        source.emit(sequence: 20, width: 64, height: 36, value: 100)
        XCTAssertTrue(waitUntil { notifications == 2 })
        session.stop()
    }

    func testDiagnosticsPercentilesAndDroppedSequences() {
        let diagnostics = DisplayDiagnostics()
        var time = 100.0
        for sequence in [0, 1, 2, 4, 5, 8] as [UInt32] {
            time += 1.0 / 60
            diagnostics.record(FrameTrace(sequence: sequence, generatedUnixMicroseconds: MonotonicClock.unixMicroseconds(), received: time - 0.002, prepared: time - 0.001, presented: time))
        }
        let stats = diagnostics.statistics()
        XCTAssertEqual(stats.framesPresented, 6)
        XCTAssertEqual(stats.framesDropped, 3)
        XCTAssertEqual(stats.uniqueFramesPerSecond, 60, accuracy: 0.5)
        XCTAssertEqual(stats.presentIntervalP95, 1.0 / 60, accuracy: 0.001)
        XCTAssertEqual(DisplayDiagnostics.percentile([1, 2, 3, 4], 0.5), 2.5)
        XCTAssertEqual(DisplayDiagnostics.percentile([], 0.5), 0)
    }
}
