import CoreGraphics
import EmulatorControlAPI
import Foundation

/// Delivers touch samples for one display to Android in order, coalescing backlog moves.
///
/// Pointer events arrive on the main thread; delivery runs on a private task so the UI
/// never waits on the transport. Only one `moved` sample is ever pending, while `began`,
/// `ended` and `cancelled` are always delivered.
public final class TouchInputRouter: @unchecked Sendable {
    public let display: Int
    private let sink: TouchSink
    private let lock = NSLock()
    private var queue = TouchSampleQueue()
    private var tracker = TouchGestureTracker()
    private var worker: Task<Void, Never>?
    private var waiter: CheckedContinuation<TouchSample?, Never>?
    private var stopped = false
    private var failureHandler: ((Error) -> Void)?
    private var sent = 0
    private var lastSent: TimeInterval = 0

    public init(display: Int, sink: TouchSink) {
        self.display = display
        self.sink = sink
        worker = Task.detached(priority: .userInteractive) { [weak self] in
            await self?.run()
        }
    }

    deinit {
        stop()
    }

    public var isGestureActive: Bool {
        lock.lock(); defer { lock.unlock() }
        return tracker.isActive
    }

    public var sentCount: Int {
        lock.lock(); defer { lock.unlock() }
        return sent
    }

    public var pendingCount: Int {
        lock.lock(); defer { lock.unlock() }
        return queue.count
    }

    public func onFailure(_ handler: @escaping (Error) -> Void) {
        lock.lock(); failureHandler = handler; lock.unlock()
    }

    public func pointerDown(at point: CGPoint, geometry: DisplayGeometry) {
        submit { tracker in tracker.pointerDown(at: point, geometry: geometry, timestamp: MonotonicClock.now()) }
    }

    public func pointerMoved(to point: CGPoint, geometry: DisplayGeometry) {
        submit { tracker in tracker.pointerMoved(to: point, geometry: geometry, timestamp: MonotonicClock.now()) }
    }

    public func pointerUp(at point: CGPoint, geometry: DisplayGeometry) {
        submit { tracker in tracker.pointerUp(at: point, geometry: geometry, timestamp: MonotonicClock.now()) }
    }

    /// Interrupts the active gesture (focus loss, window hidden, connection dropped).
    public func cancelGesture() {
        submit { tracker in tracker.cancel(timestamp: MonotonicClock.now()) }
    }

    /// Cancels any gesture, drops pending moves and stops the worker after the release is sent.
    public func stop() {
        lock.lock()
        guard !stopped else { lock.unlock(); return }
        stopped = true
        let cancel = tracker.cancel(timestamp: MonotonicClock.now())
        queue.removeAll()
        queue.enqueue(contentsOf: cancel)
        let waiter = self.waiter
        self.waiter = nil
        let next = waiter == nil ? nil : queue.dequeue()
        lock.unlock()
        waiter?.resume(returning: next)
    }

    private func submit(_ mutate: (inout TouchGestureTracker) -> [TouchSample]) {
        lock.lock()
        guard !stopped else { lock.unlock(); return }
        let samples = mutate(&tracker)
        queue.enqueue(contentsOf: samples)
        // Only wake the parked worker when there is an actual sample to hand it. A no-op submit
        // (an unchanged move, or a move/up outside an active gesture) enqueues nothing; waking the
        // worker with `nil` would make `run()` treat it as "stopped" and exit for good, killing all
        // further input. Leave the worker parked until a real sample arrives.
        var toResume: CheckedContinuation<TouchSample?, Never>?
        var next: TouchSample?
        if self.waiter != nil, let sample = queue.dequeue() {
            toResume = self.waiter
            self.waiter = nil
            next = sample
        }
        lock.unlock()
        if let toResume { toResume.resume(returning: next) }
    }

    /// Returns the next sample synchronously, or parks the worker until one arrives.
    private func nextSample(_ continuation: CheckedContinuation<TouchSample?, Never>) {
        lock.lock()
        if let sample = queue.dequeue() {
            lock.unlock()
            continuation.resume(returning: sample)
        } else if stopped {
            lock.unlock()
            continuation.resume(returning: nil)
        } else {
            waiter = continuation
            lock.unlock()
        }
    }

    private func recordSent() {
        lock.lock()
        sent += 1
        lastSent = MonotonicClock.now()
        lock.unlock()
    }

    private func currentFailureHandler() -> ((Error) -> Void)? {
        lock.lock(); defer { lock.unlock() }
        return failureHandler
    }

    private func run() async {
        while true {
            let next: TouchSample? = await withCheckedContinuation { continuation in
                nextSample(continuation)
            }
            guard let sample = next else { return }
            do {
                try await sink.send(Self.event(for: sample, display: display))
                recordSent()
            } catch {
                currentFailureHandler()?(error)
            }
        }
    }

    /// Builds the emulator touch event for one sample. Pressure 0 releases the contact.
    public static func event(for sample: TouchSample, display: Int) -> Android_Emulation_Control_TouchEvent {
        var touch = Android_Emulation_Control_Touch()
        touch.x = Int32(sample.point.x)
        touch.y = Int32(sample.point.y)
        touch.identifier = 0
        touch.expiration = .neverExpire
        switch sample.phase {
        case .began, .moved:
            touch.pressure = 1
        case .ended, .cancelled:
            touch.pressure = 0
        }
        var event = Android_Emulation_Control_TouchEvent()
        event.touches = [touch]
        event.display = Int32(display)
        return event
    }
}
