import Foundation

// Permissions and app lifecycle. Destructive operations refuse to touch the head unit's own
// packages: wiping the data of the Lixiang shell or uninstalling a system app leaves the
// emulator in a state the user would have to reflash out of, and an agent has no way to know
// that. Advanced mode (raw shell) deliberately bypasses these guards.
extension EmulatorTools {
    /// Packages that make up the head unit itself. `android` is the framework package.
    static let protectedPackages: Set<String> = ["android"]
    static let protectedPrefixes = [
        "com.android.", "com.google.android.", "android.",
        "com.lixiang.", "com.chehejia.", "com.liauto.", "com.carmedia.",
    ]

    static func isProtected(_ package: String) -> Bool {
        if protectedPackages.contains(package) { return true }
        return protectedPrefixes.contains { package.hasPrefix($0) }
    }

    static func ensureNotProtected(_ package: String, action: String) throws {
        guard !isProtected(package) else {
            throw MCPToolError("\(action) is refused for \(package): it belongs to the head unit itself. Use the advanced-mode shell if you really mean it.")
        }
    }

    static func grantPermission(_ host: MCPHost) -> MCPTool { permissionTool(host, grant: true) }
    static func revokePermission(_ host: MCPHost) -> MCPTool { permissionTool(host, grant: false) }

    private static func permissionTool(_ host: MCPHost, grant: Bool) -> MCPTool {
        let verb = grant ? "grant" : "revoke"
        return MCPTool(
            name: "\(verb)_permission",
            description: "\(grant ? "Grant" : "Revoke") a runtime permission for an app, e.g. android.permission.ACCESS_FINE_LOCATION. Only runtime permissions can be changed this way; install-time ones are fixed by the manifest.",
            inputSchema: [
                "type": "object",
                "properties": [
                    "package": ["type": "string"],
                    "permission": ["type": "string", "description": "Full name, e.g. android.permission.CAMERA"],
                ],
                "required": ["package", "permission"], "additionalProperties": false,
            ],
            isMutating: true
        ) { args in
            try await requireReady(host)
            let package = try Arg.identifier(args, "package", pattern: Arg.packagePattern, maxLength: 256)
            let permission = try Arg.identifier(args, "permission", pattern: Arg.permissionPattern, maxLength: 256)
            let result = await host.runADB(
                ["shell", "pm", verb, ShellQuote.quote(package), ShellQuote.quote(permission)],
                timeout: 20, maxOutputBytes: 16 * 1024
            )
            let text = result.text.trimmed
            guard result.succeeded, text.isEmpty || !text.lowercased().contains("exception"), !text.contains("Error") else {
                throw MCPToolError("pm \(verb) failed: \(result.timedOut ? "timed out" : text.prefix(400))")
            }
            return [.text("\(verb)ed \(permission) for \(package)")]
        }
    }

    static func listPermissions(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "list_permissions",
            description: "Permissions an app declares and which of them are currently granted.",
            inputSchema: [
                "type": "object",
                "properties": ["package": ["type": "string"]],
                "required": ["package"], "additionalProperties": false,
            ],
            isMutating: false
        ) { args in
            try await requireReady(host)
            let package = try Arg.identifier(args, "package", pattern: Arg.packagePattern, maxLength: 256)
            let result = await host.runADB(["shell", "dumpsys", "package", ShellQuote.quote(package)],
                                           timeout: 25, maxOutputBytes: 1024 * 1024)
            try ensure(result, "dumpsys package")
            guard result.text.contains("Package [") else {
                throw MCPToolError("Package \(package) is not installed.")
            }
            let parsed = PackageDump.permissions(result.text)
            return [.text(JSONValue.object([
                "package": .string(package),
                "declared": .array(parsed.declared.map { .string($0) }),
                "granted": .array(parsed.granted.map { .string($0) }),
            ]).serializedString)]
        }
    }

    static func appInfo(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "app_info",
            description: "Version, SDK levels, install path and install time of an installed app.",
            inputSchema: [
                "type": "object",
                "properties": ["package": ["type": "string"]],
                "required": ["package"], "additionalProperties": false,
            ],
            isMutating: false
        ) { args in
            try await requireReady(host)
            let package = try Arg.identifier(args, "package", pattern: Arg.packagePattern, maxLength: 256)
            let result = await host.runADB(["shell", "dumpsys", "package", ShellQuote.quote(package)],
                                           timeout: 25, maxOutputBytes: 1024 * 1024)
            try ensure(result, "dumpsys package")
            guard result.text.contains("Package [") else {
                throw MCPToolError("Package \(package) is not installed.")
            }
            var info: [String: JSONValue] = ["package": .string(package)]
            for (key, field) in [("versionName", "versionName"), ("versionCode", "versionCode"),
                                 ("minSdk", "minSdk"), ("targetSdk", "targetSdk"),
                                 ("codePath", "codePath"), ("firstInstallTime", "firstInstallTime"),
                                 ("lastUpdateTime", "lastUpdateTime"), ("installerPackageName", "installerPackageName")] {
                if let value = PackageDump.field(field, in: result.text) { info[key] = .string(value) }
            }
            info["isSystemPackage"] = .bool(isProtected(package))
            return [.text(JSONValue.object(info).serializedString)]
        }
    }

    static func uninstallApp(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "uninstall_app",
            description: "Uninstall an app. Refused for the head unit's own packages.",
            inputSchema: [
                "type": "object",
                "properties": ["package": ["type": "string"]],
                "required": ["package"], "additionalProperties": false,
            ],
            isMutating: true
        ) { args in
            try await requireReady(host)
            let package = try Arg.identifier(args, "package", pattern: Arg.packagePattern, maxLength: 256)
            try ensureNotProtected(package, action: "uninstall")
            let result = await host.runADB(["uninstall", package], timeout: 60, maxOutputBytes: 16 * 1024)
            let text = result.text.trimmed
            guard result.succeeded, text.contains("Success") else {
                throw MCPToolError("uninstall failed: \(result.timedOut ? "timed out" : text.prefix(400))")
            }
            return [.text("uninstalled \(package)")]
        }
    }

    static func clearAppData(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "clear_app_data",
            description: "Wipe an app's data and caches (pm clear), as if freshly installed. Refused for the head unit's own packages.",
            inputSchema: [
                "type": "object",
                "properties": ["package": ["type": "string"]],
                "required": ["package"], "additionalProperties": false,
            ],
            isMutating: true
        ) { args in
            try await requireReady(host)
            let package = try Arg.identifier(args, "package", pattern: Arg.packagePattern, maxLength: 256)
            try ensureNotProtected(package, action: "clearing data")
            let result = await host.runADB(["shell", "pm", "clear", ShellQuote.quote(package)],
                                           timeout: 40, maxOutputBytes: 16 * 1024)
            let text = result.text.trimmed
            guard result.succeeded, text.contains("Success") else {
                throw MCPToolError("pm clear failed: \(result.timedOut ? "timed out" : text.prefix(400))")
            }
            return [.text("cleared data of \(package)")]
        }
    }

    static func forceStop(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "force_stop",
            description: "Stop an app's processes (am force-stop). Recoverable: the app starts again when launched or when the system restarts it.",
            inputSchema: [
                "type": "object",
                "properties": ["package": ["type": "string"]],
                "required": ["package"], "additionalProperties": false,
            ],
            isMutating: true
        ) { args in
            try await requireReady(host)
            let package = try Arg.identifier(args, "package", pattern: Arg.packagePattern, maxLength: 256)
            let result = await host.runADB(["shell", "am", "force-stop", ShellQuote.quote(package)],
                                           timeout: 20, maxOutputBytes: 16 * 1024)
            try ensure(result, "am force-stop")
            return [.text("force-stopped \(package)")]
        }
    }
}

/// Small parser for `dumpsys package` output, kept separate so it can be unit-tested against
/// captured text without an emulator.
enum PackageDump {
    static func field(_ name: String, in dump: String) -> String? {
        for rawLine in dump.split(separator: "\n") {
            let line = rawLine.trimmingCharacters(in: .whitespaces)
            guard line.hasPrefix("\(name)=") else { continue }
            let value = line.dropFirst(name.count + 1)
            // Some fields share a line with others, e.g. "versionCode=30 minSdk=30 targetSdk=30".
            return value.split(separator: " ").first.map(String.init)
        }
        return nil
    }

    /// Declared permissions and the subset currently granted. Handles both the
    /// "requested permissions:" list and the per-user "runtime permissions:" block.
    static func permissions(_ dump: String) -> (declared: [String], granted: [String]) {
        var declared: [String] = []
        var granted: [String] = []
        var section: String?

        for rawLine in dump.split(separator: "\n") {
            let line = rawLine.trimmingCharacters(in: .whitespaces)
            if line.hasSuffix("permissions:") {
                section = line
                continue
            }
            guard let current = section else { continue }
            guard line.hasPrefix("android.permission.") || line.hasPrefix("com.") || line.hasPrefix("android.car.permission.") else {
                // Any non-permission line ends the block.
                if !line.isEmpty, !line.hasPrefix("android."), !line.hasPrefix("com.") { section = nil }
                continue
            }
            let name = line.split(separator: ":").first.map(String.init)?.trimmed ?? line
            if current.contains("requested") || current.contains("install") || current.contains("declared") {
                if !declared.contains(name) { declared.append(name) }
            }
            if current.contains("runtime") || current.contains("install") {
                if line.contains("granted=true"), !granted.contains(name) { granted.append(name) }
            }
            if !declared.contains(name) { declared.append(name) }
        }
        return (declared.sorted(), granted.sorted())
    }
}
