import Foundation

/// A running Android Emulator instance as advertised in its discovery file
/// (`~/Library/Caches/TemporaryItems/avd/running/pid_<pid>.ini` on macOS).
public struct EmulatorInstance: Equatable, Sendable {
    public let pid: Int32
    public let avdName: String
    public let adbPort: Int
    public let consolePort: Int
    public let grpcPort: Int
    /// Directory where clients place their public JWK sets.
    public let jwksDirectory: URL
    /// File the emulator rewrites with the JWK set it currently trusts.
    public let activeJWKFile: URL
    public let emulatorVersion: String

    public var adbSerial: String { "emulator-\(consolePort)" }

    public init(pid: Int32, avdName: String, adbPort: Int, consolePort: Int, grpcPort: Int,
                jwksDirectory: URL, activeJWKFile: URL, emulatorVersion: String) {
        self.pid = pid
        self.avdName = avdName
        self.adbPort = adbPort
        self.consolePort = consolePort
        self.grpcPort = grpcPort
        self.jwksDirectory = jwksDirectory
        self.activeJWKFile = activeJWKFile
        self.emulatorVersion = emulatorVersion
    }
}

public enum EmulatorDiscoveryError: LocalizedError, Equatable {
    case noRunningEmulator(serial: String)
    case malformedDiscoveryFile(String)

    public var errorDescription: String? {
        switch self {
        case let .noRunningEmulator(serial):
            return "Не найден запущенный эмулятор \(serial) с включённым gRPC-интерфейсом."
        case let .malformedDiscoveryFile(path):
            return "Файл обнаружения эмулятора повреждён: \(path)"
        }
    }
}

/// Locates running emulators through their discovery files.
public enum EmulatorDiscovery {
    /// Directory the emulator uses on macOS for advertising running instances.
    public static var runningDirectory: URL {
        let environment = ProcessInfo.processInfo.environment
        if let runtime = environment["XDG_RUNTIME_DIR"], !runtime.isEmpty {
            return URL(fileURLWithPath: runtime).appendingPathComponent("avd/running")
        }
        return FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Caches/TemporaryItems/avd/running")
    }

    /// Finds the live emulator that owns `serial` (for example `emulator-5554`).
    public static func instance(serial: String, directory: URL = runningDirectory) throws -> EmulatorInstance {
        let consolePort = Int(serial.split(separator: "-").last ?? "") ?? -1
        let candidates = try instances(in: directory)
        guard let match = candidates.first(where: { $0.consolePort == consolePort && isAlive(pid: $0.pid) }) else {
            throw EmulatorDiscoveryError.noRunningEmulator(serial: serial)
        }
        return match
    }

    public static func instances(in directory: URL = runningDirectory) throws -> [EmulatorInstance] {
        let manager = FileManager.default
        guard let names = try? manager.contentsOfDirectory(atPath: directory.path) else { return [] }
        return names
            .filter { $0.hasPrefix("pid_") && $0.hasSuffix(".ini") }
            .sorted()
            .compactMap { name in
                try? parse(file: directory.appendingPathComponent(name))
            }
    }

    static func parse(file: URL) throws -> EmulatorInstance {
        guard let text = try? String(contentsOf: file, encoding: .utf8) else {
            throw EmulatorDiscoveryError.malformedDiscoveryFile(file.path)
        }
        return try parse(contents: text, path: file.path)
    }

    static func parse(contents: String, path: String) throws -> EmulatorInstance {
        var values: [String: String] = [:]
        for line in contents.split(whereSeparator: \.isNewline) {
            guard let separator = line.firstIndex(of: "=") else { continue }
            let key = line[..<separator].trimmingCharacters(in: .whitespaces)
            let value = line[line.index(after: separator)...].trimmingCharacters(in: .whitespaces)
            values[key] = value
        }
        let pidText = URL(fileURLWithPath: path).lastPathComponent
            .replacingOccurrences(of: "pid_", with: "")
            .replacingOccurrences(of: ".ini", with: "")
        guard let pid = Int32(pidText),
              let grpcPort = values["grpc.port"].flatMap(Int.init),
              let jwks = values["grpc.jwks"], !jwks.isEmpty else {
            throw EmulatorDiscoveryError.malformedDiscoveryFile(path)
        }
        let consolePort = values["port.serial"].flatMap(Int.init) ?? -1
        let adbPort = values["port.adb"].flatMap(Int.init) ?? (consolePort + 1)
        let jwksDirectory = URL(fileURLWithPath: jwks)
        let active = values["grpc.jwk_active"].map { URL(fileURLWithPath: $0) }
            ?? jwksDirectory.appendingPathComponent("active.jwk")
        return EmulatorInstance(
            pid: pid,
            avdName: values["avd.name"] ?? values["avd.id"] ?? "",
            adbPort: adbPort,
            consolePort: consolePort,
            grpcPort: grpcPort,
            jwksDirectory: jwksDirectory,
            activeJWKFile: active,
            emulatorVersion: values["emulator.version"] ?? ""
        )
    }

    static func isAlive(pid: Int32) -> Bool {
        kill(pid, 0) == 0 || errno == EPERM
    }
}
