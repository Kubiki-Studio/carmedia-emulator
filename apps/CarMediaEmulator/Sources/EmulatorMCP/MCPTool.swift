import Foundation

/// A piece of tool output in MCP's content model.
public enum MCPContent: Equatable, Sendable {
    case text(String)
    case image(data: Data, mimeType: String)

    public var json: JSONValue {
        switch self {
        case let .text(text):
            return ["type": "text", "text": .string(text)]
        case let .image(data, mimeType):
            return ["type": "image", "data": .string(data.base64EncodedString()), "mimeType": .string(mimeType)]
        }
    }
}

/// Raised by a tool for invalid input or a failed operation. Surfaces to the agent as a
/// tool result with `isError: true` (not as a JSON-RPC error), which is what the spec wants
/// for errors the model can act on.
public struct MCPToolError: Error, Equatable, Sendable {
    public var message: String
    public init(_ message: String) { self.message = message }
}

/// Thread-safe on/off flag shared between the app's UI and the tool registry. Used for
/// advanced mode, which is read from the registry actor but written on the main actor.
public final class MCPFlag: @unchecked Sendable {
    private let lock = NSLock()
    private var value: Bool

    public init(_ value: Bool = false) { self.value = value }

    public var isOn: Bool {
        get { lock.lock(); defer { lock.unlock() }; return value }
        set { lock.lock(); value = newValue; lock.unlock() }
    }
}

/// One callable tool: schema for the client, handler for us.
public struct MCPTool: Sendable {
    public let name: String
    public let description: String
    public let inputSchema: JSONValue
    /// True for tools that change the guest (install, input, vehicle). Purely informational
    /// for clients that show it; every tool is already gated by the bearer token.
    public let isMutating: Bool
    /// True for tools that only exist while the user has switched advanced mode on. They are
    /// hidden from `tools/list` and refused by `tools/call` while it is off.
    public let requiresAdvanced: Bool
    public let handler: @Sendable (JSONValue) async throws -> [MCPContent]

    public init(
        name: String,
        description: String,
        inputSchema: JSONValue,
        isMutating: Bool,
        requiresAdvanced: Bool = false,
        handler: @escaping @Sendable (JSONValue) async throws -> [MCPContent]
    ) {
        self.name = name
        self.description = description
        self.inputSchema = inputSchema
        self.isMutating = isMutating
        self.requiresAdvanced = requiresAdvanced
        self.handler = handler
    }

    /// The `tools/list` entry.
    public var descriptor: JSONValue {
        [
            "name": .string(name),
            "description": .string(description),
            "inputSchema": inputSchema,
            "annotations": [
                "readOnlyHint": .bool(!isMutating),
                "destructiveHint": .bool(false),
                "openWorldHint": .bool(false),
            ],
        ]
    }
}

/// Holds the tool set and runs calls strictly one at a time.
///
/// Serialising matters: two concurrent `adb install` runs, or a burst of taps racing a
/// screenshot, genuinely confuse the guest. Swift actors are re-entrant — an `await` inside
/// an actor method lets other calls in — so mutual exclusion is built explicitly here rather
/// than assumed from actor isolation.
///
/// `shutdown()` is the teardown half of the security model: it refuses new work and cancels
/// whatever is in flight, so nothing an agent started outlives the authenticated session.
public actor MCPToolRegistry {
    private var tools: [String: MCPTool] = [:]
    private var order: [String] = []
    /// Audit hook: called after every invocation with the tool name, success flag and duration.
    private let audit: (@Sendable (String, Bool, TimeInterval) -> Void)?
    /// Live view of the user's advanced-mode switch. Read on every list/call so flipping the
    /// switch takes effect without restarting the server or rotating the token.
    private let advanced: MCPFlag

    private var isShutDown = false
    private var busy = false
    private var waiters: [CheckedContinuation<Void, Never>] = []
    private var currentCall: Task<[MCPContent], Error>?

    public init(
        tools: [MCPTool],
        advanced: MCPFlag = MCPFlag(false),
        audit: (@Sendable (String, Bool, TimeInterval) -> Void)? = nil
    ) {
        self.audit = audit
        self.advanced = advanced
        for tool in tools {
            precondition(self.tools[tool.name] == nil, "duplicate tool \(tool.name)")
            self.tools[tool.name] = tool
            order.append(tool.name)
        }
    }

    public func list() -> [JSONValue] {
        let allowAdvanced = advanced.isOn
        return order.compactMap { name in
            guard let tool = tools[name], allowAdvanced || !tool.requiresAdvanced else { return nil }
            return tool.descriptor
        }
    }

    /// Whether the name exists at all. Gated tools answer `true` here on purpose: the gate is
    /// enforced in `call()`, which can explain *why* the tool is unavailable. Answering `false`
    /// would make the dispatcher reply "unknown tool", which is true of nothing and only
    /// confuses an agent that read the name in the docs.
    public func has(_ name: String) -> Bool { tools[name] != nil }

    public var isActive: Bool { !isShutDown }

    /// Refuses further calls and cancels the one in flight. Idempotent.
    public func shutdown() {
        isShutDown = true
        currentCall?.cancel()
        currentCall = nil
        let pending = waiters
        waiters.removeAll()
        busy = false
        for waiter in pending { waiter.resume() }
    }

    private func acquire() async {
        if !busy {
            busy = true
            return
        }
        await withCheckedContinuation { (continuation: CheckedContinuation<Void, Never>) in
            waiters.append(continuation)
        }
        busy = true
    }

    private func release() {
        if waiters.isEmpty {
            busy = false
        } else {
            waiters.removeFirst().resume()
        }
    }

    /// Runs a tool. Returns MCP `CallToolResult` fields: content and isError.
    public func call(_ name: String, arguments: JSONValue) async -> (content: [MCPContent], isError: Bool) {
        guard !isShutDown else { return ([.text("Server is shutting down.")], true) }
        guard let tool = tools[name] else { return ([.text("Unknown tool: \(name)")], true) }
        guard !tool.requiresAdvanced || advanced.isOn else {
            return ([.text("'\(name)' needs advanced mode, which is switched off in the CarMedia Emulator app.")], true)
        }

        await acquire()
        defer { release() }
        // The queue may have been drained by shutdown() while this call waited its turn.
        guard !isShutDown else { return ([.text("Server is shutting down.")], true) }

        let started = Date()
        let task = Task { try await tool.handler(arguments) }
        currentCall = task
        defer { currentCall = nil }

        do {
            let content = try await task.value
            audit?(name, true, Date().timeIntervalSince(started))
            return (content, false)
        } catch let error as MCPToolError {
            audit?(name, false, Date().timeIntervalSince(started))
            return ([.text(error.message)], true)
        } catch is CancellationError {
            audit?(name, false, Date().timeIntervalSince(started))
            return ([.text("Cancelled: the MCP server was stopped.")], true)
        } catch {
            audit?(name, false, Date().timeIntervalSince(started))
            return ([.text("Tool failed: \(error.localizedDescription)")], true)
        }
    }
}
