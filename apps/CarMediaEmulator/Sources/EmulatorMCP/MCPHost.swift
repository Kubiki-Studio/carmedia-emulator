import Foundation

/// Everything the tools need from the surrounding application. The app implements this with
/// its real ADB path, `EmulatorController` and `VehicleController`; tests use a fake.
///
/// The protocol deliberately exposes no free-form shell. Each capability is a narrow, typed
/// operation so the tool layer can validate inputs and the host can bound outputs.
public protocol MCPHost: Sendable {
    /// Phase of the managed emulator and whether ADB commands may be issued.
    func emulatorStatus() async -> EmulatorStatusSnapshot

    /// Runs the bundled `adb` for the managed serial with the given arguments.
    /// The host enforces the timeout and truncates output to `maxOutputBytes`.
    /// `arguments` are passed as an argv array; nothing is interpolated into a shell.
    func runADB(_ arguments: [String], timeout: TimeInterval, maxOutputBytes: Int) async -> ADBResult

    /// Geometry of one logical Android display, or nil when the display does not exist.
    func displayGeometry(_ display: Int) async -> DisplayGeometry?

    /// Current vehicle panel values as shown in the app.
    func vehicleState() async -> VehicleStateSnapshot

    /// Applies one vehicle change through the same controller the UI uses, so the panel stays
    /// in sync with what the agent did. Returns a human-readable status.
    func applyVehicle(_ change: VehicleChange) async -> VehicleApplyResult

    /// Which mirror windows the app currently shows, keyed by logical display id.
    func displayWindows() async -> [Int: Bool]

    /// Opens or closes one mirror window. Returns nil on success, or a reason it could not.
    func setDisplayWindow(_ display: Int, open: Bool) async -> String?
}

public extension MCPHost {
    // Hosts that do not own the app's windows (tests, probes) opt out by default.
    func displayWindows() async -> [Int: Bool] { [:] }
    func setDisplayWindow(_ display: Int, open: Bool) async -> String? {
        "This host cannot control the app's display windows."
    }
}

public struct EmulatorStatusSnapshot: Sendable, Equatable {
    public var phase: String
    public var detail: String
    public var isReady: Bool
    public var serial: String

    public init(phase: String, detail: String, isReady: Bool, serial: String) {
        self.phase = phase
        self.detail = detail
        self.isReady = isReady
        self.serial = serial
    }
}

public struct ADBResult: Sendable, Equatable {
    public var status: Int32
    /// Raw stdout+stderr. Binary for `exec-out`, UTF-8 text otherwise.
    public var output: Data
    public var timedOut: Bool
    public var truncated: Bool

    public init(status: Int32, output: Data, timedOut: Bool = false, truncated: Bool = false) {
        self.status = status
        self.output = output
        self.timedOut = timedOut
        self.truncated = truncated
    }

    public var text: String { String(decoding: output, as: UTF8.self) }
    public var succeeded: Bool { status == 0 && !timedOut }
}

public struct DisplayGeometry: Sendable, Equatable {
    public var width: Int
    public var height: Int
    public var name: String

    public init(width: Int, height: Int, name: String) {
        self.width = width
        self.height = height
        self.name = name
    }
}

public struct VehicleStateSnapshot: Sendable, Equatable {
    public var speedKmh: Double
    public var gear: String          // "P" | "R" | "N" | "D"
    public var fuelLevelPercent: Double
    public var batteryLevelPercent: Double
    public var outsideTemperatureC: Double
    public var isReady: Bool

    public init(speedKmh: Double, gear: String, fuelLevelPercent: Double, batteryLevelPercent: Double,
                outsideTemperatureC: Double, isReady: Bool) {
        self.speedKmh = speedKmh
        self.gear = gear
        self.fuelLevelPercent = fuelLevelPercent
        self.batteryLevelPercent = batteryLevelPercent
        self.outsideTemperatureC = outsideTemperatureC
        self.isReady = isReady
    }

    public var json: JSONValue {
        [
            "speedKmh": .number(speedKmh),
            "gear": .string(gear),
            "fuelLevelPercent": .number(fuelLevelPercent),
            "batteryLevelPercent": .number(batteryLevelPercent),
            "outsideTemperatureC": .number(outsideTemperatureC),
            "ready": .bool(isReady),
        ]
    }
}

/// One validated vehicle change. Ranges mirror the sliders in the app's vehicle panel.
public enum VehicleChange: Sendable, Equatable {
    case speed(Double)               // 0...180 km/h
    case gear(String)                // P, R, N, D
    case fuelLevel(Double)           // 0...100 %
    case batteryLevel(Double)        // 0...100 %
    case outsideTemperature(Double)  // -30...45 °C
    case ready(Bool)

    public static let speedRange: ClosedRange<Double> = 0...180
    public static let percentRange: ClosedRange<Double> = 0...100
    public static let temperatureRange: ClosedRange<Double> = -30...45
    public static let gears: Set<String> = ["P", "R", "N", "D"]

    public var fieldName: String {
        switch self {
        case .speed: return "speedKmh"
        case .gear: return "gear"
        case .fuelLevel: return "fuelLevelPercent"
        case .batteryLevel: return "batteryLevelPercent"
        case .outsideTemperature: return "outsideTemperatureC"
        case .ready: return "ready"
        }
    }
}

public struct VehicleApplyResult: Sendable, Equatable {
    public var succeeded: Bool
    public var message: String

    public init(succeeded: Bool, message: String) {
        self.succeeded = succeeded
        self.message = message
    }
}
