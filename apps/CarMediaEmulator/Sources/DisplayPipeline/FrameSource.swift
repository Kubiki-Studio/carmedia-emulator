import EmulatorControlAPI
import Foundation
import GRPC

/// How frame pixels travel from the emulator to this process.
public enum FrameTransportKind: String, CaseIterable, Sendable {
    /// Full RGBA frames inside gRPC messages. Robust, more copies.
    case grpc
    /// Pixels written by the emulator into a client-owned shared-memory region;
    /// gRPC carries only metadata.
    case sharedMemory
}

/// One frame delivered by a `FrameSource`.
public struct ReceivedFrame: @unchecked Sendable {
    public let sequence: UInt32
    public let width: Int
    public let height: Int
    public let generatedUnixMicroseconds: UInt64
    public let received: TimeInterval
    /// Tightly packed RGBA8888 rows (`width * 4` bytes per row).
    public let pixels: UnsafeRawPointer
    public let byteCount: Int
    /// Keeps the backing storage alive while `pixels` is read.
    public let storage: AnyObject?

    public init(sequence: UInt32, width: Int, height: Int, generatedUnixMicroseconds: UInt64, received: TimeInterval,
                pixels: UnsafeRawPointer, byteCount: Int, storage: AnyObject?) {
        self.sequence = sequence
        self.width = width
        self.height = height
        self.generatedUnixMicroseconds = generatedUnixMicroseconds
        self.received = received
        self.pixels = pixels
        self.byteCount = byteCount
        self.storage = storage
    }
}

public struct FrameRequest: Equatable, Sendable {
    public var display: Int
    public var width: Int
    public var height: Int
    public var transport: FrameTransportKind

    public init(display: Int, width: Int, height: Int, transport: FrameTransportKind) {
        self.display = display
        self.width = width
        self.height = height
        self.transport = transport
    }
}

/// Abstract frame producer so sessions can be tested with a scripted source.
public protocol FrameSource: Sendable {
    /// Streams frames until the task is cancelled or the source fails.
    /// `handler` is invoked on the source's own thread and must return quickly.
    func stream(_ request: FrameRequest, handler: @escaping @Sendable (ReceivedFrame) -> Void) async throws
}

/// Abstract input sink so touch routing can be tested without an emulator.
public protocol TouchSink: Sendable {
    func send(_ event: Android_Emulation_Control_TouchEvent) async throws
}

public enum FrameSourceError: LocalizedError {
    case emptyFrame
    case unsupportedFormat(String)
    case streamEnded

    public var errorDescription: String? {
        switch self {
        case .emptyFrame: return "Эмулятор прислал пустой кадр."
        case let .unsupportedFormat(name): return "Неподдерживаемый формат кадра: \(name)."
        case .streamEnded: return "Поток кадров завершён эмулятором."
        }
    }
}

/// Frames via `EmulatorController.streamScreenshot`.
public struct GRPCFrameSource: FrameSource {
    private let connection: EmulatorConnection

    public init(connection: EmulatorConnection) {
        self.connection = connection
    }

    public func stream(_ request: FrameRequest, handler: @escaping @Sendable (ReceivedFrame) -> Void) async throws {
        var format = Android_Emulation_Control_ImageFormat()
        format.format = .rgba8888
        format.display = UInt32(request.display)
        format.width = UInt32(request.width)
        format.height = UInt32(request.height)

        var region: SharedFrameRegion?
        if request.transport == .sharedMemory {
            var width = request.width
            var height = request.height
            if width == 0 || height == 0 {
                // Native size requested: size the region from the display configuration.
                let configurations = try await connection.client.getDisplayConfigurations(.init(), callOptions: connection.callOptions(timeLimit: .timeout(.seconds(5))))
                guard let configuration = configurations.displays.first(where: { Int($0.display) == request.display }) else {
                    throw FrameSourceError.unsupportedFormat("display \(request.display) is not configured")
                }
                width = Int(configuration.width)
                height = Int(configuration.height)
            }
            // Emulator 35.6 aborts (qemu_mutex_lock_iothread assertion) when an MMAP stream is
            // requested without an explicit size, so the resolved size is always sent.
            format.width = UInt32(width)
            format.height = UInt32(height)
            let shared = try SharedFrameRegion(display: request.display, size: width * height * 4)
            format.transport.channel = .mmap
            format.transport.handle = shared.name
            region = shared
        }
        defer { region?.unlink() }

        let stream = connection.client.streamScreenshot(format, callOptions: connection.callOptions())
        for try await image in stream {
            try Task.checkCancellation()
            let received = MonotonicClock.now()
            let width = Int(image.format.width)
            let height = Int(image.format.height)
            guard width > 0, height > 0 else { continue }
            if image.format.format != .rgba8888 {
                throw FrameSourceError.unsupportedFormat("\(image.format.format)")
            }
            let byteCount = width * height * 4
            if let region {
                guard byteCount <= region.size else { throw FrameSourceError.unsupportedFormat("frame larger than shared region") }
                handler(ReceivedFrame(
                    sequence: image.seq, width: width, height: height,
                    generatedUnixMicroseconds: image.timestampUs, received: received,
                    pixels: UnsafeRawPointer(region.base), byteCount: byteCount, storage: region
                ))
            } else {
                guard image.image.count >= byteCount else {
                    if image.image.isEmpty { continue }
                    throw FrameSourceError.unsupportedFormat("short frame \(image.image.count) < \(byteCount)")
                }
                let storage = FrameBytes(image.image)
                handler(ReceivedFrame(
                    sequence: image.seq, width: width, height: height,
                    generatedUnixMicroseconds: image.timestampUs, received: received,
                    pixels: storage.pointer, byteCount: byteCount, storage: storage
                ))
            }
        }
        throw FrameSourceError.streamEnded
    }
}

/// Pins protobuf bytes so a frame can be read without copying it again.
final class FrameBytes: @unchecked Sendable {
    private let data: Data
    let pointer: UnsafeRawPointer

    init(_ data: Data) {
        // Data from SwiftProtobuf is contiguous; copy once into an owned buffer with a stable address.
        let buffer = UnsafeMutableRawPointer.allocate(byteCount: max(1, data.count), alignment: 16)
        data.withUnsafeBytes { raw in
            if let base = raw.baseAddress { buffer.copyMemory(from: base, byteCount: raw.count) }
        }
        self.data = data
        pointer = UnsafeRawPointer(buffer)
    }

    deinit {
        UnsafeMutableRawPointer(mutating: pointer).deallocate()
    }
}

/// Touch delivery through the emulator's ordered `streamInputEvent` channel,
/// with `sendTouch` as a fallback when the stream cannot be opened.
public final class GRPCTouchSink: TouchSink, @unchecked Sendable {
    private let connection: EmulatorConnection

    public init(connection: EmulatorConnection) {
        self.connection = connection
    }

    /// Delivers one touch sample with a unary `sendTouch`. The touch carries its display id, so no
    /// display-scoped stream is needed, and `TouchInputRouter` awaits each send before dequeuing the
    /// next sample, which preserves gesture order (began → moves → ended). A short deadline keeps a
    /// stuck call from blocking the router; the router just tries the next sample on the same channel.
    ///
    /// A single long-lived `streamInputEvent` was used before, but the emulator can end or stop
    /// reading that one input stream (e.g. after a guest framework restart) while the frame streams
    /// keep flowing on other HTTP/2 streams. Yields then vanished into an unread buffer and every
    /// touch was silently dropped with no error to trigger a fallback. Unary calls avoid that mode.
    public func send(_ event: Android_Emulation_Control_TouchEvent) async throws {
        _ = try await connection.client.sendTouch(event, callOptions: connection.callOptions(timeLimit: .timeout(.seconds(2))))
    }

    /// Sends a display-scoped Back key press over a short-lived input stream, reopened per press so
    /// it can never go stale. Falls back to a unary keyboard event (main display) on failure.
    public func sendBack(display: Int) async throws {
        let events = Self.backKeyEvents(display: display)
        do {
            let (stream, continuation) = AsyncStream<Android_Emulation_Control_InputEvent>.makeStream(bufferingPolicy: .unbounded)
            for event in events { continuation.yield(event) }
            continuation.finish()
            _ = try await connection.client.streamInputEvent(stream, callOptions: connection.callOptions(timeLimit: .timeout(.seconds(2))))
        } catch {
            var key = Android_Emulation_Control_KeyboardEvent()
            key.eventType = .keypress
            key.key = "GoBack"
            _ = try await connection.client.sendKey(key, callOptions: connection.callOptions(timeLimit: .timeout(.seconds(2))))
        }
    }

    /// EV_KEY KEY_BACK down/up with EV_SYN reports, each tagged with the display id.
    static func backKeyEvents(display: Int) -> [Android_Emulation_Control_InputEvent] {
        let evKey: Int32 = 1, evSyn: Int32 = 0, keyBack: Int32 = 158
        func android(_ type: Int32, _ code: Int32, _ value: Int32) -> Android_Emulation_Control_InputEvent {
            var event = Android_Emulation_Control_AndroidEvent()
            event.type = type
            event.code = code
            event.value = value
            event.display = Int32(display)
            var input = Android_Emulation_Control_InputEvent()
            input.androidEvent = event
            return input
        }
        return [
            android(evKey, keyBack, 1), android(evSyn, 0, 0),
            android(evKey, keyBack, 0), android(evSyn, 0, 0),
        ]
    }

    /// No persistent stream to close; kept for callers that end a display session.
    public func closeStream() {}
}
