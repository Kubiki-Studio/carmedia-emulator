import Foundation

// The escape hatch. Everything else in this module is a narrow, validated operation; this one
// hands the agent the device shell. It exists only while the user has advanced mode switched
// on in the app, is hidden from `tools/list` otherwise, and is refused by `tools/call` even if
// an agent remembers the name from an earlier session.
extension EmulatorTools {
    static func adbShell(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "adb_shell",
            description: """
            Run an arbitrary command in the emulator's shell (adb shell). Available only while \
            advanced mode is enabled in the CarMedia Emulator app. There are no guard rails here: \
            the command runs as root on the guest and can break the running image. Prefer the \
            specific tools (install_apk, grant_permission, set_vehicle, …) when one fits.
            """,
            inputSchema: [
                "type": "object",
                "properties": [
                    "command": ["type": "string", "maxLength": 2000, "description": "Shell command, e.g. 'dumpsys window | head -40'"],
                    "timeoutSeconds": ["type": "integer", "minimum": 1, "maximum": 120, "default": 30],
                ],
                "required": ["command"], "additionalProperties": false,
            ],
            isMutating: true,
            requiresAdvanced: true
        ) { args in
            try await requireReady(host)
            let command = try Arg.string(args, "command", maxLength: 2000)
            guard !command.trimmed.isEmpty else { throw MCPToolError("'command' is empty") }
            let timeout = try Arg.int(args, "timeoutSeconds", default: 30, range: 1...120)
            let result = await host.runADB(["shell", command], timeout: TimeInterval(timeout), maxOutputBytes: 1024 * 1024)
            var text = result.text
            if result.truncated { text += "\n… output truncated" }
            if result.timedOut { text += "\n… timed out after \(timeout) s" }
            let summary = "exit=\(result.status)\n\(text.trimmed)"
            // A non-zero exit is information for the agent, not a transport failure, so it is
            // reported as ordinary content rather than an error result.
            return [.text(summary.isEmpty ? "(no output)" : summary)]
        }
    }
}
