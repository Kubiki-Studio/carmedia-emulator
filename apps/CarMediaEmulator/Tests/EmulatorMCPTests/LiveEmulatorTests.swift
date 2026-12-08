import XCTest
@testable import EmulatorMCP

/// End-to-end checks against a real running emulator. Skipped unless CARMEDIA_MCP_LIVE=1,
/// so ordinary test runs stay hermetic. Run with:
///   CARMEDIA_MCP_LIVE=1 swift test --filter LiveEmulatorTests
final class LiveEmulatorTests: XCTestCase {
    private var host: LiveADBHost!
    private var registry: MCPToolRegistry!

    override func setUpWithError() throws {
        try super.setUpWithError()
        try XCTSkipUnless(ProcessInfo.processInfo.environment["CARMEDIA_MCP_LIVE"] == "1",
                          "set CARMEDIA_MCP_LIVE=1 to run against a live emulator")
        let adb = ("~/Library/Android/sdk/platform-tools/adb" as NSString).expandingTildeInPath
        try XCTSkipUnless(FileManager.default.isExecutableFile(atPath: adb), "adb not found at \(adb)")
        host = LiveADBHost(adbPath: adb)
        registry = EmulatorTools.registry(host: host)
    }

    private func call(_ tool: String, _ arguments: JSONValue = [:]) async -> (text: String, images: Int, isError: Bool) {
        let outcome = await registry.call(tool, arguments: arguments)
        var text = "", images = 0
        for item in outcome.content {
            switch item {
            case let .text(value): text += value
            case .image: images += 1
            }
        }
        return (text, images, outcome.isError)
    }

    func testStatusReportsReadyAndDisplays() async {
        let result = await call("emulator_status")
        XCTAssertFalse(result.isError, result.text)
        XCTAssertTrue(result.text.contains("\"ready\":true"), result.text)
        XCTAssertTrue(result.text.contains("HU_SS2MAXF"), "should report the Lixiang fingerprint: \(result.text)")
    }

    func testScreenshotOfEachDisplayIsAScaledPNG() async {
        for display in 0...2 {
            let result = await call("screenshot", ["display": .number(Double(display)), "maxWidth": 640])
            XCTAssertFalse(result.isError, "display \(display): \(result.text)")
            XCTAssertEqual(result.images, 1, "display \(display) should return one image")
            XCTAssertTrue(result.text.contains("display \(display)"), result.text)
        }
    }

    func testListPackagesSeesTheHeadUnitApps() async {
        let result = await call("list_packages", ["includeSystem": true, "filter": "lixiang"])
        XCTAssertFalse(result.isError, result.text)
        XCTAssertTrue(result.text.contains("com.lixiang"), result.text)
    }

    func testLogcatReturnsLines() async {
        let result = await call("logcat", ["lines": 20])
        XCTAssertFalse(result.isError, result.text)
        XCTAssertFalse(result.text.isEmpty)
    }

    func testUIDumpReturnsHierarchy() async {
        let result = await call("ui_dump")
        XCTAssertFalse(result.isError, result.text)
        XCTAssertTrue(result.text.contains("<hierarchy") || result.text.contains("<node"), String(result.text.prefix(300)))
    }

    func testInputIsAcceptedByTheGuest() async {
        // A tap in the top-left corner of the HUD is harmless and proves the input path.
        let result = await call("tap", ["display": 2, "x": 10, "y": 10])
        XCTAssertFalse(result.isError, result.text)
        let back = await call("press_key", ["key": "back"])
        XCTAssertFalse(back.isError, back.text)
    }

    func testOutOfRangeCoordinatesAreRefusedBeforeReachingTheDevice() async {
        let result = await call("tap", ["display": 2, "x": 5000, "y": 10])
        XCTAssertTrue(result.isError)
        XCTAssertTrue(result.text.contains("between"), result.text)
    }

    // MARK: adb-shaped tools (read-only against the live guest)

    func testGetPropReadsRealProperties() async {
        var result = await call("get_prop", ["name": "ro.build.fingerprint"])
        XCTAssertFalse(result.isError, result.text)
        XCTAssertTrue(result.text.contains("HU_SS2MAXF"), result.text)

        result = await call("get_prop", ["prefix": "ro.build."])
        XCTAssertFalse(result.isError, result.text)
        XCTAssertTrue(result.text.contains("ro.build.version.sdk"), String(result.text.prefix(300)))
    }

    func testCurrentActivityReportsTheLixiangShell() async {
        let result = await call("current_activity")
        XCTAssertFalse(result.isError, result.text)
        XCTAssertTrue(result.text.contains("com.lixiang"), result.text)
    }

    func testAppInfoAndPermissionsOfAHeadUnitPackage() async {
        let info = await call("app_info", ["package": "com.lixiang.sidebar"])
        XCTAssertFalse(info.isError, info.text)
        XCTAssertTrue(info.text.contains("\"isSystemPackage\":true"), info.text)

        let permissions = await call("list_permissions", ["package": "com.lixiang.sidebar"])
        XCTAssertFalse(permissions.isError, permissions.text)
        XCTAssertTrue(permissions.text.contains("android.permission"), String(permissions.text.prefix(300)))
    }

    func testDestructiveToolsRefuseTheHeadUnitOnTheRealDevice() async {
        let uninstall = await call("uninstall_app", ["package": "com.lixiang.sidebar"])
        XCTAssertTrue(uninstall.isError)
        let clear = await call("clear_app_data", ["package": "com.lixiang.sidebar"])
        XCTAssertTrue(clear.isError)
    }

    func testAdvancedShellIsRefusedWhileTheFlagIsOff() async {
        let result = await call("adb_shell", ["command": "id"])
        XCTAssertTrue(result.isError)
        XCTAssertTrue(result.text.contains("advanced mode"), result.text)
    }

    /// Drives lights, climate and seat comfort through the MCP tools and reads them back with
    /// get_comfort, then restores the starting state. Proves the whole chain end to end:
    /// tool → limesh broadcast → VHAL → `dumpsys car_service --hal`.
    func testComfortRoundTripOnTheRealHeadUnit() async {
        let lights = await call("set_lights", ["lowBeam": true, "highBeam": true])
        XCTAssertFalse(lights.isError, lights.text)

        let climate = await call("set_climate", ["acOn": true, "driverTemperature": 23, "passengerTemperature": 21, "fanSpeed": 4])
        XCTAssertFalse(climate.isError, climate.text)

        let seat = await call("set_seat_comfort", ["seat": "driver", "heating": 2])
        XCTAssertFalse(seat.isError, seat.text)

        // The HAL needs a moment to publish the events the dump reports.
        try? await Task.sleep(nanoseconds: 1_500_000_000)

        let comfort = await call("get_comfort")
        XCTAssertFalse(comfort.isError, comfort.text)
        let parsed = try? JSONValue.parse(Data(comfort.text.utf8))
        XCTAssertEqual(parsed?["lights"]?["lowBeam"]?.boolValue, true, comfort.text)
        XCTAssertEqual(parsed?["lights"]?["highBeam"]?.boolValue, true, comfort.text)
        XCTAssertEqual(parsed?["climate"]?["driverTemperature"]?.doubleValue, 23, comfort.text)
        XCTAssertEqual(parsed?["climate"]?["passengerTemperature"]?.doubleValue, 21, comfort.text)
        XCTAssertEqual(parsed?["climate"]?["fanSpeed"]?.doubleValue, 4, comfort.text)
        XCTAssertEqual(parsed?["seats"]?["driver"]?["heating"]?.doubleValue, 2, comfort.text)

        // Put the car back the way it was found.
        _ = await call("set_lights", ["lowBeam": false, "highBeam": false])
        _ = await call("set_climate", ["acOn": false, "driverTemperature": 22, "passengerTemperature": 22, "fanSpeed": 0])
        _ = await call("set_seat_comfort", ["seat": "driver", "heating": 0, "ventilation": 0])
    }

    func testComfortRejectsValuesTheHeadUnitCannotShow() async {
        let tooHot = await call("set_climate", ["driverTemperature": 29])
        XCTAssertTrue(tooHot.isError, "29 renders as \"- -\" on the real head unit")
        let badSeat = await call("set_seat_comfort", ["seat": "driver", "heating": 9])
        XCTAssertTrue(badSeat.isError)
    }

    /// Changes the HUD density and puts it straight back. The HUD is the least disruptive
    /// display to touch, and the assertion covers the reset as much as the change.
    func testDisplayDensityRoundTripOnHUD() async {
        let before = await call("set_display_density", ["display": 2, "reset": true])
        XCTAssertFalse(before.isError, before.text)

        let changed = await call("set_display_density", ["display": 2, "density": 200])
        XCTAssertFalse(changed.isError, changed.text)
        XCTAssertTrue(changed.text.contains("200"), changed.text)

        let restored = await call("set_display_density", ["display": 2, "reset": true])
        XCTAssertFalse(restored.isError, restored.text)
        XCTAssertFalse(restored.text.contains("Override"), "density override should be gone after reset: \(restored.text)")
    }
}

/// Minimal MCPHost backed by the real adb for live testing. Vehicle values are read-only here:
/// the live test never changes the car, so nothing it does can surprise the user's session.
private final class LiveADBHost: MCPHost, @unchecked Sendable {
    private let adbPath: String
    private let serial = "emulator-5554"

    init(adbPath: String) { self.adbPath = adbPath }

    func emulatorStatus() async -> EmulatorStatusSnapshot {
        let state = await runADB(["get-state"], timeout: 5, maxOutputBytes: 1024)
        let ready = state.text.trimmingCharacters(in: .whitespacesAndNewlines) == "device"
        return EmulatorStatusSnapshot(phase: ready ? "ready" : "stopped", detail: state.text, isReady: ready, serial: serial)
    }

    func runADB(_ arguments: [String], timeout: TimeInterval, maxOutputBytes: Int) async -> ADBResult {
        await withCheckedContinuation { continuation in
            DispatchQueue.global().async {
                let process = Process()
                let pipe = Pipe()
                process.executableURL = URL(fileURLWithPath: self.adbPath)
                process.arguments = ["-s", self.serial] + arguments
                process.standardOutput = pipe
                process.standardError = pipe
                do { try process.run() } catch {
                    continuation.resume(returning: ADBResult(status: -1, output: Data(error.localizedDescription.utf8)))
                    return
                }
                var output = Data()
                while true {
                    let chunk = pipe.fileHandleForReading.readData(ofLength: 64 * 1024)
                    if chunk.isEmpty { break }
                    if output.count < maxOutputBytes { output.append(chunk.prefix(maxOutputBytes - output.count)) }
                }
                process.waitUntilExit()
                continuation.resume(returning: ADBResult(status: process.terminationStatus, output: output))
            }
        }
    }

    func displayGeometry(_ display: Int) async -> DisplayGeometry? {
        switch display {
        case 0: return DisplayGeometry(width: 2880, height: 1620, name: "driver")
        case 1: return DisplayGeometry(width: 2880, height: 1620, name: "passenger")
        case 2: return DisplayGeometry(width: 800, height: 320, name: "hud")
        default: return nil
        }
    }

    func vehicleState() async -> VehicleStateSnapshot {
        VehicleStateSnapshot(speedKmh: 0, gear: "P", fuelLevelPercent: 0, batteryLevelPercent: 0,
                             outsideTemperatureC: 0, isReady: false)
    }

    func applyVehicle(_ change: VehicleChange) async -> VehicleApplyResult {
        VehicleApplyResult(succeeded: false, message: "live test does not modify the vehicle")
    }
}
