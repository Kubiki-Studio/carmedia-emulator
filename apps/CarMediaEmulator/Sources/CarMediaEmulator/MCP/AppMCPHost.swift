import EmulatorMCP
import Foundation

/// Bridges the MCP tool layer to the running app: the managed ADB, the emulator phase and the
/// vehicle panel. Everything the agent can do goes through here, so this is the place where
/// the app's own state (not the agent's claims) decides what is allowed.
final class AppMCPHost: MCPHost, @unchecked Sendable {
    private let emulator: EmulatorController
    private let vehicle: VehicleController
    private let displays: DisplayWindowManager
    private let serial = "emulator-5554"

    init(emulator: EmulatorController, vehicle: VehicleController, displays: DisplayWindowManager) {
        self.emulator = emulator
        self.vehicle = vehicle
        self.displays = displays
    }

    func emulatorStatus() async -> EmulatorStatusSnapshot {
        await MainActor.run {
            EmulatorStatusSnapshot(
                phase: String(describing: emulator.phase),
                detail: emulator.detail,
                isReady: emulator.isReady,
                serial: serial
            )
        }
    }

    func runADB(_ arguments: [String], timeout: TimeInterval, maxOutputBytes: Int) async -> ADBResult {
        guard let adb = await MainActor.run(body: { emulator.adbURL }) else {
            return ADBResult(status: -1, output: Data("adb is not available: the managed SDK is missing".utf8))
        }
        // Always pin the serial so a stray second device on this Mac can never receive agent input.
        return await BoundedProcess.run(adb.path, ["-s", serial] + arguments, timeout: timeout, maxOutputBytes: maxOutputBytes)
    }

    /// Lixiang HU_SS2MAXF geometry. Logical display ids match `EmulatorScreen` (0 driver,
    /// 1 passenger, 2 HUD), verified against `dumpsys display` on the r113 image.
    func displayGeometry(_ display: Int) async -> DisplayGeometry? {
        switch display {
        case 0: return DisplayGeometry(width: 2880, height: 1620, name: "driver")
        case 1: return DisplayGeometry(width: 2880, height: 1620, name: "passenger")
        case 2: return DisplayGeometry(width: 800, height: 320, name: "hud")
        default: return nil
        }
    }

    func vehicleState() async -> VehicleStateSnapshot {
        await MainActor.run {
            VehicleStateSnapshot(
                speedKmh: vehicle.speed,
                gear: vehicle.gear.title,
                fuelLevelPercent: vehicle.fuelLevel,
                batteryLevelPercent: vehicle.batteryLevel,
                outsideTemperatureC: vehicle.outsideTemperature,
                isReady: vehicle.isVehicleReady
            )
        }
    }

    func applyVehicle(_ change: VehicleChange) async -> VehicleApplyResult {
        // Drive the same controller the sliders use, so the panel reflects what the agent did,
        // then wait for that exact operation before answering.
        let task: Task<Bool, Never>? = await MainActor.run {
            let adb = emulator.adbURL
            switch change {
            case let .speed(value): vehicle.setSpeed(value, adb: adb)
            case let .gear(title):
                let gear = VehicleGear.allCases.first { $0.title == title } ?? .park
                vehicle.setGear(gear, adb: adb)
            case let .fuelLevel(value): vehicle.setFuelLevel(value, adb: adb)
            case let .batteryLevel(value): vehicle.setBatteryLevel(value, adb: adb)
            case let .outsideTemperature(value): vehicle.setOutsideTemperature(value, adb: adb)
            case let .ready(value): vehicle.setVehicleReady(value, adb: adb)
            }
            return vehicle.lastOperation
        }
        let succeeded = await task?.value ?? false
        let message = await MainActor.run { vehicle.statusText }
        return VehicleApplyResult(succeeded: succeeded, message: message)
    }

    func displayWindows() async -> [Int: Bool] {
        await MainActor.run {
            var state: [Int: Bool] = [:]
            for screen in EmulatorScreen.allCases {
                state[screen.rawValue] = displays.isOpen(screen)
            }
            return state
        }
    }

    func setDisplayWindow(_ display: Int, open: Bool) async -> String? {
        await MainActor.run {
            guard let screen = EmulatorScreen(rawValue: display) else {
                return "Unknown display \(display); expected 0, 1 or 2."
            }
            if open {
                guard let adb = emulator.adbURL else {
                    return "Cannot open a window: the managed Android SDK is missing."
                }
                displays.open(screen, adb: adb)
            } else {
                displays.close(screen)
            }
            return nil
        }
    }
}

/// Runs a local executable with a hard timeout and an output cap, capturing stdout+stderr as
/// raw bytes (needed for `adb exec-out screencap`). Runs on a plain GCD thread so a long
/// `adb install` never blocks the Swift cooperative pool.
///
/// Honours task cancellation: when the MCP server is stopped mid-call (launcher close, switch off),
/// the child process is terminated instead of being left to finish after the session ended.
enum BoundedProcess {
    /// Thread-safe handle to the running child so the cancellation handler can reach it.
    final class Handle: @unchecked Sendable {
        private let lock = NSLock()
        private var process: Process?
        private var cancelled = false

        func adopt(_ process: Process) -> Bool {
            lock.lock(); defer { lock.unlock() }
            if cancelled { return false }
            self.process = process
            return true
        }

        func clear() {
            lock.lock(); process = nil; lock.unlock()
        }

        func cancel() {
            lock.lock()
            cancelled = true
            let running = process
            process = nil
            lock.unlock()
            guard let running, running.isRunning else { return }
            running.terminate()
            let pid = running.processIdentifier
            DispatchQueue.global().asyncAfter(deadline: .now() + 1) { kill(pid, SIGKILL) }
        }
    }

    static func run(_ executable: String, _ arguments: [String], timeout: TimeInterval, maxOutputBytes: Int) async -> ADBResult {
        let handle = Handle()
        return await withTaskCancellationHandler {
            await withCheckedContinuation { continuation in
                DispatchQueue.global(qos: .userInitiated).async {
                    continuation.resume(returning: runBlocking(executable, arguments, timeout: timeout,
                                                               maxOutputBytes: maxOutputBytes, handle: handle))
                }
            }
        } onCancel: {
            handle.cancel()
        }
    }

    private static func runBlocking(_ executable: String, _ arguments: [String], timeout: TimeInterval,
                                    maxOutputBytes: Int, handle: Handle) -> ADBResult {
        let process = Process()
        let pipe = Pipe()
        process.executableURL = URL(fileURLWithPath: executable)
        process.arguments = arguments
        process.standardOutput = pipe
        process.standardError = pipe
        process.standardInput = FileHandle.nullDevice

        // Refuse to start if cancellation already arrived.
        guard handle.adopt(process) else {
            return ADBResult(status: -1, output: Data("cancelled".utf8), timedOut: false)
        }
        defer { handle.clear() }

        do {
            try process.run()
        } catch {
            return ADBResult(status: -1, output: Data(error.localizedDescription.utf8))
        }

        let timedOut = UnsafeMutablePointer<Bool>.allocate(capacity: 1)
        timedOut.initialize(to: false)
        defer { timedOut.deinitialize(count: 1); timedOut.deallocate() }
        let pid = process.processIdentifier
        let watchdog = DispatchWorkItem {
            timedOut.pointee = true
            process.terminate()
            // SIGTERM is advisory for a hung adb; make sure the pipe reaches EOF.
            DispatchQueue.global().asyncAfter(deadline: .now() + 1) { kill(pid, SIGKILL) }
        }
        DispatchQueue.global().asyncAfter(deadline: .now() + timeout, execute: watchdog)

        var output = Data()
        var truncated = false
        let reader = pipe.fileHandleForReading
        while true {
            let chunk = reader.readData(ofLength: 64 * 1024)
            if chunk.isEmpty { break }
            if output.count < maxOutputBytes {
                output.append(chunk.prefix(maxOutputBytes - output.count))
                if output.count >= maxOutputBytes { truncated = true }
            } else {
                // Keep draining so the child cannot block on a full pipe, but stop it early:
                // an agent has no use for more than the cap anyway.
                truncated = true
                process.terminate()
            }
        }
        process.waitUntilExit()
        watchdog.cancel()
        return ADBResult(status: process.terminationStatus, output: output, timedOut: timedOut.pointee, truncated: truncated)
    }
}
