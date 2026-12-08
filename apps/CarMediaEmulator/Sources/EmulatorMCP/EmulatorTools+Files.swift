import Foundation

// Text entry and file transfer. The file tools are the only ones that reach the Mac's
// filesystem, so they are the most constrained: pushes read a real file the caller names,
// pulls refuse system directories and will not silently overwrite.
extension EmulatorTools {
    /// Guest directories a push may write into. Everything else — /system, /vendor, /apex —
    /// is part of the image and writing there can wedge the running emulator.
    static let writableGuestRoots = ["/sdcard/", "/storage/", "/data/local/tmp/"]
    /// Mac directories a pull must never write into. Deliberately excludes `/var`: on macOS
    /// the per-user temporary directory lives under `/var/folders`, which is a perfectly
    /// reasonable place to drop a pulled file.
    static let forbiddenLocalRoots = ["/System/", "/Library/", "/usr/", "/bin/", "/sbin/", "/etc/", "/private/etc/", "/Applications/"]

    static func inputText(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "input_text",
            description: "Type text into the focused field on a display. ASCII only — `adb input text` cannot send Cyrillic or emoji. Tap the field first.",
            inputSchema: [
                "type": "object",
                "properties": [
                    "display": ["type": "integer", "minimum": 0, "maximum": 2, "default": 0],
                    "text": ["type": "string", "maxLength": 500],
                ],
                "required": ["text"], "additionalProperties": false,
            ],
            isMutating: true
        ) { args in
            try await requireReady(host)
            let display = try Arg.int(args, "display", default: 0, range: displays)
            let text = try Arg.string(args, "text", maxLength: 500)
            guard !text.isEmpty else { throw MCPToolError("'text' is empty") }
            guard !text.contains("'") else {
                throw MCPToolError("'text' must not contain a single quote; adb cannot pass it through the device shell safely.")
            }
            guard text.allSatisfy({ $0.isASCII && !$0.unicodeScalars.contains { scalar in scalar.value < 0x20 } }) else {
                throw MCPToolError("'text' must be printable ASCII: adb input text cannot send other characters.")
            }
            let result = await host.runADB(["shell", "input", "-d", String(display), "text", ShellQuote.quote(text)],
                                           timeout: 20, maxOutputBytes: 8 * 1024)
            try ensure(result, "input text")
            return [.text("typed \(text.count) characters on display \(display)")]
        }
    }

    static func pushFile(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "push_file",
            description: "Copy a file from this Mac to the emulator. The destination must be under /sdcard/, /storage/ or /data/local/tmp/ — the read-only image partitions are off limits.",
            inputSchema: [
                "type": "object",
                "properties": [
                    "localPath": ["type": "string", "description": "Absolute path on this Mac"],
                    "devicePath": ["type": "string", "description": "Absolute path on the emulator"],
                ],
                "required": ["localPath", "devicePath"], "additionalProperties": false,
            ],
            isMutating: true
        ) { args in
            try await requireReady(host)
            let localPath = try Arg.string(args, "localPath", maxLength: 4096)
            let devicePath = try Arg.string(args, "devicePath", maxLength: 4096)
            try validateLocalSource(localPath)
            try validateGuestDestination(devicePath)
            let result = await host.runADB(["push", localPath, devicePath], timeout: 180, maxOutputBytes: 64 * 1024)
            let text = result.text.trimmed
            guard result.succeeded, !text.lowercased().contains("error"), !text.lowercased().contains("failed") else {
                throw MCPToolError("push failed: \(result.timedOut ? "timed out" : text.prefix(400))")
            }
            return [.text("pushed \(URL(fileURLWithPath: localPath).lastPathComponent) → \(devicePath). \(text.prefix(200))")]
        }
    }

    static func pullFile(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "pull_file",
            description: "Copy a file from the emulator to this Mac. Will not overwrite an existing file unless overwrite=true, and refuses to write into system directories.",
            inputSchema: [
                "type": "object",
                "properties": [
                    "devicePath": ["type": "string", "description": "Absolute path on the emulator"],
                    "localPath": ["type": "string", "description": "Absolute destination path on this Mac"],
                    "overwrite": ["type": "boolean", "default": false],
                ],
                "required": ["devicePath", "localPath"], "additionalProperties": false,
            ],
            isMutating: false
        ) { args in
            try await requireReady(host)
            let devicePath = try Arg.string(args, "devicePath", maxLength: 4096)
            let localPath = try Arg.string(args, "localPath", maxLength: 4096)
            let overwrite = try Arg.bool(args, "overwrite", default: false)
            guard devicePath.hasPrefix("/"), !devicePath.contains("\0") else {
                throw MCPToolError("'devicePath' must be an absolute path on the emulator")
            }
            try validateLocalDestination(localPath, overwrite: overwrite)
            let result = await host.runADB(["pull", devicePath, localPath], timeout: 180, maxOutputBytes: 64 * 1024)
            let text = result.text.trimmed
            guard result.succeeded, !text.lowercased().contains("error"), !text.lowercased().contains("does not exist") else {
                throw MCPToolError("pull failed: \(result.timedOut ? "timed out" : text.prefix(400))")
            }
            return [.text("pulled \(devicePath) → \(localPath). \(text.prefix(200))")]
        }
    }

    // MARK: Path guards

    static func validateLocalSource(_ path: String) throws {
        guard path.hasPrefix("/"), !path.contains("\0") else { throw MCPToolError("'localPath' must be absolute") }
        var isDirectory: ObjCBool = false
        guard FileManager.default.fileExists(atPath: path, isDirectory: &isDirectory), !isDirectory.boolValue else {
            throw MCPToolError("no such file on this Mac: \(path)")
        }
        guard FileManager.default.isReadableFile(atPath: path) else { throw MCPToolError("file is not readable: \(path)") }
        guard let attributes = try? FileManager.default.attributesOfItem(atPath: path),
              (attributes[.type] as? FileAttributeType) == .typeRegular,
              let size = attributes[.size] as? NSNumber, size.intValue <= 1_073_741_824 else {
            throw MCPToolError("'localPath' must be a regular file of at most 1 GB")
        }
    }

    static func validateGuestDestination(_ path: String) throws {
        guard path.hasPrefix("/"), !path.contains("\0") else { throw MCPToolError("'devicePath' must be absolute") }
        guard !path.contains("..") else { throw MCPToolError("'devicePath' must not contain '..'") }
        guard writableGuestRoots.contains(where: { path.hasPrefix($0) }) else {
            throw MCPToolError("'devicePath' must be under one of \(writableGuestRoots.joined(separator: ", ")) — the image partitions are read-only.")
        }
    }

    static func validateLocalDestination(_ path: String, overwrite: Bool) throws {
        guard path.hasPrefix("/"), !path.contains("\0") else { throw MCPToolError("'localPath' must be absolute") }
        guard !path.contains("..") else { throw MCPToolError("'localPath' must not contain '..'") }
        guard !forbiddenLocalRoots.contains(where: { path.hasPrefix($0) }) else {
            throw MCPToolError("refusing to write into a system directory: \(path)")
        }
        let parent = (path as NSString).deletingLastPathComponent
        var parentIsDirectory: ObjCBool = false
        guard FileManager.default.fileExists(atPath: parent, isDirectory: &parentIsDirectory), parentIsDirectory.boolValue else {
            throw MCPToolError("destination folder does not exist: \(parent)")
        }
        guard FileManager.default.isWritableFile(atPath: parent) else {
            throw MCPToolError("destination folder is not writable: \(parent)")
        }
        if FileManager.default.fileExists(atPath: path), !overwrite {
            throw MCPToolError("\(path) already exists; pass overwrite=true to replace it")
        }
    }
}
