import EmulatorControlAPI
import Foundation
import GRPC
import NIOCore
import NIOHPACK
import NIOPosix

/// A persistent, authenticated gRPC connection to one running emulator.
///
/// Shared by all display sessions of that emulator: HTTP/2 multiplexes the frame streams,
/// the input stream and unary calls over a single localhost TCP connection. Frames never
/// pass through a subprocess.
public final class EmulatorConnection: @unchecked Sendable {
    public let instance: EmulatorInstance
    public let credentials: EmulatorCredentials
    private let group: MultiThreadedEventLoopGroup
    private let channel: GRPCChannel
    private let lock = NSLock()
    private var closed = false

    public static let defaultReceiveLimit = 64 * 1024 * 1024

    public init(instance: EmulatorInstance, credentials: EmulatorCredentials, threads: Int = 2) throws {
        self.instance = instance
        self.credentials = credentials
        group = MultiThreadedEventLoopGroup(numberOfThreads: threads)
        channel = try GRPCChannelPool.with(
            target: .host("127.0.0.1", port: instance.grpcPort),
            transportSecurity: .plaintext,
            eventLoopGroup: group
        ) { configuration in
            configuration.maximumReceiveMessageLength = EmulatorConnection.defaultReceiveLimit
            // A single frame can reach ~19 MB (2880x1620 RGBA). grpc-swift's default HTTP/2
            // flow-control window is 8 MB — smaller than one frame — so every frame depends on
            // timely WINDOW_UPDATEs. When unary input calls share the connection during
            // interaction those updates lag and the screenshot stream wedges (connection stays
            // open, stream never yields). A window larger than the biggest frame removes that
            // per-frame dependency.
            configuration.http2.targetWindowSize = 32 * 1024 * 1024
            configuration.connectionBackoff = ConnectionBackoff(initialBackoff: 0.2, maximumBackoff: 2, multiplier: 1.6, jitter: 0.1)
            configuration.idleTimeout = .hours(24)
            configuration.keepalive = ClientConnectionKeepalive(interval: .seconds(15), timeout: .seconds(5), permitWithoutCalls: true)
        }
    }

    deinit {
        close()
    }

    /// Discovers the emulator behind `serial`, publishes credentials and opens the channel.
    public static func connect(serial: String, credentials: EmulatorCredentials = EmulatorCredentials()) async throws -> EmulatorConnection {
        let instance = try EmulatorDiscovery.instance(serial: serial)
        try await credentials.register(with: instance)
        return try EmulatorConnection(instance: instance, credentials: credentials)
    }

    public var client: Android_Emulation_Control_EmulatorControllerAsyncClient {
        Android_Emulation_Control_EmulatorControllerAsyncClient(channel: channel, defaultCallOptions: callOptions())
    }

    /// Call options carrying a fresh bearer token.
    public func callOptions(timeLimit: TimeLimit = .none) -> CallOptions {
        var options = CallOptions(timeLimit: timeLimit)
        options.customMetadata.replaceOrAdd(name: "authorization", value: "Bearer \(credentials.bearerToken())")
        return options
    }

    /// Verifies the channel end-to-end. Throws when the emulator rejects the credentials.
    public func ping(timeout: TimeAmount = .seconds(5)) async throws -> Android_Emulation_Control_VmRunState {
        try await client.getVmState(.init(), callOptions: callOptions(timeLimit: .timeout(timeout)))
    }

    public func close() {
        lock.lock()
        guard !closed else { lock.unlock(); return }
        closed = true
        lock.unlock()
        try? channel.close().wait()
        try? group.syncShutdownGracefully()
        credentials.unregister()
    }
}
