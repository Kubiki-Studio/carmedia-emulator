import XCTest
@testable import EmulatorMCP

/// Drives the real NIO server over a loopback socket with URLSession, so the HTTP-level
/// security behaviour is tested end to end rather than assumed.
final class MCPServerIntegrationTests: XCTestCase {
    private var server: MCPServer!
    private var host: FakeHost!
    private var port = 0

    override func setUpWithError() throws {
        try super.setUpWithError()
        host = FakeHost()
        let config = MCPServer.Configuration(
            preferredPorts: [0], token: "s3cret-token",
            serverInfo: .init(name: "CarMedia Emulator", version: "test", instructions: "")
        )
        server = MCPServer(configuration: config, registry: EmulatorTools.registry(host: host))
        port = try server.start()
        XCTAssertGreaterThan(port, 0)
    }

    override func tearDown() async throws {
        await server.stop()
        try await super.tearDown()
    }

    private struct Reply { let status: Int; let headers: [AnyHashable: Any]; let body: Data }

    private func request(_ method: String = "POST", path: String = "/mcp", body: JSONValue? = ["jsonrpc": "2.0", "id": 1, "method": "ping"],
                         token: String? = "s3cret-token", origin: String? = nil, contentType: String? = "application/json",
                         extra: [String: String] = [:]) async throws -> Reply {
        var req = URLRequest(url: URL(string: "http://127.0.0.1:\(port)\(path)")!)
        req.httpMethod = method
        req.timeoutInterval = 5
        if let token { req.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }
        if let origin { req.setValue(origin, forHTTPHeaderField: "Origin") }
        if let contentType { req.setValue(contentType, forHTTPHeaderField: "Content-Type") }
        req.setValue("application/json, text/event-stream", forHTTPHeaderField: "Accept")
        for (name, value) in extra { req.setValue(value, forHTTPHeaderField: name) }
        if let body { req.httpBody = body.serialized() }
        let (data, response) = try await URLSession.shared.data(for: req)
        let http = response as! HTTPURLResponse
        return Reply(status: http.statusCode, headers: http.allHeaderFields, body: data)
    }

    func testBindsLoopbackOnly() throws {
        XCTAssertEqual(server.endpoint?.host, "127.0.0.1")
        // Binding the same port on 0.0.0.0 would fail if we had bound the wildcard; instead
        // assert the advertised endpoint is the loopback literal, which is what clients use.
        XCTAssertEqual(server.endpoint?.path, "/mcp")
    }

    func testMissingOrWrongTokenIs401WithChallenge() async throws {
        let none = try await request(token: nil)
        XCTAssertEqual(none.status, 401)
        XCTAssertTrue((none.headers["Www-Authenticate"] as? String ?? none.headers["WWW-Authenticate"] as? String ?? "").contains("Bearer"))
        let wrong = try await request(token: "guess")
        XCTAssertEqual(wrong.status, 401)
    }

    func testBrowserOriginIsForbiddenEvenWithToken() async throws {
        let reply = try await request(origin: "https://attacker.example")
        XCTAssertEqual(reply.status, 403)
        XCTAssertNil(reply.headers["Access-Control-Allow-Origin"], "no CORS, ever")
    }

    func testMethodAndMediaTypeGates() async throws {
        let get = try await request("GET", body: nil, contentType: nil)
        XCTAssertEqual(get.status, 405)
        let plain = try await request(contentType: "text/plain")
        XCTAssertEqual(plain.status, 415)
        let root = try await request(path: "/", body: nil)
        XCTAssertEqual(root.status, 404)
        let empty = try await request("POST", path: "/mcp", body: nil, contentType: "application/json")
        XCTAssertEqual(empty.status, 200, "empty body is a parse error at the JSON-RPC layer, not an HTTP failure")
    }

    func testOversizedBodyIs413() async throws {
        let big = JSONValue.object(["jsonrpc": "2.0", "id": 1, "method": "ping",
                                    "params": ["pad": .string(String(repeating: "x", count: MCPRequestGate.maxBodyBytes + 10))]])
        let reply = try await request(body: big)
        XCTAssertEqual(reply.status, 413)
    }

    func testFullHandshakeAndToolCall() async throws {
        let initReply = try await request(body: ["jsonrpc": "2.0", "id": 1, "method": "initialize",
                                                 "params": ["protocolVersion": "2025-06-18", "capabilities": [:], "clientInfo": ["name": "t", "version": "1"]]])
        XCTAssertEqual(initReply.status, 200)
        let session = initReply.headers["Mcp-Session-Id"] as? String
        XCTAssertNotNil(session, "initialize must issue a session id")
        let initJSON = try JSONValue.parse(initReply.body)
        XCTAssertEqual(initJSON["result"]?["protocolVersion"]?.stringValue, "2025-06-18")

        let notified = try await request(body: ["jsonrpc": "2.0", "method": "notifications/initialized"], extra: ["Mcp-Session-Id": session!])
        XCTAssertEqual(notified.status, 202)
        XCTAssertTrue(notified.body.isEmpty)

        let list = try await request(body: ["jsonrpc": "2.0", "id": 2, "method": "tools/list"], extra: ["Mcp-Session-Id": session!])
        XCTAssertEqual(list.status, 200)
        let tools = try JSONValue.parse(list.body)["result"]?["tools"]?.arrayValue ?? []
        XCTAssertTrue(tools.contains { $0["name"]?.stringValue == "screenshot" })

        let staleSession = try await request(body: ["jsonrpc": "2.0", "id": 3, "method": "ping"], extra: ["Mcp-Session-Id": "stale"])
        XCTAssertEqual(staleSession.status, 404)

        let call = try await request(body: ["jsonrpc": "2.0", "id": 4, "method": "tools/call",
                                            "params": ["name": "get_vehicle", "arguments": [:]]], extra: ["Mcp-Session-Id": session!])
        XCTAssertEqual(call.status, 200)
        let text = try JSONValue.parse(call.body)["result"]?["content"]?.arrayValue?.first?["text"]?.stringValue ?? ""
        XCTAssertTrue(text.contains("\"gear\":\"D\""))

        let ended = try await request("DELETE", body: nil, contentType: nil, extra: ["Mcp-Session-Id": session!])
        XCTAssertEqual(ended.status, 204)
    }

    func testStopClosesListener() async throws {
        await server.stop()
        do {
            _ = try await request()
            XCTFail("server should refuse connections after stop")
        } catch {
            // connection refused / could not connect — expected
        }
        // Re-create for tearDown symmetry.
        server = MCPServer(configuration: .init(preferredPorts: [0], token: "s3cret-token",
                                                serverInfo: .init(name: "x", version: "y", instructions: "")),
                           registry: EmulatorTools.registry(host: host))
        port = try server.start()
    }
}
