import Foundation
import NIOCore
import NIOHTTP1
import NIOPosix

/// Streamable-HTTP MCP endpoint on loopback. One `POST /mcp` per JSON-RPC message; responses
/// are plain JSON (the spec permits a server to answer without an SSE stream). `GET` is 405
/// because this server never pushes server-initiated messages.
public final class MCPServer: @unchecked Sendable {
    public struct Configuration: Sendable {
        /// Ports tried in order; 0 asks the kernel for an ephemeral port (tests).
        public var preferredPorts: [Int]
        public var token: String
        public var serverInfo: MCPDispatcher.ServerInfo
        /// Connections idle longer than this are closed; protects against clients that open
        /// a socket and never finish a request.
        public var idleTimeout: TimeAmount

        public init(preferredPorts: [Int] = Array(7391...7399), token: String = MCPSecurity.generateToken(),
                    serverInfo: MCPDispatcher.ServerInfo, idleTimeout: TimeAmount = .seconds(30)) {
            self.preferredPorts = preferredPorts
            self.token = token
            self.serverInfo = serverInfo
            self.idleTimeout = idleTimeout
        }
    }

    public enum ServerError: Error, Equatable {
        case noFreePort([Int])
        case notRunning
    }

    public let configuration: Configuration
    public let dispatcher: MCPDispatcher
    public private(set) var port: Int?
    /// Log hook for security events (rejected requests) and lifecycle.
    public var log: (@Sendable (String) -> Void)?

    private let registry: MCPToolRegistry
    private let group: MultiThreadedEventLoopGroup
    private var channel: Channel?
    private let stateLock = NSLock()
    private var currentSessionID: String?
    /// The credential the gate compares against. Cleared synchronously by `revoke()` so the
    /// window between "user signed out" and "listener finished closing" accepts nothing.
    private var activeToken: String?

    public init(configuration: Configuration, registry: MCPToolRegistry) {
        self.configuration = configuration
        self.registry = registry
        self.dispatcher = MCPDispatcher(serverInfo: configuration.serverInfo, registry: registry)
        self.group = MultiThreadedEventLoopGroup(numberOfThreads: 1)
        self.activeToken = configuration.token
    }

    deinit {
        try? group.syncShutdownGracefully()
    }

    public var endpoint: URL? {
        port.map { URL(string: "http://127.0.0.1:\($0)/mcp")! }
    }

    /// Binds to 127.0.0.1 on the first free preferred port and returns it.
    @discardableResult
    public func start() throws -> Int {
        if let port { return port }
        var lastError: Error?
        for candidate in configuration.preferredPorts {
            do {
                let bound = try bind(port: candidate)
                channel = bound
                let actual = bound.localAddress?.port ?? candidate
                port = actual
                log?("listening on http://127.0.0.1:\(actual)/mcp")
                return actual
            } catch {
                lastError = error
            }
        }
        throw lastError ?? ServerError.noFreePort(configuration.preferredPorts)
    }

    /// Invalidates the credential immediately, without waiting for the socket to close.
    /// Safe to call from any thread and idempotent; after this every request gets 401.
    public func revoke() {
        stateLock.lock()
        let had = activeToken != nil
        activeToken = nil
        currentSessionID = nil
        stateLock.unlock()
        if had { log?("token revoked") }
    }

    public func stop() async {
        // Order matters: kill the credential first, then stop accepting work, then close.
        revoke()
        await registry.shutdown()
        await dispatcher.endSession()
        guard let channel else { return }
        self.channel = nil
        port = nil
        try? await channel.close().get()
        log?("stopped")
    }

    private func bind(port: Int) throws -> Channel {
        let idleTimeout = configuration.idleTimeout
        let bootstrap = ServerBootstrap(group: group)
            .serverChannelOption(ChannelOptions.socketOption(.so_reuseaddr), value: 1)
            .serverChannelOption(ChannelOptions.backlog, value: 16)
            .childChannelInitializer { [weak self] channel in
                channel.pipeline.configureHTTPServerPipeline(withErrorHandling: true).flatMap {
                    guard let self else { return channel.eventLoop.makeFailedFuture(ServerError.notRunning) }
                    return channel.pipeline.addHandlers([
                        IdleStateHandler(readTimeout: idleTimeout),
                        MCPHTTPHandler(server: self),
                    ])
                }
            }
            .childChannelOption(ChannelOptions.socketOption(.so_reuseaddr), value: 1)
            .childChannelOption(ChannelOptions.maxMessagesPerRead, value: 4)
        // Loopback only. Never 0.0.0.0: the token guards against local misuse, the bind
        // address guards against the network.
        return try bootstrap.bind(host: "127.0.0.1", port: port).wait()
    }

    // MARK: State shared with the event loop

    /// Nil once revoked. The gate treats nil as "reject everything".
    func currentToken() -> String? {
        stateLock.lock(); defer { stateLock.unlock() }
        return activeToken
    }

    public var isRevoked: Bool { currentToken() == nil }

    func session() -> String? {
        stateLock.lock(); defer { stateLock.unlock() }
        return currentSessionID
    }

    func setSession(_ value: String?) {
        stateLock.lock(); defer { stateLock.unlock() }
        // Never re-arm a session on a revoked server.
        guard activeToken != nil else { return }
        currentSessionID = value
    }
}

/// Per-connection HTTP handler: gates the request, hands the body to the dispatcher off the
/// event loop, and writes the response back through the channel.
final class MCPHTTPHandler: ChannelInboundHandler {
    typealias InboundIn = HTTPServerRequestPart
    typealias OutboundOut = HTTPServerResponsePart

    /// After a 413 we keep reading (so the client receives the response rather than a reset)
    /// but only this much; a client that keeps pushing gets cut off.
    private static let maxDrainBytes = 4 * 1024 * 1024

    private unowned let server: MCPServer
    private var head: HTTPRequestHead?
    private var body = ByteBufferAllocator().buffer(capacity: 0)
    private var rejected = false
    private var drainedAfterReject = 0

    init(server: MCPServer) {
        self.server = server
    }

    func channelRead(context: ChannelHandlerContext, data: NIOAny) {
        switch unwrapInboundIn(data) {
        case let .head(requestHead):
            head = requestHead
            body.clear()
            rejected = false
            drainedAfterReject = 0
            // Fail fast on oversized declared bodies before buffering anything.
            if let length = requestHead.headers.first(name: "Content-Length").flatMap(Int.init),
               length > MCPRequestGate.maxBodyBytes {
                rejectOversized(context: context)
            }

        case var .body(chunk):
            if rejected {
                drainedAfterReject += chunk.readableBytes
                if drainedAfterReject > Self.maxDrainBytes { context.close(promise: nil) }
                return
            }
            if body.readableBytes + chunk.readableBytes > MCPRequestGate.maxBodyBytes {
                rejectOversized(context: context)
                return
            }
            body.writeBuffer(&chunk)

        case .end:
            if rejected {
                context.close(promise: nil)
                return
            }
            guard let head else { return }
            self.head = nil
            handle(head: head, context: context)
        }
    }

    func userInboundEventTriggered(context: ChannelHandlerContext, event: Any) {
        if event is IdleStateHandler.IdleStateEvent {
            context.close(promise: nil)
            return
        }
        context.fireUserInboundEventTriggered(event)
    }

    func errorCaught(context: ChannelHandlerContext, error: Error) {
        server.log?("connection error: \(error)")
        context.close(promise: nil)
    }

    /// Answers 413 immediately and switches to draining; the socket closes at the end of the
    /// request so the client can actually read the status.
    private func rejectOversized(context: ChannelHandlerContext) {
        rejected = true
        body.clear()
        write(channel: context.channel, status: .payloadTooLarge,
              bodyData: JSONValue.object(["error": "payload too large"]).serialized(),
              keepAlive: false, closeAfterFlush: false, extraHeaders: [])
    }

    private func handle(head: HTTPRequestHead, context: ChannelHandlerContext) {
        let keepAlive = head.isKeepAlive
        let headers = head.headers.map { ($0.name, $0.value) }
        let port = server.port ?? 0
        let gate = MCPRequestGate.evaluate(
            method: head.method.rawValue, path: head.uri, headers: headers,
            expectedToken: server.currentToken(), expectedSessionID: server.session(), port: port
        )

        switch gate {
        case .allowed:
            break
        case .unauthorized:
            server.log?("rejected \(head.method) \(head.uri): missing or invalid token")
            respond(context: context, status: .unauthorized, json: ["error": "unauthorized"], keepAlive: false,
                    extraHeaders: [("WWW-Authenticate", "Bearer realm=\"CarMedia Emulator MCP\"")])
            return
        case .forbiddenOrigin:
            server.log?("rejected \(head.method) \(head.uri): disallowed Host/Origin")
            respond(context: context, status: .forbidden, json: ["error": "forbidden origin"], keepAlive: false)
            return
        case .methodNotAllowed:
            respond(context: context, status: .methodNotAllowed, json: ["error": "method not allowed"], keepAlive: keepAlive,
                    extraHeaders: [("Allow", "POST, DELETE")])
            return
        case .notFound:
            respond(context: context, status: .notFound, json: ["error": "not found"], keepAlive: keepAlive)
            return
        case .payloadTooLarge:
            respond(context: context, status: .payloadTooLarge, json: ["error": "payload too large"], keepAlive: false)
            return
        case .unsupportedMediaType:
            respond(context: context, status: .unsupportedMediaType, json: ["error": "expected application/json"], keepAlive: keepAlive)
            return
        }

        if head.method == .DELETE {
            server.setSession(nil)
            let dispatcher = server.dispatcher
            let channel = context.channel
            Task {
                await dispatcher.endSession()
                channel.eventLoop.execute { [weak self] in
                    self?.write(channel: channel, status: .noContent, bodyData: nil, keepAlive: keepAlive, extraHeaders: [])
                }
            }
            return
        }

        let requestBody = body.readBytes(length: body.readableBytes).map { Data($0) } ?? Data()
        let channel = context.channel
        let dispatcher = server.dispatcher
        let server = self.server
        Task {
            let outcome = await dispatcher.handle(requestBody)
            let sessionID = await dispatcher.sessionID
            server.setSession(sessionID)
            channel.eventLoop.execute { [weak self] in
                guard let self else { return }
                var extra: [(String, String)] = []
                if let sessionID { extra.append(("Mcp-Session-Id", sessionID)) }
                switch outcome {
                case let .response(json):
                    self.write(channel: channel, status: .ok, bodyData: json.serialized(), keepAlive: keepAlive, extraHeaders: extra)
                case .accepted:
                    self.write(channel: channel, status: .accepted, bodyData: nil, keepAlive: keepAlive, extraHeaders: extra)
                }
            }
        }
    }

    private func respond(context: ChannelHandlerContext, status: HTTPResponseStatus, json: JSONValue, keepAlive: Bool,
                         extraHeaders: [(String, String)] = []) {
        write(channel: context.channel, status: status, bodyData: json.serialized(), keepAlive: keepAlive, extraHeaders: extraHeaders)
    }

    /// Writes one complete response. `keepAlive` drives the Connection header; `closeAfterFlush`
    /// (default: the inverse) decides whether we hang up once the bytes are out.
    private func write(channel: Channel, status: HTTPResponseStatus, bodyData: Data?, keepAlive: Bool,
                       closeAfterFlush: Bool? = nil, extraHeaders: [(String, String)]) {
        var headers = HTTPHeaders()
        headers.add(name: "Content-Length", value: String(bodyData?.count ?? 0))
        if bodyData != nil { headers.add(name: "Content-Type", value: "application/json; charset=utf-8") }
        headers.add(name: "Cache-Control", value: "no-store")
        headers.add(name: "X-Content-Type-Options", value: "nosniff")
        // Deliberately no Access-Control-Allow-Origin: browsers must never read these responses.
        headers.add(name: "Connection", value: keepAlive ? "keep-alive" : "close")
        for (name, value) in extraHeaders { headers.add(name: name, value: value) }

        let head = HTTPResponseHead(version: .http1_1, status: status, headers: headers)
        channel.write(wrapOutboundOut(.head(head)), promise: nil)
        if let bodyData, !bodyData.isEmpty {
            var buffer = channel.allocator.buffer(capacity: bodyData.count)
            buffer.writeBytes(bodyData)
            channel.write(wrapOutboundOut(.body(.byteBuffer(buffer))), promise: nil)
        }
        let shouldClose = closeAfterFlush ?? !keepAlive
        let promise: EventLoopPromise<Void>? = shouldClose ? channel.eventLoop.makePromise() : nil
        promise?.futureResult.whenComplete { _ in channel.close(promise: nil) }
        channel.writeAndFlush(wrapOutboundOut(.end(nil)), promise: promise)
    }
}
