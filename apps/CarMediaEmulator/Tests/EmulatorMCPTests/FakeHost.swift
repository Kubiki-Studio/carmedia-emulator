import Foundation
@testable import EmulatorMCP

/// Records every ADB invocation and answers from a scripted table, so tool tests can assert
/// exactly what would have reached the emulator without an emulator.
final class FakeHost: MCPHost, @unchecked Sendable {
    private let lock = NSLock()

    var ready = true
    var phase = "ready"
    /// Matched by prefix against the argv joined with spaces. First match wins.
    var scripted: [(prefix: String, result: ADBResult)] = []
    var defaultResult = ADBResult(status: 0, output: Data("OK\n".utf8))
    private(set) var calls: [[String]] = []
    private(set) var vehicleChanges: [VehicleChange] = []
    var vehicle = VehicleStateSnapshot(speedKmh: 62, gear: "D", fuelLevelPercent: 62, batteryLevelPercent: 78,
                                       outsideTemperatureC: 22, isReady: true)
    var failVehicle = false

    func emulatorStatus() async -> EmulatorStatusSnapshot {
        EmulatorStatusSnapshot(phase: phase, detail: "", isReady: ready, serial: "emulator-5554")
    }

    func runADB(_ arguments: [String], timeout: TimeInterval, maxOutputBytes: Int) async -> ADBResult {
        lock.lock(); calls.append(arguments); lock.unlock()
        let joined = arguments.joined(separator: " ")
        if let match = scripted.first(where: { joined.hasPrefix($0.prefix) }) { return match.result }
        return defaultResult
    }

    func displayGeometry(_ display: Int) async -> DisplayGeometry? {
        switch display {
        case 0: return DisplayGeometry(width: 2880, height: 1620, name: "driver")
        case 1: return DisplayGeometry(width: 2880, height: 1620, name: "passenger")
        case 2: return DisplayGeometry(width: 800, height: 320, name: "hud")
        default: return nil
        }
    }

    func vehicleState() async -> VehicleStateSnapshot { vehicle }

    func applyVehicle(_ change: VehicleChange) async -> VehicleApplyResult {
        lock.lock(); vehicleChanges.append(change); lock.unlock()
        if failVehicle { return VehicleApplyResult(succeeded: false, message: "adb failed") }
        switch change {
        case let .speed(value): vehicle.speedKmh = value
        case let .gear(value): vehicle.gear = value
        case let .fuelLevel(value): vehicle.fuelLevelPercent = value
        case let .batteryLevel(value): vehicle.batteryLevelPercent = value
        case let .outsideTemperature(value): vehicle.outsideTemperatureC = value
        case let .ready(value): vehicle.isReady = value
        }
        return VehicleApplyResult(succeeded: true, message: "ok")
    }

    var lastCall: [String]? {
        lock.lock(); defer { lock.unlock() }
        return calls.last
    }

    // MARK: Mirror windows

    var windows: [Int: Bool] = [0: false, 1: false, 2: false]
    var windowFailure: String?
    private(set) var windowCalls: [(display: Int, open: Bool)] = []

    func displayWindows() async -> [Int: Bool] {
        lock.lock(); defer { lock.unlock() }
        return windows
    }

    func setDisplayWindow(_ display: Int, open: Bool) async -> String? {
        lock.lock(); defer { lock.unlock() }
        windowCalls.append((display, open))
        if let windowFailure { return windowFailure }
        windows[display] = open
        return nil
    }
}

/// A 1×1 PNG so screenshot tests exercise the real decoder and scaler.
enum TestImages {
    static let onePixelPNG = Data(base64Encoded:
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")!
}
