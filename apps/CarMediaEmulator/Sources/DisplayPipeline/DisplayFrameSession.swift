import Foundation

public enum DisplaySessionState: Equatable, Sendable {
    case idle
    case connecting
    case streaming
    case reconnecting(attempt: Int, reason: String)
    case stopped
}

/// Owns the frame stream of one display: subscription lifecycle, copying frames into
/// presentable surfaces, keeping only the newest pending frame, and reconnecting.
///
/// Sessions are independent: each has its own stream, surface pool and diagnostics, so a
/// stalled or failed display never delays another one.
public final class DisplayFrameSession: @unchecked Sendable {
    public let display: Int
    public let diagnostics = DisplayDiagnostics()
    /// Newest prepared frame waiting for presentation.
    public let mailbox = LatestValueMailbox<FrameSurface>()

    private let source: FrameSource
    private let pool: FrameSurfacePool
    private let lock = NSLock()
    private var request: FrameRequest
    private var task: Task<Void, Never>?
    private var generation = 0
    private var state: DisplaySessionState = .idle
    private var frameHandler: (() -> Void)?
    private var stateHandler: ((DisplaySessionState) -> Void)?
    private var running = false
    private(set) public var framesReceived = 0
    private(set) public var duplicatesSkipped = 0
    private var lastFrameHash: UInt64?

    public init(display: Int, source: FrameSource, transport: FrameTransportKind, width: Int, height: Int, surfaceDepth: Int = 3) {
        self.display = display
        self.source = source
        pool = FrameSurfacePool(depth: surfaceDepth)
        request = FrameRequest(display: display, width: width, height: height, transport: transport)
    }

    deinit {
        stop()
    }

    public var currentState: DisplaySessionState {
        lock.lock(); defer { lock.unlock() }
        return state
    }

    public var currentRequest: FrameRequest {
        lock.lock(); defer { lock.unlock() }
        return request
    }

    /// Called on the transport thread whenever a new frame is waiting in `mailbox`.
    public func onFrame(_ handler: @escaping () -> Void) {
        lock.lock(); frameHandler = handler; lock.unlock()
    }

    public func onStateChange(_ handler: @escaping (DisplaySessionState) -> Void) {
        lock.lock(); stateHandler = handler; lock.unlock()
    }

    /// Starts streaming. Calling it while running is a no-op.
    public func start() {
        lock.lock()
        guard !running else { lock.unlock(); return }
        running = true
        lock.unlock()
        restart()
    }

    /// Stops the stream and releases surfaces; the session can be started again later.
    public func stop() {
        lock.lock()
        running = false
        generation += 1
        let task = self.task
        self.task = nil
        lock.unlock()
        task?.cancel()
        mailbox.removeAll()
        pool.drain()
        setState(.stopped)
    }

    /// Changes the requested frame size (window resize). Restarts the stream only when running
    /// and only when the size actually changed; the old subscription is cancelled first.
    public func updateFrameSize(width: Int, height: Int) {
        lock.lock()
        guard width > 0, height > 0, width != request.width || height != request.height else { lock.unlock(); return }
        request.width = width
        request.height = height
        let shouldRestart = running
        lock.unlock()
        if shouldRestart { restart() }
    }

    private func restart() {
        lock.lock()
        generation += 1
        lastFrameHash = nil
        let myGeneration = generation
        let previous = task
        let request = self.request
        lock.unlock()
        previous?.cancel()
        setState(.connecting)

        let newTask = Task.detached(priority: .userInteractive) { [weak self] in
            var attempt = 0
            while !Task.isCancelled {
                guard let self, self.isCurrent(myGeneration) else { return }
                do {
                    try await self.source.stream(request) { [weak self] frame in
                        self?.consume(frame, generation: myGeneration)
                    }
                } catch is CancellationError {
                    return
                } catch {
                    guard !Task.isCancelled, self.isCurrent(myGeneration) else { return }
                    attempt += 1
                    self.setState(.reconnecting(attempt: attempt, reason: error.localizedDescription))
                    let backoff = min(2.0, 0.25 * Double(attempt))
                    try? await Task.sleep(nanoseconds: UInt64(backoff * 1_000_000_000))
                }
            }
        }
        lock.lock()
        if generation == myGeneration { task = newTask } else { newTask.cancel() }
        lock.unlock()
    }

    private func consume(_ frame: ReceivedFrame, generation: Int) {
        guard isCurrent(generation) else { return }
        lock.lock()
        framesReceived += 1
        let firstFrame = framesReceived == 1 || state != .streaming
        lock.unlock()
        if firstFrame { setState(.streaming) }

        // Skip frames whose pixels are identical to the last presented one. The emulator keeps
        // streaming the last frame for a static display while another display animates; presenting
        // those would waste CPU and violate the no-redraw-of-unchanged-frame requirement.
        let hash = Self.hash(frame.pixels, byteCount: frame.byteCount)
        lock.lock()
        let duplicate = hash == lastFrameHash
        if duplicate { duplicatesSkipped += 1 } else { lastFrameHash = hash }
        lock.unlock()
        if duplicate { return }

        guard let surface = try? pool.acquire(width: frame.width, height: frame.height) else { return }
        surface.fill(from: frame.pixels, sourceBytesPerRow: frame.width * 4, rows: frame.height)
        surface.trace = FrameTrace(
            sequence: frame.sequence,
            generatedUnixMicroseconds: frame.generatedUnixMicroseconds,
            received: frame.received,
            prepared: MonotonicClock.now()
        )
        if !mailbox.post(surface) { diagnostics.recordReplaced() }
        lock.lock()
        let handler = frameHandler
        lock.unlock()
        handler?()
    }

    /// Marks a surface as shown; called by the presenter after handing it to Core Animation.
    public func markPresented(_ surface: FrameSurface) {
        guard var trace = surface.trace else { return }
        trace.presented = MonotonicClock.now()
        diagnostics.record(trace)
    }

    /// Fast content fingerprint (FNV-1a over 64-bit words) for duplicate-frame detection.
    static func hash(_ pointer: UnsafeRawPointer, byteCount: Int) -> UInt64 {
        var hash: UInt64 = 0xcbf29ce484222325
        let prime: UInt64 = 0x100000001b3
        let words = byteCount / 8
        let wordPtr = pointer.assumingMemoryBound(to: UInt64.self)
        var index = 0
        while index < words {
            hash = (hash ^ wordPtr[index]) &* prime
            index += 1
        }
        var tail = words * 8
        while tail < byteCount {
            hash = (hash ^ UInt64(pointer.load(fromByteOffset: tail, as: UInt8.self))) &* prime
            tail += 1
        }
        return hash
    }

    private func isCurrent(_ candidate: Int) -> Bool {
        lock.lock(); defer { lock.unlock() }
        return running && generation == candidate
    }

    private func setState(_ new: DisplaySessionState) {
        lock.lock()
        guard state != new else { lock.unlock(); return }
        state = new
        let handler = stateHandler
        lock.unlock()
        handler?(new)
    }
}
