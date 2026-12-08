import Foundation

/// The curated tool set exposed to agents. Every tool validates its arguments before anything
/// reaches the emulator, and every string that ends up on the guest shell is either an
/// integer, an allow-listed literal, or a strictly validated identifier wrapped in single
/// quotes (`adb shell` joins its arguments and runs them through `sh -c` on the device).
public enum EmulatorTools {
    public static let displays: ClosedRange<Int> = 0...2

    /// Human-readable display names, for tool descriptions and errors.
    public static let displayNames = [0: "driver (центральный)", 1: "passenger (пассажирский)", 2: "HUD"]

    /// Keys an agent may press. Power, volume and media keys are intentionally absent:
    /// an agent has no business sleeping the head unit or changing audio routing.
    public static let keyCodes: [String: String] = [
        "back": "KEYCODE_BACK", "home": "KEYCODE_HOME", "enter": "KEYCODE_ENTER",
        "tab": "KEYCODE_TAB", "escape": "KEYCODE_ESCAPE", "delete": "KEYCODE_DEL",
        "menu": "KEYCODE_MENU", "app_switch": "KEYCODE_APP_SWITCH",
        "up": "KEYCODE_DPAD_UP", "down": "KEYCODE_DPAD_DOWN",
        "left": "KEYCODE_DPAD_LEFT", "right": "KEYCODE_DPAD_RIGHT", "center": "KEYCODE_DPAD_CENTER",
    ]

    public static func registry(
        host: MCPHost,
        advanced: MCPFlag = MCPFlag(false),
        audit: (@Sendable (String, Bool, TimeInterval) -> Void)? = nil
    ) -> MCPToolRegistry {
        MCPToolRegistry(tools: all(host: host), advanced: advanced, audit: audit)
    }

    public static func all(host: MCPHost) -> [MCPTool] {
        [
            // Looking at the emulator
            emulatorStatus(host), screenshot(host), uiDump(host), currentActivity(host),
            logcat(host), getProp(host),
            // Driving it
            tap(host), swipe(host), pressKey(host), inputText(host),
            // Apps
            installAPK(host), launchApp(host), listPackages(host), appInfo(host),
            uninstallApp(host), forceStop(host), clearAppData(host),
            listPermissions(host), grantPermission(host), revokePermission(host),
            // Display geometry and the app's mirror windows
            setDisplayDensity(host), setDisplaySize(host),
            listDisplays(host), openDisplay(host), closeDisplay(host),
            // Files
            pushFile(host), pullFile(host),
            // Vehicle signals and comfort
            getVehicle(host), setVehicle(host),
            getComfort(host), setLights(host), setClimate(host), setSeatComfort(host),
            // Advanced mode only
            adbShell(host),
        ]
    }

    // MARK: - Tools

    static func emulatorStatus(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "emulator_status",
            description: "State of the Lixiang emulator: phase, readiness, serial, Android displays and build fingerprint.",
            inputSchema: ["type": "object", "properties": [:], "additionalProperties": false],
            isMutating: false
        ) { _ in
            let status = await host.emulatorStatus()
            var result: [String: JSONValue] = [
                "phase": .string(status.phase), "detail": .string(status.detail),
                "ready": .bool(status.isReady), "serial": .string(status.serial),
            ]
            if status.isReady {
                let fingerprint = await host.runADB(["shell", "getprop", "ro.build.fingerprint"], timeout: 5, maxOutputBytes: 4096)
                if fingerprint.succeeded { result["buildFingerprint"] = .string(fingerprint.text.trimmed) }
                var displays: [JSONValue] = []
                for display in displays_ {
                    if let geometry = await host.displayGeometry(display) {
                        displays.append(["id": .number(Double(display)), "name": .string(geometry.name),
                                         "width": .number(Double(geometry.width)), "height": .number(Double(geometry.height))])
                    }
                }
                result["displays"] = .array(displays)
            }
            return [.text(JSONValue.object(result).serializedString)]
        }
    }

    private static var displays_: [Int] { Array(displays) }

    static func screenshot(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "screenshot",
            description: "PNG screenshot of one display (0 driver 2880×1620, 1 passenger 2880×1620, 2 HUD 800×320), downscaled to maxWidth (default 1440). Coordinates for tap/swipe are in the display's native pixels, not the downscaled image.",
            inputSchema: [
                "type": "object",
                "properties": [
                    "display": ["type": "integer", "minimum": 0, "maximum": 2, "default": 0],
                    "maxWidth": ["type": "integer", "minimum": 200, "maximum": 2880, "default": 1440],
                ],
                "additionalProperties": false,
            ],
            isMutating: false
        ) { args in
            try await requireReady(host)
            let display = try Arg.int(args, "display", default: 0, range: displays)
            let maxWidth = try Arg.int(args, "maxWidth", default: 1440, range: 200...2880)
            guard let geometry = await host.displayGeometry(display) else {
                throw MCPToolError("Display \(display) is not available on the guest right now.")
            }
            let result = await host.runADB(["exec-out", "screencap", "-d", String(display), "-p"], timeout: 20, maxOutputBytes: 48 * 1024 * 1024)
            guard result.succeeded, result.output.count > 8, result.output.prefix(8) == Data([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A]) else {
                throw MCPToolError("screencap failed for display \(display): \(result.timedOut ? "timed out" : result.text.trimmed.prefix(300))")
            }
            let scaled = try ImageScaler.downscalePNG(result.output, maxWidth: maxWidth)
            let note = "display \(display) (\(geometry.name)) native \(geometry.width)×\(geometry.height), image \(scaled.width)×\(scaled.height)"
            return [.image(data: scaled.data, mimeType: "image/png"), .text(note)]
        }
    }

    static func tap(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "tap",
            description: "Tap at native pixel coordinates on a display (0 driver, 1 passenger, 2 HUD).",
            inputSchema: [
                "type": "object",
                "properties": [
                    "display": ["type": "integer", "minimum": 0, "maximum": 2, "default": 0],
                    "x": ["type": "integer", "minimum": 0], "y": ["type": "integer", "minimum": 0],
                ],
                "required": ["x", "y"], "additionalProperties": false,
            ],
            isMutating: true
        ) { args in
            try await requireReady(host)
            let display = try Arg.int(args, "display", default: 0, range: displays)
            let geometry = try await requireGeometry(host, display)
            let x = try Arg.int(args, "x", range: 0...(geometry.width - 1))
            let y = try Arg.int(args, "y", range: 0...(geometry.height - 1))
            let result = await host.runADB(["shell", "input", "-d", String(display), "tap", String(x), String(y)], timeout: 10, maxOutputBytes: 4096)
            try ensure(result, "tap")
            return [.text("tapped (\(x), \(y)) on display \(display)")]
        }
    }

    static func swipe(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "swipe",
            description: "Swipe between two native pixel points on a display; durationMs 50…5000 (default 300). Use for scrolling lists and dismissing panels.",
            inputSchema: [
                "type": "object",
                "properties": [
                    "display": ["type": "integer", "minimum": 0, "maximum": 2, "default": 0],
                    "x1": ["type": "integer"], "y1": ["type": "integer"],
                    "x2": ["type": "integer"], "y2": ["type": "integer"],
                    "durationMs": ["type": "integer", "minimum": 50, "maximum": 5000, "default": 300],
                ],
                "required": ["x1", "y1", "x2", "y2"], "additionalProperties": false,
            ],
            isMutating: true
        ) { args in
            try await requireReady(host)
            let display = try Arg.int(args, "display", default: 0, range: displays)
            let geometry = try await requireGeometry(host, display)
            let xs = 0...(geometry.width - 1), ys = 0...(geometry.height - 1)
            let x1 = try Arg.int(args, "x1", range: xs), y1 = try Arg.int(args, "y1", range: ys)
            let x2 = try Arg.int(args, "x2", range: xs), y2 = try Arg.int(args, "y2", range: ys)
            let duration = try Arg.int(args, "durationMs", default: 300, range: 50...5000)
            let result = await host.runADB(
                ["shell", "input", "-d", String(display), "swipe", String(x1), String(y1), String(x2), String(y2), String(duration)],
                timeout: 15, maxOutputBytes: 4096
            )
            try ensure(result, "swipe")
            return [.text("swiped (\(x1), \(y1)) → (\(x2), \(y2)) in \(duration) ms on display \(display)")]
        }
    }

    static func pressKey(_ host: MCPHost) -> MCPTool {
        let keys = keyCodes.keys.sorted()
        return MCPTool(
            name: "press_key",
            description: "Press a navigation key on a display. Keys: \(keys.joined(separator: ", ")).",
            inputSchema: [
                "type": "object",
                "properties": [
                    "display": ["type": "integer", "minimum": 0, "maximum": 2, "default": 0],
                    "key": ["type": "string", "enum": .array(keys.map { .string($0) })],
                ],
                "required": ["key"], "additionalProperties": false,
            ],
            isMutating: true
        ) { args in
            try await requireReady(host)
            let display = try Arg.int(args, "display", default: 0, range: displays)
            let key = try Arg.string(args, "key", maxLength: 32).lowercased()
            guard let code = keyCodes[key] else {
                throw MCPToolError("Unknown key '\(key)'. Allowed: \(keys.joined(separator: ", ")).")
            }
            let result = await host.runADB(["shell", "input", "-d", String(display), "keyevent", code], timeout: 10, maxOutputBytes: 4096)
            try ensure(result, "keyevent")
            return [.text("pressed \(key) on display \(display)")]
        }
    }

    static func installAPK(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "install_apk",
            description: "Install an APK from an absolute path on this Mac (adb install -r -t -d). Replaces an existing install, allows test-only and downgrades. This is the supported way to put an app on the emulator; the guest's own UI installer blocks external sources like the real car does.",
            inputSchema: [
                "type": "object",
                "properties": [
                    "path": ["type": "string", "description": "Absolute path to a .apk file on this machine"],
                    "grantRuntimePermissions": ["type": "boolean", "default": false],
                ],
                "required": ["path"], "additionalProperties": false,
            ],
            isMutating: true
        ) { args in
            try await requireReady(host)
            let path = try Arg.string(args, "path", maxLength: 4096)
            let grant = try Arg.bool(args, "grantRuntimePermissions", default: false)
            try validateAPKPath(path)
            var arguments = ["install", "-r", "-t", "-d"]
            if grant { arguments.append("-g") }
            arguments.append(path)
            let result = await host.runADB(arguments, timeout: 180, maxOutputBytes: 64 * 1024)
            let text = result.text.trimmed
            guard result.succeeded, text.contains("Success") else {
                throw MCPToolError("install failed: \(result.timedOut ? "timed out after 180 s" : text.prefix(600))")
            }
            return [.text("installed \(URL(fileURLWithPath: path).lastPathComponent): \(text.prefix(200))")]
        }
    }

    static func launchApp(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "launch_app",
            description: "Start an app on a display by package name (resolves its launcher activity) or by explicit activity.",
            inputSchema: [
                "type": "object",
                "properties": [
                    "package": ["type": "string"],
                    "activity": ["type": "string", "description": "Optional; e.g. .MainActivity or com.example.Main"],
                    "display": ["type": "integer", "minimum": 0, "maximum": 2, "default": 0],
                ],
                "required": ["package"], "additionalProperties": false,
            ],
            isMutating: true
        ) { args in
            try await requireReady(host)
            let package = try Arg.identifier(args, "package", pattern: Arg.packagePattern, maxLength: 256)
            let display = try Arg.int(args, "display", default: 0, range: displays)
            let component: String
            if args["activity"] != nil {
                let activity = try Arg.identifier(args, "activity", pattern: Arg.activityPattern, maxLength: 256)
                component = "\(package)/\(activity)"
            } else {
                let resolved = await host.runADB(
                    ["shell", "cmd", "package", "resolve-activity", "--brief", "-c", "android.intent.category.LAUNCHER", ShellQuote.quote(package)],
                    timeout: 15, maxOutputBytes: 16 * 1024
                )
                let candidate = resolved.text.split(separator: "\n").map { String($0).trimmed }.last { $0.contains("/") } ?? ""
                guard resolved.succeeded, Arg.matches(candidate, Arg.componentPattern) else {
                    throw MCPToolError("No launcher activity found for \(package). Is it installed? (\(resolved.text.trimmed.prefix(200)))")
                }
                component = candidate
            }
            let result = await host.runADB(
                ["shell", "am", "start", "--display", String(display), "-n", ShellQuote.quote(component)],
                timeout: 20, maxOutputBytes: 16 * 1024
            )
            let text = result.text.trimmed
            guard result.succeeded, !text.contains("Error"), !text.contains("Exception") else {
                throw MCPToolError("launch failed: \(result.timedOut ? "timed out" : text.prefix(400))")
            }
            return [.text("started \(component) on display \(display)")]
        }
    }

    static func listPackages(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "list_packages",
            description: "Installed packages. Third-party only by default; includeSystem adds the head unit's own apps. Optional substring filter.",
            inputSchema: [
                "type": "object",
                "properties": [
                    "includeSystem": ["type": "boolean", "default": false],
                    "filter": ["type": "string", "maxLength": 64],
                ],
                "additionalProperties": false,
            ],
            isMutating: false
        ) { args in
            try await requireReady(host)
            let includeSystem = try Arg.bool(args, "includeSystem", default: false)
            let filter = try Arg.optionalString(args, "filter", maxLength: 64)?.lowercased()
            var arguments = ["shell", "pm", "list", "packages"]
            if !includeSystem { arguments.append("-3") }
            let result = await host.runADB(arguments, timeout: 20, maxOutputBytes: 512 * 1024)
            try ensure(result, "pm list packages")
            var names = result.text.split(separator: "\n").compactMap { line -> String? in
                let value = String(line).trimmed
                return value.hasPrefix("package:") ? String(value.dropFirst("package:".count)) : nil
            }.sorted()
            if let filter { names = names.filter { $0.lowercased().contains(filter) } }
            let truncated = names.count > 500
            if truncated { names = Array(names.prefix(500)) }
            return [.text(JSONValue.object(["count": .number(Double(names.count)), "truncated": .bool(truncated),
                                            "packages": .array(names.map { .string($0) })]).serializedString)]
        }
    }

    static func logcat(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "logcat",
            description: "Recent logcat lines (threadtime format). lines ≤ 500 (default 200); minPriority one of V,D,I,W,E,F; filter is a case-insensitive substring applied on this side (tag, PID or message).",
            inputSchema: [
                "type": "object",
                "properties": [
                    "lines": ["type": "integer", "minimum": 1, "maximum": 500, "default": 200],
                    "minPriority": ["type": "string", "enum": ["V", "D", "I", "W", "E", "F"]],
                    "filter": ["type": "string", "maxLength": 128],
                ],
                "additionalProperties": false,
            ],
            isMutating: false
        ) { args in
            try await requireReady(host)
            let lines = try Arg.int(args, "lines", default: 200, range: 1...500)
            let filter = try Arg.optionalString(args, "filter", maxLength: 128)?.lowercased()
            var arguments = ["shell", "logcat", "-d", "-v", "threadtime", "-t", "2000"]
            if let priority = try Arg.optionalString(args, "minPriority", maxLength: 1)?.uppercased() {
                guard ["V", "D", "I", "W", "E", "F"].contains(priority) else { throw MCPToolError("minPriority must be one of V, D, I, W, E, F") }
                arguments.append("*:\(priority)")
            }
            let result = await host.runADB(arguments, timeout: 20, maxOutputBytes: 2 * 1024 * 1024)
            try ensure(result, "logcat")
            var output = result.text.split(separator: "\n", omittingEmptySubsequences: true).map(String.init)
            if let filter { output = output.filter { $0.lowercased().contains(filter) } }
            let tail = output.suffix(lines)
            var text = tail.joined(separator: "\n")
            if text.utf8.count > 200 * 1024 { text = String(text.suffix(200 * 1024)) }
            return [.text(text.isEmpty ? "(no matching log lines)" : text)]
        }
    }

    static func uiDump(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "ui_dump",
            description: "Accessibility hierarchy of the driver display as uiautomator XML (bounds, text, resource-id, clickable). Use it to find tap targets without guessing pixels.",
            inputSchema: ["type": "object", "properties": [:], "additionalProperties": false],
            isMutating: false
        ) { _ in
            try await requireReady(host)
            let path = "/data/local/tmp/carmedia-mcp-ui.xml"
            let dump = await host.runADB(["shell", "uiautomator", "dump", "--compressed", path], timeout: 25, maxOutputBytes: 8 * 1024)
            guard dump.succeeded, !dump.text.contains("ERROR") else {
                throw MCPToolError("uiautomator dump failed: \(dump.timedOut ? "timed out" : dump.text.trimmed.prefix(300))")
            }
            let content = await host.runADB(["shell", "cat", path], timeout: 15, maxOutputBytes: 400 * 1024)
            _ = await host.runADB(["shell", "rm", "-f", path], timeout: 5, maxOutputBytes: 1024)
            try ensure(content, "read ui dump")
            var xml = content.text
            if content.truncated { xml += "\n<!-- truncated -->" }
            return [.text(xml)]
        }
    }

    static func getVehicle(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "get_vehicle",
            description: "Current vehicle signals as shown in the app's vehicle panel: speed, gear, fuel, battery, outside temperature, ready state.",
            inputSchema: ["type": "object", "properties": [:], "additionalProperties": false],
            isMutating: false
        ) { _ in
            let state = await host.vehicleState()
            return [.text(state.json.serializedString)]
        }
    }

    static func setVehicle(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "set_vehicle",
            description: "Set vehicle signals (any subset). speedKmh 0…180, gear P|R|N|D, fuelLevelPercent and batteryLevelPercent 0…100, outsideTemperatureC -30…45, ready true|false. Changes go through the app's vehicle panel so its sliders follow.",
            inputSchema: [
                "type": "object",
                "properties": [
                    "speedKmh": ["type": "number", "minimum": 0, "maximum": 180],
                    "gear": ["type": "string", "enum": ["P", "R", "N", "D"]],
                    "fuelLevelPercent": ["type": "number", "minimum": 0, "maximum": 100],
                    "batteryLevelPercent": ["type": "number", "minimum": 0, "maximum": 100],
                    "outsideTemperatureC": ["type": "number", "minimum": -30, "maximum": 45],
                    "ready": ["type": "boolean"],
                ],
                "additionalProperties": false,
            ],
            isMutating: true
        ) { args in
            try await requireReady(host)
            var changes: [VehicleChange] = []
            // Gear before speed: leaving P restores the configured speed, so an agent that sets
            // both in one call ends with the speed it asked for.
            if let gear = try Arg.optionalString(args, "gear", maxLength: 1)?.uppercased() {
                guard VehicleChange.gears.contains(gear) else { throw MCPToolError("gear must be P, R, N or D") }
                changes.append(.gear(gear))
            }
            if args["ready"] != nil { changes.append(.ready(try Arg.bool(args, "ready", default: false))) }
            if args["speedKmh"] != nil { changes.append(.speed(try Arg.double(args, "speedKmh", range: VehicleChange.speedRange))) }
            if args["fuelLevelPercent"] != nil { changes.append(.fuelLevel(try Arg.double(args, "fuelLevelPercent", range: VehicleChange.percentRange))) }
            if args["batteryLevelPercent"] != nil { changes.append(.batteryLevel(try Arg.double(args, "batteryLevelPercent", range: VehicleChange.percentRange))) }
            if args["outsideTemperatureC"] != nil { changes.append(.outsideTemperature(try Arg.double(args, "outsideTemperatureC", range: VehicleChange.temperatureRange))) }
            guard !changes.isEmpty else { throw MCPToolError("Provide at least one of speedKmh, gear, fuelLevelPercent, batteryLevelPercent, outsideTemperatureC, ready.") }

            var applied: [String: JSONValue] = [:]
            var failures: [String] = []
            for change in changes {
                let result = await host.applyVehicle(change)
                applied[change.fieldName] = .string(result.message)
                if !result.succeeded { failures.append("\(change.fieldName): \(result.message)") }
            }
            let state = await host.vehicleState()
            let summary = JSONValue.object(["applied": .object(applied), "state": state.json]).serializedString
            if !failures.isEmpty { throw MCPToolError("Some changes failed — \(failures.joined(separator: "; ")). Current state: \(state.json.serializedString)") }
            return [.text(summary)]
        }
    }

    // MARK: - Shared checks

    static func requireReady(_ host: MCPHost) async throws {
        let status = await host.emulatorStatus()
        guard status.isReady else {
            throw MCPToolError("Emulator is not ready (phase: \(status.phase)). Start it from the CarMedia Emulator app first.")
        }
    }

    static func requireGeometry(_ host: MCPHost, _ display: Int) async throws -> DisplayGeometry {
        guard let geometry = await host.displayGeometry(display) else {
            throw MCPToolError("Display \(display) is not available on the guest right now.")
        }
        return geometry
    }

    static func ensure(_ result: ADBResult, _ what: String) throws {
        guard result.succeeded else {
            throw MCPToolError("\(what) failed: \(result.timedOut ? "timed out" : result.text.trimmed.prefix(400))")
        }
    }

    /// The path is used as a local argv entry (never a shell string), so the checks here are
    /// about intent: a real, readable .apk on this machine, not a device, socket or directory.
    static func validateAPKPath(_ path: String) throws {
        guard path.hasPrefix("/") else { throw MCPToolError("path must be absolute") }
        guard path.lowercased().hasSuffix(".apk") else { throw MCPToolError("path must point to a .apk file") }
        guard !path.contains("\0") else { throw MCPToolError("invalid path") }
        var isDirectory: ObjCBool = false
        guard FileManager.default.fileExists(atPath: path, isDirectory: &isDirectory), !isDirectory.boolValue else {
            throw MCPToolError("no such file: \(path)")
        }
        guard let attributes = try? FileManager.default.attributesOfItem(atPath: path),
              (attributes[.type] as? FileAttributeType) == .typeRegular,
              let size = attributes[.size] as? NSNumber else {
            throw MCPToolError("not a regular file: \(path)")
        }
        guard size.intValue > 0, size.intValue <= 500 * 1024 * 1024 else {
            throw MCPToolError("APK size must be between 1 byte and 500 MB")
        }
        guard FileManager.default.isReadableFile(atPath: path) else { throw MCPToolError("file is not readable: \(path)") }
    }
}

// MARK: - Argument parsing

enum Arg {
    static let packagePattern = "^[A-Za-z][A-Za-z0-9_]*(\\.[A-Za-z][A-Za-z0-9_]*)+$"
    static let activityPattern = "^\\.?[A-Za-z_][A-Za-z0-9_.]*$"
    static let componentPattern = "^[A-Za-z][A-Za-z0-9_.]*/\\.?[A-Za-z_][A-Za-z0-9_.$]*$"
    /// Android permission names, e.g. android.permission.CAMERA or a vendor one.
    static let permissionPattern = "^[A-Za-z][A-Za-z0-9_]*(\\.[A-Za-z0-9_]+)+$"
    /// System property names, e.g. ro.build.fingerprint or persist.sys.locale.
    static let propertyPattern = "^[A-Za-z][A-Za-z0-9_.-]*$"

    static func int(_ args: JSONValue, _ key: String, default defaultValue: Int? = nil, range: ClosedRange<Int>) throws -> Int {
        guard let raw = args[key], !raw.isNull else {
            if let defaultValue { return defaultValue }
            throw MCPToolError("missing required integer '\(key)'")
        }
        guard let value = raw.intValue else { throw MCPToolError("'\(key)' must be an integer") }
        guard range.contains(value) else { throw MCPToolError("'\(key)' must be between \(range.lowerBound) and \(range.upperBound), got \(value)") }
        return value
    }

    static func double(_ args: JSONValue, _ key: String, range: ClosedRange<Double>) throws -> Double {
        guard let raw = args[key], let value = raw.doubleValue, value.isFinite else { throw MCPToolError("'\(key)' must be a number") }
        guard range.contains(value) else { throw MCPToolError("'\(key)' must be between \(range.lowerBound) and \(range.upperBound), got \(value)") }
        return value
    }

    static func bool(_ args: JSONValue, _ key: String, default defaultValue: Bool) throws -> Bool {
        guard let raw = args[key], !raw.isNull else { return defaultValue }
        guard let value = raw.boolValue else { throw MCPToolError("'\(key)' must be true or false") }
        return value
    }

    static func string(_ args: JSONValue, _ key: String, maxLength: Int) throws -> String {
        guard let value = try optionalString(args, key, maxLength: maxLength) else { throw MCPToolError("missing required string '\(key)'") }
        return value
    }

    static func optionalString(_ args: JSONValue, _ key: String, maxLength: Int) throws -> String? {
        guard let raw = args[key], !raw.isNull else { return nil }
        guard let value = raw.stringValue else { throw MCPToolError("'\(key)' must be a string") }
        guard value.count <= maxLength else { throw MCPToolError("'\(key)' is longer than \(maxLength) characters") }
        guard !value.contains("\0") else { throw MCPToolError("'\(key)' contains an invalid character") }
        return value
    }

    static func identifier(_ args: JSONValue, _ key: String, pattern: String, maxLength: Int) throws -> String {
        let value = try string(args, key, maxLength: maxLength)
        guard matches(value, pattern) else { throw MCPToolError("'\(key)' has an invalid format: \(value)") }
        return value
    }

    static func matches(_ value: String, _ pattern: String) -> Bool {
        value.range(of: pattern, options: .regularExpression) != nil
    }
}

/// Single-quotes a value for the device shell. Callers validate the charset first; this is
/// defence in depth for the one class of argument (component names) that may carry `$`.
enum ShellQuote {
    static func quote(_ value: String) -> String {
        precondition(!value.contains("'"), "value must not contain a single quote")
        return "'" + value + "'"
    }
}

extension String {
    var trimmed: String { trimmingCharacters(in: .whitespacesAndNewlines) }
}
