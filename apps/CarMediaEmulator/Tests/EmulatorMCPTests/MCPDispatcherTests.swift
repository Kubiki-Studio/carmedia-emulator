import XCTest
@testable import EmulatorMCP

final class MCPDispatcherTests: XCTestCase {
    private var host: FakeHost!
    private var dispatcher: MCPDispatcher!
    private var advanced: MCPFlag!

    override func setUp() {
        super.setUp()
        host = FakeHost()
        advanced = MCPFlag(false)
        let registry = EmulatorTools.registry(host: host, advanced: advanced)
        dispatcher = MCPDispatcher(
            serverInfo: .init(name: "test", version: "0", instructions: "hi"),
            registry: registry
        )
    }

    private func send(_ json: JSONValue) async -> JSONValue? {
        let outcome = await dispatcher.handle(json.serialized())
        if case let .response(value) = outcome { return value }
        return nil
    }

    private func call(_ tool: String, _ arguments: JSONValue = [:], id: Int = 1) async -> (text: String, isError: Bool, raw: JSONValue?) {
        let response = await send(["jsonrpc": "2.0", "id": .number(Double(id)), "method": "tools/call",
                                   "params": ["name": .string(tool), "arguments": arguments]])
        let result = response?["result"]
        let isError = result?["isError"]?.boolValue ?? false
        let text = result?["content"]?.arrayValue?.compactMap { $0["text"]?.stringValue }.joined(separator: "\n") ?? ""
        return (text, isError, response)
    }

    // MARK: Protocol

    func testInitializeNegotiatesVersionAndCreatesSession() async {
        let response = await send(["jsonrpc": "2.0", "id": 1, "method": "initialize",
                                   "params": ["protocolVersion": "2025-03-26", "capabilities": [:], "clientInfo": ["name": "x", "version": "1"]]])
        XCTAssertEqual(response?["result"]?["protocolVersion"]?.stringValue, "2025-03-26")
        XCTAssertEqual(response?["result"]?["serverInfo"]?["name"]?.stringValue, "test")
        XCTAssertNotNil(response?["result"]?["capabilities"]?["tools"])
        let session = await dispatcher.sessionID
        XCTAssertNotNil(session)
    }

    func testUnknownProtocolVersionFallsBackToNewest() async {
        let response = await send(["jsonrpc": "2.0", "id": 1, "method": "initialize", "params": ["protocolVersion": "1999-01-01"]])
        XCTAssertEqual(response?["result"]?["protocolVersion"]?.stringValue, MCPDispatcher.supportedProtocolVersions[0])
    }

    func testNotificationsAreAcceptedWithoutBody() async {
        let notification: JSONValue = ["jsonrpc": "2.0", "method": "notifications/initialized"]
        let outcome = await dispatcher.handle(notification.serialized())
        XCTAssertEqual(outcome, MCPDispatcher.Outcome.accepted)
    }

    func testMalformedInputsBecomeJSONRPCErrors() async {
        let parse = await dispatcher.handle(Data("{not json".utf8))
        if case let .response(value) = parse { XCTAssertEqual(value["error"]?["code"]?.intValue, -32700) } else { XCTFail() }

        let batch = await send([["jsonrpc": "2.0", "id": 1, "method": "ping"]])
        XCTAssertEqual(batch?["error"]?["code"]?.intValue, -32600)

        let badVersion = await send(["jsonrpc": "1.0", "id": 1, "method": "ping"])
        XCTAssertEqual(badVersion?["error"]?["code"]?.intValue, -32600)

        let unknown = await send(["jsonrpc": "2.0", "id": 1, "method": "shell/exec"])
        XCTAssertEqual(unknown?["error"]?["code"]?.intValue, -32601)
    }

    private func listedTools() async -> [String] {
        let response = await send(["jsonrpc": "2.0", "id": 2, "method": "tools/list"])
        return response?["result"]?["tools"]?.arrayValue?.compactMap { $0["name"]?.stringValue } ?? []
    }

    func testToolsListExposesCuratedSetAndHidesTheShellByDefault() async {
        let names = await listedTools()
        XCTAssertEqual(Set(names), [
            "emulator_status", "screenshot", "ui_dump", "current_activity", "logcat", "get_prop",
            "tap", "swipe", "press_key", "input_text",
            "install_apk", "launch_app", "list_packages", "app_info",
            "uninstall_app", "force_stop", "clear_app_data",
            "list_permissions", "grant_permission", "revoke_permission",
            "set_display_density", "set_display_size",
            "list_displays", "open_display", "close_display",
            "push_file", "pull_file",
            "get_vehicle", "set_vehicle",
            "get_comfort", "set_lights", "set_climate", "set_seat_comfort",
        ])
        XCTAssertFalse(names.contains("adb_shell"), "the raw shell must stay hidden while advanced mode is off")

        let response = await send(["jsonrpc": "2.0", "id": 3, "method": "tools/list"])
        for tool in response?["result"]?["tools"]?.arrayValue ?? [] {
            XCTAssertEqual(tool["inputSchema"]?["additionalProperties"]?.boolValue, false, "\(tool["name"]!) must reject unknown args")
        }
    }

    func testAdvancedModeRevealsAndHidesTheShellLive() async {
        var names = await listedTools()
        XCTAssertFalse(names.contains("adb_shell"))
        var blocked = await call("adb_shell", ["command": "id"])
        XCTAssertTrue(blocked.isError)
        XCTAssertTrue(blocked.text.contains("advanced mode"), blocked.text)
        XCTAssertNil(host.lastCall, "a gated tool must not reach adb")

        // Flipping the switch takes effect immediately: no restart, no new token.
        advanced.isOn = true
        names = await listedTools()
        XCTAssertTrue(names.contains("adb_shell"))
        host.scripted = [("shell id", ADBResult(status: 0, output: Data("uid=0(root)\n".utf8)))]
        let allowed = await call("adb_shell", ["command": "id"])
        XCTAssertFalse(allowed.isError, allowed.text)
        XCTAssertEqual(host.lastCall, ["shell", "id"])
        XCTAssertTrue(allowed.text.contains("uid=0(root)"))

        advanced.isOn = false
        names = await listedTools()
        XCTAssertFalse(names.contains("adb_shell"))
        blocked = await call("adb_shell", ["command": "id"])
        XCTAssertTrue(blocked.isError)
    }

    func testUnknownToolIsInvalidParams() async {
        let response = await send(["jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": ["name": "reboot"]])
        XCTAssertEqual(response?["error"]?["code"]?.intValue, -32602)
    }

    // MARK: Tools guard the emulator

    func testToolsRefuseWhenEmulatorNotReady() async {
        host.ready = false
        host.phase = "stopped"
        let result = await call("tap", ["x": 10, "y": 10])
        XCTAssertTrue(result.isError)
        XCTAssertTrue(result.text.contains("not ready"))
        XCTAssertNil(host.lastCall, "nothing may reach adb while the emulator is down")
    }

    func testTapValidatesCoordinatesAgainstDisplayGeometry() async {
        var result = await call("tap", ["x": 2880, "y": 10])
        XCTAssertTrue(result.isError, "x == width is outside the display")
        result = await call("tap", ["display": 2, "x": 799, "y": 319])
        XCTAssertFalse(result.isError)
        XCTAssertEqual(host.lastCall, ["shell", "input", "-d", "2", "tap", "799", "319"])
        result = await call("tap", ["display": 3, "x": 1, "y": 1])
        XCTAssertTrue(result.isError)
        result = await call("tap", ["x": 1.5, "y": 1])
        XCTAssertTrue(result.isError, "fractional coordinates are rejected")
    }

    func testSwipeAndKeyUseAllowListedLiteralsOnly() async {
        var result = await call("swipe", ["x1": 100, "y1": 1500, "x2": 100, "y2": 300, "durationMs": 400])
        XCTAssertFalse(result.isError)
        XCTAssertEqual(host.lastCall, ["shell", "input", "-d", "0", "swipe", "100", "1500", "100", "300", "400"])

        result = await call("press_key", ["key": "back"])
        XCTAssertFalse(result.isError)
        XCTAssertEqual(host.lastCall, ["shell", "input", "-d", "0", "keyevent", "KEYCODE_BACK"])

        result = await call("press_key", ["key": "power"])
        XCTAssertTrue(result.isError, "power is not exposed")
        result = await call("press_key", ["key": "back; reboot"])
        XCTAssertTrue(result.isError)
    }

    func testLaunchAppRejectsShellMetacharactersAndQuotesComponent() async {
        var result = await call("launch_app", ["package": "com.example.app; rm -rf /"])
        XCTAssertTrue(result.isError)
        XCTAssertNil(host.lastCall)

        host.scripted = [("shell cmd package resolve-activity", ADBResult(status: 0, output: Data("priority=0\ncom.example.app/.MainActivity$Alias\n".utf8)))]
        result = await call("launch_app", ["package": "com.example.app", "display": 1])
        XCTAssertFalse(result.isError, result.text)
        XCTAssertEqual(host.lastCall, ["shell", "am", "start", "--display", "1", "-n", "'com.example.app/.MainActivity$Alias'"])

        result = await call("launch_app", ["package": "com.example.app", "activity": "com.example.Main"])
        XCTAssertEqual(host.lastCall, ["shell", "am", "start", "--display", "0", "-n", "'com.example.app/com.example.Main'"])

        result = await call("launch_app", ["package": "com.example.app", "activity": ".Main `id`"])
        XCTAssertTrue(result.isError)
    }

    func testInstallAPKValidatesPathBeforeTouchingADB() async {
        var result = await call("install_apk", ["path": "relative.apk"])
        XCTAssertTrue(result.isError)
        result = await call("install_apk", ["path": "/etc/hosts"])
        XCTAssertTrue(result.isError, "not an .apk")
        result = await call("install_apk", ["path": "/definitely/missing.apk"])
        XCTAssertTrue(result.isError)
        XCTAssertNil(host.lastCall)

        let temp = FileManager.default.temporaryDirectory.appendingPathComponent("mcp-test-\(UUID().uuidString).apk")
        try? Data([0x50, 0x4B, 0x03, 0x04]).write(to: temp)
        defer { try? FileManager.default.removeItem(at: temp) }
        host.scripted = [("install", ADBResult(status: 0, output: Data("Performing Streamed Install\nSuccess\n".utf8)))]
        result = await call("install_apk", ["path": .string(temp.path), "grantRuntimePermissions": true])
        XCTAssertFalse(result.isError, result.text)
        XCTAssertEqual(host.lastCall, ["install", "-r", "-t", "-d", "-g", temp.path])

        host.scripted = [("install", ADBResult(status: 1, output: Data("Failure [INSTALL_FAILED_VERIFICATION_FAILURE]".utf8)))]
        result = await call("install_apk", ["path": .string(temp.path)])
        XCTAssertTrue(result.isError)
        XCTAssertTrue(result.text.contains("INSTALL_FAILED_VERIFICATION_FAILURE"))
    }

    func testLogcatBoundsAndFiltersLocally() async {
        let lines = (1...50).map { "09-22 10:00:0\($0 % 10) 100 200 I Tag\($0): message \($0)" }.joined(separator: "\n")
        host.scripted = [("shell logcat", ADBResult(status: 0, output: Data(lines.utf8)))]
        var result = await call("logcat", ["lines": 5, "filter": "tag4"])
        XCTAssertFalse(result.isError)
        XCTAssertEqual(result.text.split(separator: "\n").count, 5)
        XCTAssertTrue(result.text.lowercased().contains("tag4"))
        XCTAssertEqual(host.lastCall, ["shell", "logcat", "-d", "-v", "threadtime", "-t", "2000"], "filter never reaches the device")

        result = await call("logcat", ["lines": 501])
        XCTAssertTrue(result.isError)
        result = await call("logcat", ["minPriority": "E"])
        XCTAssertEqual(host.lastCall?.last, "*:E")
        result = await call("logcat", ["minPriority": "X"])
        XCTAssertTrue(result.isError)
    }

    func testScreenshotScalesAndReportsGeometry() async {
        host.scripted = [("exec-out screencap", ADBResult(status: 0, output: TestImages.onePixelPNG))]
        let response = await send(["jsonrpc": "2.0", "id": 9, "method": "tools/call",
                                   "params": ["name": "screenshot", "arguments": ["display": 1, "maxWidth": 800]]])
        let content = response?["result"]?["content"]?.arrayValue ?? []
        XCTAssertEqual(content.first?["type"]?.stringValue, "image")
        XCTAssertEqual(content.first?["mimeType"]?.stringValue, "image/png")
        XCTAssertTrue(content.last?["text"]?.stringValue?.contains("2880×1620") ?? false)
        XCTAssertEqual(host.lastCall, ["exec-out", "screencap", "-d", "1", "-p"])

        host.scripted = [("exec-out screencap", ADBResult(status: 0, output: Data("not a png".utf8)))]
        let bad = await call("screenshot")
        XCTAssertTrue(bad.isError)
    }

    func testSetVehicleValidatesRangesAndOrdersGearFirst() async {
        var result = await call("set_vehicle", ["speedKmh": 200])
        XCTAssertTrue(result.isError)
        XCTAssertTrue(host.vehicleChanges.isEmpty)

        result = await call("set_vehicle", ["gear": "X"])
        XCTAssertTrue(result.isError)
        result = await call("set_vehicle", [:])
        XCTAssertTrue(result.isError)

        result = await call("set_vehicle", ["speedKmh": 80, "gear": "d", "fuelLevelPercent": 40, "outsideTemperatureC": -5, "ready": true])
        XCTAssertFalse(result.isError, result.text)
        XCTAssertEqual(host.vehicleChanges.first, .gear("D"))
        XCTAssertTrue(host.vehicleChanges.contains(.speed(80)))
        XCTAssertTrue(host.vehicleChanges.contains(.outsideTemperature(-5)))
        XCTAssertTrue(result.text.contains("\"speedKmh\":80"))

        host.failVehicle = true
        result = await call("set_vehicle", ["speedKmh": 10])
        XCTAssertTrue(result.isError)
        XCTAssertTrue(result.text.contains("adb failed"))
    }

    func testUnknownArgumentsAreToleratedButTypedOnesAreEnforced() async {
        let result = await call("tap", ["x": "10", "y": 10])
        XCTAssertTrue(result.isError, "strings are not silently coerced to integers")
    }
}
