import Foundation

// Display geometry and device state. Density and size changes are exactly the kind of thing
// that makes the Lixiang shell unusable, so every tool here takes an explicit `reset` and
// says so in its description.
extension EmulatorTools {
    static let densityRange: ClosedRange<Int> = 80...640
    static let displayEdgeRange: ClosedRange<Int> = 200...4096

    static func setDisplayDensity(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "set_display_density",
            description: "Change a display's DPI (wm density), or restore the image default with reset=true. The head unit ships 160 dpi; large changes can make the Lixiang shell unusable, so reset when done.",
            inputSchema: [
                "type": "object",
                "properties": [
                    "display": ["type": "integer", "minimum": 0, "maximum": 2, "default": 0],
                    "density": ["type": "integer", "minimum": 80, "maximum": 640],
                    "reset": ["type": "boolean", "default": false],
                ],
                "additionalProperties": false,
            ],
            isMutating: true
        ) { args in
            try await requireReady(host)
            let display = try Arg.int(args, "display", default: 0, range: displays)
            _ = try await requireGeometry(host, display)
            let reset = try Arg.bool(args, "reset", default: false)
            let argument: String
            if reset {
                argument = "reset"
            } else {
                guard args["density"] != nil else {
                    throw MCPToolError("Provide 'density' or reset=true.")
                }
                argument = String(try Arg.int(args, "density", range: densityRange))
            }
            let result = await host.runADB(["shell", "wm", "density", argument, "-d", String(display)],
                                           timeout: 20, maxOutputBytes: 8 * 1024)
            try ensure(result, "wm density")
            let now = await host.runADB(["shell", "wm", "density", "-d", String(display)], timeout: 15, maxOutputBytes: 8 * 1024)
            return [.text("display \(display) density \(reset ? "reset" : "set to \(argument)"). \(now.text.trimmed)")]
        }
    }

    static func setDisplaySize(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "set_display_size",
            description: "Change a display's resolution (wm size), or restore the image default with reset=true. Driver and passenger are 2880×1620, HUD is 800×320; changing this rescales the whole shell, so reset when done.",
            inputSchema: [
                "type": "object",
                "properties": [
                    "display": ["type": "integer", "minimum": 0, "maximum": 2, "default": 0],
                    "width": ["type": "integer", "minimum": 200, "maximum": 4096],
                    "height": ["type": "integer", "minimum": 200, "maximum": 4096],
                    "reset": ["type": "boolean", "default": false],
                ],
                "additionalProperties": false,
            ],
            isMutating: true
        ) { args in
            try await requireReady(host)
            let display = try Arg.int(args, "display", default: 0, range: displays)
            _ = try await requireGeometry(host, display)
            let reset = try Arg.bool(args, "reset", default: false)
            let argument: String
            if reset {
                argument = "reset"
            } else {
                guard args["width"] != nil, args["height"] != nil else {
                    throw MCPToolError("Provide both 'width' and 'height', or reset=true.")
                }
                let width = try Arg.int(args, "width", range: displayEdgeRange)
                let height = try Arg.int(args, "height", range: displayEdgeRange)
                argument = "\(width)x\(height)"
            }
            let result = await host.runADB(["shell", "wm", "size", argument, "-d", String(display)],
                                           timeout: 25, maxOutputBytes: 8 * 1024)
            try ensure(result, "wm size")
            let now = await host.runADB(["shell", "wm", "size", "-d", String(display)], timeout: 15, maxOutputBytes: 8 * 1024)
            return [.text("display \(display) size \(reset ? "reset" : "set to \(argument)"). \(now.text.trimmed)")]
        }
    }

    static func currentActivity(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "current_activity",
            description: "Which activity is in the foreground on each display. Useful to confirm a launch or navigation actually happened.",
            inputSchema: ["type": "object", "properties": [:], "additionalProperties": false],
            isMutating: false
        ) { _ in
            try await requireReady(host)
            let result = await host.runADB(["shell", "dumpsys", "activity", "activities"],
                                           timeout: 25, maxOutputBytes: 2 * 1024 * 1024)
            try ensure(result, "dumpsys activity")
            // Filter on this side: no shell pipeline, no quoting questions.
            let lines = result.text
                .split(separator: "\n")
                .map { String($0).trimmed }
                .filter { $0.contains("ResumedActivity") }
            guard !lines.isEmpty else { return [.text("(no resumed activity reported)")] }
            return [.text(lines.joined(separator: "\n"))]
        }
    }

    static func getProp(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "get_prop",
            description: "Read Android system properties: one exact 'name', or every property starting with 'prefix'. Read-only.",
            inputSchema: [
                "type": "object",
                "properties": [
                    "name": ["type": "string", "maxLength": 128],
                    "prefix": ["type": "string", "maxLength": 128],
                ],
                "additionalProperties": false,
            ],
            isMutating: false
        ) { args in
            try await requireReady(host)
            if let name = try Arg.optionalString(args, "name", maxLength: 128) {
                guard Arg.matches(name, Arg.propertyPattern) else {
                    throw MCPToolError("'name' is not a valid property name: \(name)")
                }
                let result = await host.runADB(["shell", "getprop", ShellQuote.quote(name)], timeout: 15, maxOutputBytes: 32 * 1024)
                try ensure(result, "getprop")
                let value = result.text.trimmed
                return [.text(value.isEmpty ? "(property \(name) is not set)" : "\(name)=\(value)")]
            }

            guard let prefix = try Arg.optionalString(args, "prefix", maxLength: 128) else {
                throw MCPToolError("Provide either 'name' or 'prefix'.")
            }
            let result = await host.runADB(["shell", "getprop"], timeout: 20, maxOutputBytes: 512 * 1024)
            try ensure(result, "getprop")
            // Lines look like: [ro.build.type]: [user]
            let matches = result.text.split(separator: "\n").compactMap { rawLine -> String? in
                let line = String(rawLine).trimmed
                guard line.hasPrefix("["), let close = line.firstIndex(of: "]") else { return nil }
                let name = String(line[line.index(after: line.startIndex)..<close])
                guard name.hasPrefix(prefix) else { return nil }
                return line
            }
            guard !matches.isEmpty else { return [.text("(no properties start with \(prefix))")] }
            let capped = matches.prefix(400)
            return [.text(capped.joined(separator: "\n") + (matches.count > capped.count ? "\n… \(matches.count - capped.count) more" : ""))]
        }
    }
}
