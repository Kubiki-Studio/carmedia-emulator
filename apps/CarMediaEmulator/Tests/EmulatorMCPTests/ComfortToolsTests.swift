import XCTest
@testable import EmulatorMCP

/// Lights, climate, seat comfort and the app's mirror windows.
final class ComfortToolsTests: XCTestCase {
    private var host: FakeHost!
    private var registry: MCPToolRegistry!

    override func setUp() {
        super.setUp()
        host = FakeHost()
        registry = EmulatorTools.registry(host: host)
    }

    private func call(_ tool: String, _ arguments: JSONValue = [:]) async -> (text: String, isError: Bool) {
        let outcome = await registry.call(tool, arguments: arguments)
        let text = outcome.content.compactMap { if case let .text(value) = $0 { return value } else { return nil } }.joined(separator: "\n")
        return (text, outcome.isError)
    }

    /// The single shell string the VHAL broadcast helper builds.
    private var lastVHALCommand: String? {
        guard let call = host.lastCall, call.count == 2, call[0] == "shell" else { return nil }
        return call[1]
    }

    // MARK: Lights

    func testLightsWriteTheVerifiedProperties() async {
        var result = await call("set_lights", ["lowBeam": true, "highBeam": false])
        XCTAssertFalse(result.isError, result.text)
        let command = lastVHALCommand ?? ""
        XCTAssertTrue(command.contains("--es prop 614006ee --es value 1"), command)
        XCTAssertTrue(command.contains("--es prop 614006ef --es value 0"), command)
        XCTAssertTrue(command.contains("com.carmedia.limesh.VHALSET"), command)

        result = await call("set_lights", [:])
        XCTAssertTrue(result.isError, "at least one beam must be given")
    }

    // MARK: Climate

    func testClimateRangesMatchWhatTheHeadUnitAccepts() async {
        // Verified on r113: 16 renders as LOW, 28 as HIGH, 29 and above as "- -".
        var result = await call("set_climate", ["driverTemperature": 29])
        XCTAssertTrue(result.isError, "29 is outside the range the head unit displays")
        result = await call("set_climate", ["driverTemperature": 15])
        XCTAssertTrue(result.isError)
        result = await call("set_climate", ["fanSpeed": 9])
        XCTAssertTrue(result.isError)
        XCTAssertNil(host.lastCall, "nothing invalid may reach the guest")

        result = await call("set_climate", ["acOn": true, "driverTemperature": 22, "passengerTemperature": 16, "fanSpeed": 3])
        XCTAssertFalse(result.isError, result.text)
        let command = lastVHALCommand ?? ""
        XCTAssertTrue(command.contains("--es prop 61400a4b --es value 1"), command)
        XCTAssertTrue(command.contains("--es prop 61400a43 --es value 1"), command)
        XCTAssertTrue(command.contains("--es prop 61600a47 --es value 22.0"), command)
        XCTAssertTrue(command.contains("--es prop 61600a48 --es value 16.0"), command)
        XCTAssertTrue(command.contains("--es prop 61400a45 --es value 3"), command)
        XCTAssertTrue(result.text.contains("LOW"), "16 is reported the way the head unit labels it: \(result.text)")
    }

    func testClimateNeedsAtLeastOneField() async {
        let result = await call("set_climate", [:])
        XCTAssertTrue(result.isError)
    }

    // MARK: Seats

    func testSeatComfortMapsEachSeatToItsOwnProperties() async {
        var result = await call("set_seat_comfort", ["seat": "driver", "heating": 2])
        XCTAssertFalse(result.isError, result.text)
        XCTAssertTrue((lastVHALCommand ?? "").contains("--es prop 6140089e --es value 2"))

        result = await call("set_seat_comfort", ["seat": "passenger", "ventilation": 3])
        XCTAssertFalse(result.isError, result.text)
        XCTAssertTrue((lastVHALCommand ?? "").contains("--es prop 614008bf --es value 3"))

        result = await call("set_seat_comfort", ["seat": "rearRight", "heating": 1, "ventilation": 0])
        XCTAssertFalse(result.isError, result.text)
        let command = lastVHALCommand ?? ""
        XCTAssertTrue(command.contains("--es prop 61400916 --es value 1"), command)
        XCTAssertTrue(command.contains("--es prop 61400913 --es value 0"), command)

        result = await call("set_seat_comfort", ["seat": "copilot", "heating": 1])
        XCTAssertTrue(result.isError, "unknown seat")
        result = await call("set_seat_comfort", ["seat": "driver", "heating": 4])
        XCTAssertTrue(result.isError, "level 4 is out of range")
        result = await call("set_seat_comfort", ["seat": "driver"])
        XCTAssertTrue(result.isError, "neither heating nor ventilation given")
    }

    // MARK: Reading comfort back

    func testGetComfortParsesTheHALDump() async {
        let dump = """
        Property:0x614006ee, Property name:0x614006ee, access:0x3
        event count:1, lastEvent:Property:0x614006ee,status: 0,timestamp:1,zone:0x0,floatValues: [],int32Values: [1],int64Values: [],bytes: [],string:
        event count:1, lastEvent:Property:0x614006ef,status: 0,timestamp:2,zone:0x0,floatValues: [],int32Values: [0],int64Values: [],bytes: [],string:
        event count:1, lastEvent:Property:0x61600a47,status: 0,timestamp:3,zone:0x0,floatValues: [22.5],int32Values: [],int64Values: [],bytes: [],string:
        event count:1, lastEvent:Property:0x6140089e,status: 0,timestamp:4,zone:0x0,floatValues: [],int32Values: [2],int64Values: [],bytes: [],string:
        """
        host.scripted = [("shell dumpsys car_service --hal", ADBResult(status: 0, output: Data(dump.utf8)))]
        let result = await call("get_comfort")
        XCTAssertFalse(result.isError, result.text)
        let parsed = try? JSONValue.parse(Data(result.text.utf8))
        XCTAssertEqual(parsed?["lights"]?["lowBeam"]?.boolValue, true)
        XCTAssertEqual(parsed?["lights"]?["highBeam"]?.boolValue, false)
        XCTAssertEqual(parsed?["climate"]?["driverTemperature"]?.doubleValue, 22.5)
        XCTAssertEqual(parsed?["seats"]?["driver"]?["heating"]?.doubleValue, 2)
        XCTAssertEqual(parsed?["seats"]?["rearLeft"]?["heating"]?.isNull, true, "absent properties report null, not zero")
    }

    func testVHALDumpParserHandlesIntAndFloatAndEmpty() {
        let line = "event count:1, lastEvent:Property:0x61600a47,status: 0,timestamp:3,zone:0x0,floatValues: [22.5],int32Values: [],int64Values: [],bytes: [],string: "
        XCTAssertEqual(VHALDump.lastValues(line)["61600a47"], 22.5)

        let intLine = "event count:1, lastEvent:Property:0x614006ee,status: 0,floatValues: [],int32Values: [1],int64Values: []"
        XCTAssertEqual(VHALDump.lastValues(intLine)["614006ee"], 1)

        let emptyLine = "event count:0, lastEvent:Property:0x614006ee,status: 0,floatValues: [],int32Values: [],int64Values: []"
        XCTAssertNil(VHALDump.lastValues(emptyLine)["614006ee"])

        XCTAssertTrue(VHALDump.lastValues("Property:0x614006ee, config only").isEmpty, "config lines carry no value")
    }

    // MARK: Mirror windows

    func testListDisplaysReportsWindowState() async {
        host.windows = [0: true, 1: false, 2: false]
        let result = await call("list_displays")
        XCTAssertFalse(result.isError, result.text)
        let parsed = try? JSONValue.parse(Data(result.text.utf8))
        let entries = parsed?["displays"]?.arrayValue ?? []
        XCTAssertEqual(entries.count, 3)
        XCTAssertEqual(entries.first?["windowOpen"]?.boolValue, true)
        XCTAssertEqual(entries.first?["name"]?.stringValue, "driver")
        XCTAssertEqual(entries.last?["height"]?.doubleValue, 320, "HUD geometry comes from the host")
    }

    func testOpenAndCloseDisplayAreIdempotentAndReported() async {
        var result = await call("open_display", ["display": 1])
        XCTAssertFalse(result.isError, result.text)
        XCTAssertEqual(host.windowCalls.last?.display, 1)
        XCTAssertEqual(host.windowCalls.last?.open, true)

        // Second open is a no-op that still succeeds, and must not call the host again.
        let callsBefore = host.windowCalls.count
        result = await call("open_display", ["display": 1])
        XCTAssertFalse(result.isError)
        XCTAssertTrue(result.text.contains("already open"), result.text)
        XCTAssertEqual(host.windowCalls.count, callsBefore)

        result = await call("close_display", ["display": 1])
        XCTAssertFalse(result.isError, result.text)
        XCTAssertEqual(host.windowCalls.last?.open, false)

        result = await call("open_display", ["display": 5])
        XCTAssertTrue(result.isError, "only 0…2 exist")
    }

    func testOpenDisplayReportsHostFailure() async {
        host.windowFailure = "the managed Android SDK is missing"
        let result = await call("open_display", ["display": 0])
        XCTAssertTrue(result.isError)
        XCTAssertTrue(result.text.contains("SDK is missing"), result.text)
    }

    func testClosingAWindowDoesNotRequireAReadyEmulator() async {
        host.ready = false
        host.windows = [0: true]
        let result = await call("close_display", ["display": 0])
        XCTAssertFalse(result.isError, "a window must be closable even after the emulator stopped: \(result.text)")
    }
}
