import Foundation

// The app's mirror windows. These are macOS windows owned by CarMedia Emulator, not anything
// inside the guest, so they go through the host rather than adb. Opening a window starts a
// frame stream; closing it stops one, which is why they are marked as mutating.
extension EmulatorTools {
    static let screenNames = [0: "driver", 1: "passenger", 2: "hud"]

    static func listDisplays(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "list_displays",
            description: "The three emulator screens and whether their mirror window is currently open in the app.",
            inputSchema: ["type": "object", "properties": [:], "additionalProperties": false],
            isMutating: false
        ) { _ in
            let open = await host.displayWindows()
            var entries: [JSONValue] = []
            for display in displays {
                let geometry = await host.displayGeometry(display)
                entries.append([
                    "display": .number(Double(display)),
                    "name": .string(screenNames[display] ?? "display \(display)"),
                    "width": geometry.map { .number(Double($0.width)) } ?? .null,
                    "height": geometry.map { .number(Double($0.height)) } ?? .null,
                    "windowOpen": .bool(open[display] ?? false),
                ])
            }
            return [.text(JSONValue.object(["displays": .array(entries)]).serializedString)]
        }
    }

    static func openDisplay(_ host: MCPHost) -> MCPTool { windowTool(host, open: true) }
    static func closeDisplay(_ host: MCPHost) -> MCPTool { windowTool(host, open: false) }

    private static func windowTool(_ host: MCPHost, open: Bool) -> MCPTool {
        MCPTool(
            name: open ? "open_display" : "close_display",
            description: open
                ? "Open the mirror window for a screen in the CarMedia Emulator app: 0 driver, 1 passenger, 2 HUD. Screenshots work without this; the window is for a human to watch."
                : "Close the mirror window for a screen. Frames for that screen stop streaming.",
            inputSchema: [
                "type": "object",
                "properties": ["display": ["type": "integer", "minimum": 0, "maximum": 2]],
                "required": ["display"], "additionalProperties": false,
            ],
            isMutating: true
        ) { args in
            let display = try Arg.int(args, "display", range: displays)
            if open { try await requireReady(host) }
            let already = await host.displayWindows()[display] ?? false
            if already == open {
                return [.text("\(screenNames[display] ?? "display \(display)") window is already \(open ? "open" : "closed")")]
            }
            if let failure = await host.setDisplayWindow(display, open: open) {
                throw MCPToolError(failure)
            }
            return [.text("\(open ? "opened" : "closed") the \(screenNames[display] ?? "display \(display)") window")]
        }
    }
}
