import XCTest
@testable import EmulatorMCP

/// The teardown half of the security model: revoking the credential, refusing new work and
/// cancelling whatever is in flight. These are the guarantees the UI's switch and the
/// launcher-close path depend on.
final class MCPLifecycleTests: XCTestCase {

    // MARK: Serialisation

    /// Swift actors are re-entrant, so `await` inside an actor method does NOT serialise
    /// calls by itself. The registry adds explicit mutual exclusion; this proves it.
    func testCallsDoNotOverlap() async {
        let tracker = OverlapTracker()
        let tool = MCPTool(name: "slow", description: "", inputSchema: ["type": "object"], isMutating: true) { _ in
            await tracker.enter()
            try? await Task.sleep(nanoseconds: 40_000_000)
            await tracker.leave()
            return [.text("done")]
        }
        let registry = MCPToolRegistry(tools: [tool])

        await withTaskGroup(of: Void.self) { group in
            for _ in 0..<4 {
                group.addTask { _ = await registry.call("slow", arguments: [:]) }
            }
        }
        let maximum = await tracker.maxConcurrent
        XCTAssertEqual(maximum, 1, "tool calls must run one at a time")
        let completed = await tracker.completed
        XCTAssertEqual(completed, 4, "every queued call should still run")
    }

    // MARK: Shutdown

    func testShutdownCancelsInFlightCallAndRefusesNewOnes() async {
        let started = expectation(description: "handler started")
        let tool = MCPTool(name: "hang", description: "", inputSchema: ["type": "object"], isMutating: true) { _ in
            started.fulfill()
            // Sleeps until cancelled; a stopped server must not wait this out.
            try await Task.sleep(nanoseconds: 30_000_000_000)
            return [.text("should not finish")]
        }
        let registry = MCPToolRegistry(tools: [tool])

        async let pending = registry.call("hang", arguments: [:])
        await fulfillment(of: [started], timeout: 2)
        await registry.shutdown()

        let result = await pending
        XCTAssertTrue(result.isError)
        XCTAssertTrue(result.content.contains { if case let .text(value) = $0 { return value.contains("Cancelled") } else { return false } },
                      "in-flight call should report cancellation")

        let afterwards = await registry.call("hang", arguments: [:])
        XCTAssertTrue(afterwards.isError)
        let active = await registry.isActive
        XCTAssertFalse(active)
    }

    func testShutdownReleasesQueuedCallers() async {
        let tool = MCPTool(name: "slow", description: "", inputSchema: ["type": "object"], isMutating: true) { _ in
            try await Task.sleep(nanoseconds: 10_000_000_000)
            return [.text("x")]
        }
        let registry = MCPToolRegistry(tools: [tool])
        async let first = registry.call("slow", arguments: [:])
        try? await Task.sleep(nanoseconds: 50_000_000)
        async let second = registry.call("slow", arguments: [:])
        try? await Task.sleep(nanoseconds: 50_000_000)

        await registry.shutdown()
        // Neither caller may hang once the registry is shut down.
        let results = await [first, second]
        XCTAssertTrue(results.allSatisfy(\.isError))
    }

    // MARK: Token revocation

    func testRevokeInvalidatesTokenImmediatelyWhileSocketIsStillOpen() async throws {
        let host = FakeHost()
        let server = MCPServer(
            configuration: .init(preferredPorts: [0], token: "live-token",
                                 serverInfo: .init(name: "t", version: "1", instructions: "")),
            registry: EmulatorTools.registry(host: host)
        )
        let port = try server.start()
        defer { Task { await server.stop() } }

        func ping(token: String) async throws -> Int {
            var request = URLRequest(url: URL(string: "http://127.0.0.1:\(port)/mcp")!)
            request.httpMethod = "POST"
            request.timeoutInterval = 5
            request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = JSONValue.object(["jsonrpc": "2.0", "id": 1, "method": "ping"]).serialized()
            let (_, response) = try await URLSession.shared.data(for: request)
            return (response as! HTTPURLResponse).statusCode
        }

        let before = try await ping(token: "live-token")
        XCTAssertEqual(before, 200)

        // Revoke without closing the listener: the socket is still accepting connections,
        // so this isolates credential invalidation from transport teardown.
        server.revoke()
        XCTAssertTrue(server.isRevoked)

        let after = try await ping(token: "live-token")
        XCTAssertEqual(after, 401, "a revoked token must be refused even while the port is open")
    }

    func testGateFailsClosedWithoutAToken() {
        let headers = [("Host", "127.0.0.1:7391"), ("Authorization", "Bearer anything"), ("Content-Type", "application/json")]
        let gate = MCPRequestGate.evaluate(method: "POST", path: "/mcp", headers: headers,
                                           expectedToken: nil, expectedSessionID: nil, port: 7391)
        XCTAssertEqual(gate, .unauthorized)
    }
}

/// Counts how many handlers are inside the critical section at once.
private actor OverlapTracker {
    private(set) var maxConcurrent = 0
    private(set) var completed = 0
    private var active = 0

    func enter() {
        active += 1
        maxConcurrent = max(maxConcurrent, active)
    }

    func leave() {
        active -= 1
        completed += 1
    }
}
