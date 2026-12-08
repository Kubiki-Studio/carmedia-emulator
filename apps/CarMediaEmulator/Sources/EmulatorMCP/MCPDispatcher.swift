import Foundation

/// JSON-RPC 2.0 + the subset of MCP a tool server needs: initialize, ping, tools/list,
/// tools/call, plus empty resources/prompts lists so probing clients get a clean answer.
/// Pure: bytes in, bytes out. The HTTP layer owns transport concerns.
public actor MCPDispatcher {
    public struct ServerInfo: Sendable {
        public var name: String
        public var version: String
        public var instructions: String
        public init(name: String, version: String, instructions: String) {
            self.name = name
            self.version = version
            self.instructions = instructions
        }
    }

    public enum Outcome: Equatable, Sendable {
        /// A JSON-RPC response (result or error) to send with HTTP 200.
        case response(JSONValue)
        /// A notification was accepted; reply HTTP 202 with no body.
        case accepted
    }

    /// Protocol revisions this server speaks; newest first. The client's choice is echoed
    /// when supported, otherwise the newest is offered (per spec the client may then disconnect).
    public static let supportedProtocolVersions = ["2025-06-18", "2025-03-26", "2024-11-05"]

    public let serverInfo: ServerInfo
    private let registry: MCPToolRegistry
    public private(set) var sessionID: String?
    public private(set) var negotiatedProtocolVersion: String?

    public init(serverInfo: ServerInfo, registry: MCPToolRegistry) {
        self.serverInfo = serverInfo
        self.registry = registry
    }

    /// Handles one HTTP POST body. Never throws: malformed input becomes a JSON-RPC error.
    public func handle(_ body: Data) async -> Outcome {
        let message: JSONValue
        do {
            message = try JSONValue.parse(body)
        } catch {
            return .response(Self.errorResponse(id: .null, code: -32700, message: "Parse error"))
        }

        guard case .object = message else {
            // JSON-RPC batches were removed in protocol 2025-06-18 and no client we target sends them.
            return .response(Self.errorResponse(id: .null, code: -32600, message: "Invalid Request: expected a single JSON-RPC object"))
        }
        guard message["jsonrpc"]?.stringValue == "2.0" else {
            return .response(Self.errorResponse(id: message["id"] ?? .null, code: -32600, message: "Invalid Request: jsonrpc must be \"2.0\""))
        }
        guard let method = message["method"]?.stringValue else {
            // A response object (has result/error) addressed to us is meaningless; treat as accepted.
            if message["result"] != nil || message["error"] != nil { return .accepted }
            return .response(Self.errorResponse(id: message["id"] ?? .null, code: -32600, message: "Invalid Request: missing method"))
        }
        let params = message["params"] ?? .object([:])

        // Notifications carry no id and get no response body.
        guard let id = message["id"], !id.isNull else {
            handleNotification(method)
            return .accepted
        }
        guard id.stringValue != nil || id.doubleValue != nil else {
            return .response(Self.errorResponse(id: .null, code: -32600, message: "Invalid Request: id must be a string or number"))
        }

        do {
            let result = try await dispatch(method: method, params: params)
            return .response(["jsonrpc": "2.0", "id": id, "result": result])
        } catch let error as RPCError {
            return .response(Self.errorResponse(id: id, code: error.code, message: error.message))
        } catch {
            return .response(Self.errorResponse(id: id, code: -32603, message: "Internal error: \(error.localizedDescription)"))
        }
    }

    // MARK: - Methods

    private func dispatch(method: String, params: JSONValue) async throws -> JSONValue {
        switch method {
        case "initialize":
            let requested = params["protocolVersion"]?.stringValue
            let version = requested.flatMap { Self.supportedProtocolVersions.contains($0) ? $0 : nil } ?? Self.supportedProtocolVersions[0]
            negotiatedProtocolVersion = version
            sessionID = MCPSecurity.generateToken()
            return [
                "protocolVersion": .string(version),
                "capabilities": ["tools": ["listChanged": false]],
                "serverInfo": ["name": .string(serverInfo.name), "version": .string(serverInfo.version)],
                "instructions": .string(serverInfo.instructions),
            ]

        case "ping":
            return [:]

        case "tools/list":
            return ["tools": .array(await registry.list())]

        case "tools/call":
            guard let name = params["name"]?.stringValue, !name.isEmpty else {
                throw RPCError(code: -32602, message: "Invalid params: missing tool name")
            }
            let arguments = params["arguments"] ?? .object([:])
            guard case .object = arguments else {
                throw RPCError(code: -32602, message: "Invalid params: arguments must be an object")
            }
            guard await registry.has(name) else {
                throw RPCError(code: -32602, message: "Unknown tool: \(name)")
            }
            let outcome = await registry.call(name, arguments: arguments)
            return ["content": .array(outcome.content.map(\.json)), "isError": .bool(outcome.isError)]

        case "resources/list":
            return ["resources": []]
        case "resources/templates/list":
            return ["resourceTemplates": []]
        case "prompts/list":
            return ["prompts": []]

        default:
            throw RPCError(code: -32601, message: "Method not found: \(method)")
        }
    }

    private func handleNotification(_ method: String) {
        // notifications/initialized, notifications/cancelled, notifications/roots/list_changed:
        // nothing to do for a stateless tool server.
        _ = method
    }

    /// Forget the session, e.g. after the client sent DELETE.
    public func endSession() {
        sessionID = nil
        negotiatedProtocolVersion = nil
    }

    // MARK: - Helpers

    struct RPCError: Error {
        let code: Int
        let message: String
    }

    static func errorResponse(id: JSONValue, code: Int, message: String) -> JSONValue {
        ["jsonrpc": "2.0", "id": id, "error": ["code": .number(Double(code)), "message": .string(message)]]
    }
}
