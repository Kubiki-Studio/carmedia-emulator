import DisplayPipeline
import Foundation

/// Owns the gRPC connections shared by all display windows and re-establishes them when the
/// emulator instance behind the serial changes (restart) or a channel is closed.
///
/// Frames and input use SEPARATE connections on purpose. The screenshot stream is high bandwidth
/// (hundreds of MB/s) and pins one NIO event loop; unary `sendTouch` calls sharing that connection
/// get starved once the frame stream saturates the loop — even their deadline timer can't fire —
/// so input silently dies mid-session. A dedicated input connection keeps touches on their own
/// event loop, independent of frame throughput.
final class DisplayBackend: @unchecked Sendable {
    let serial: String
    private let lock = NSLock()
    private var frame: EmulatorConnection?
    private var frameConnecting: Task<EmulatorConnection, Error>?
    private var input: EmulatorConnection?
    private var inputConnecting: Task<EmulatorConnection, Error>?

    init(serial: String) {
        self.serial = serial
    }

    /// Live connection for frame streams.
    func connection() async throws -> EmulatorConnection {
        try await obtain(keyPath: \.frame, inflight: \.frameConnecting)
    }

    /// Live connection dedicated to input, isolated from frame-stream load.
    func inputConnection() async throws -> EmulatorConnection {
        try await obtain(keyPath: \.input, inflight: \.inputConnecting)
    }

    private func obtain(
        keyPath: ReferenceWritableKeyPath<DisplayBackend, EmulatorConnection?>,
        inflight: ReferenceWritableKeyPath<DisplayBackend, Task<EmulatorConnection, Error>?>
    ) async throws -> EmulatorConnection {
        lock.lock()
        if let existing = self[keyPath: keyPath], Self.isStillRunning(existing.instance) {
            lock.unlock()
            return existing
        }
        if let pending = self[keyPath: inflight] {
            lock.unlock()
            return try await pending.value
        }
        let stale = self[keyPath: keyPath]
        self[keyPath: keyPath] = nil
        let serial = self.serial
        let task = Task<EmulatorConnection, Error> {
            stale?.close()
            return try await EmulatorConnection.connect(serial: serial)
        }
        self[keyPath: inflight] = task
        lock.unlock()
        do {
            let connection = try await task.value
            lock.lock()
            self[keyPath: keyPath] = connection
            self[keyPath: inflight] = nil
            lock.unlock()
            return connection
        } catch {
            lock.lock()
            self[keyPath: inflight] = nil
            lock.unlock()
            throw error
        }
    }

    /// Drops whichever connection points at `failed`; the next request reconnects it.
    func invalidate(_ failed: EmulatorConnection) {
        lock.lock()
        if frame === failed { frame = nil }
        if input === failed { input = nil }
        lock.unlock()
        failed.close()
    }

    func disconnect() {
        lock.lock()
        let connections = [frame, input].compactMap { $0 }
        let tasks = [frameConnecting, inputConnecting].compactMap { $0 }
        frame = nil; input = nil
        frameConnecting = nil; inputConnecting = nil
        lock.unlock()
        tasks.forEach { $0.cancel() }
        connections.forEach { $0.close() }
    }

    private static func isStillRunning(_ instance: EmulatorInstance) -> Bool {
        guard let live = try? EmulatorDiscovery.instance(serial: instance.adbSerial) else { return false }
        return live.pid == instance.pid
    }
}
