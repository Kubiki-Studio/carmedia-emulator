import AppKit
import EmulatorMCP
import Foundation

/// Agents we hand a ready-made configuration for. `json` is the near-universal
/// `mcpServers` block that VS Code, Windsurf and most other clients accept.
enum MCPClientKind: String, CaseIterable, Hashable, Identifiable {
    case claudeCode
    case codex
    case cursor
    case json

    var id: String { rawValue }

    var title: String {
        switch self {
        case .claudeCode: return "Claude Code"
        case .codex: return "Codex"
        case .cursor: return "Cursor"
        case .json: return "JSON"
        }
    }
}

/// Owns the MCP server's lifecycle while the launcher is attached.
///
/// Rules, in order of precedence:
/// 1. Detaching the launcher stops the server immediately and revokes its token.
/// 2. It is off by default. The user's choice persists, the session token never does.
/// 3. Every start mints a new token, so a value copied yesterday is useless today.
@MainActor
final class MCPController: ObservableObject {
    // Require a fresh opt-in for existing installations when switching to the local-only app.
    private static let enabledKey = "mcp.local.enabled"
    private static let advancedKey = "mcp.advanced"

    @Published var isEnabled: Bool {
        didSet {
            UserDefaults.standard.set(isEnabled, forKey: Self.enabledKey)
            reconcile()
        }
    }

    /// Raw `adb_shell`. Read live by the tool registry, so flipping it takes effect at once
    /// without restarting the server or rotating the token the user already pasted.
    @Published var isAdvancedEnabled: Bool {
        didSet {
            UserDefaults.standard.set(isAdvancedEnabled, forKey: Self.advancedKey)
            advancedFlag.isOn = isAdvancedEnabled
            NSLog("[mcp] advanced mode %@", isAdvancedEnabled ? "on" : "off")
        }
    }

    private let advancedFlag = MCPFlag(false)
    @Published private(set) var isRunning = false
    @Published private(set) var endpoint: URL?
    @Published private(set) var token: String?
    @Published private(set) var lastError: String?
    @Published private(set) var lastActivity: String?

    private var server: MCPServer?
    private weak var emulator: EmulatorController?
    private weak var vehicle: VehicleController?
    private weak var displays: DisplayWindowManager?

    init() {
        // Off unless the user turned it on before. There is deliberately no environment
        // override: the switch is the only way to start the server.
        isEnabled = UserDefaults.standard.bool(forKey: Self.enabledKey)
        isAdvancedEnabled = UserDefaults.standard.bool(forKey: Self.advancedKey)
        advancedFlag.isOn = isAdvancedEnabled
    }

    func attach(emulator: EmulatorController, vehicle: VehicleController, displays: DisplayWindowManager) {
        self.emulator = emulator
        self.vehicle = vehicle
        self.displays = displays
        reconcile()
    }

    func detach() {
        emulator = nil
        vehicle = nil
        displays = nil
        stop()
    }

    private func reconcile() {
        let shouldRun = isEnabled && emulator != nil && vehicle != nil && displays != nil
        if shouldRun, server == nil {
            start()
        } else if !shouldRun, server != nil {
            stop()
        }
    }

    private func start() {
        guard let emulator, let vehicle, let displays else { return }
        lastError = nil
        let host = AppMCPHost(emulator: emulator, vehicle: vehicle, displays: displays)
        let registry = EmulatorTools.registry(host: host, advanced: advancedFlag) { [weak self] tool, ok, seconds in
            NSLog("[mcp] tool=%@ ok=%d ms=%.0f", tool, ok ? 1 : 0, seconds * 1000)
            Task { @MainActor in
                self?.lastActivity = "\(tool) \(ok ? "✓" : "✗") \(Int(seconds * 1000)) мс"
            }
        }
        let info = MCPDispatcher.ServerInfo(
            name: "CarMedia Emulator",
            version: AppInfo.versionLabel,
            instructions: Self.instructions
        )
        let server = MCPServer(configuration: .init(serverInfo: info), registry: registry)
        server.log = { message in NSLog("[mcp] %@", message) }
        do {
            let port = try server.start()
            self.server = server
            endpoint = URL(string: "http://127.0.0.1:\(port)/mcp")
            token = server.configuration.token
            isRunning = true
        } catch {
            lastError = "Не удалось запустить MCP-сервер: \(error.localizedDescription)"
            isRunning = false
        }
    }

    private func stop() {
        guard let server else { return }
        self.server = nil
        // Revoke synchronously, before anything awaits: from this line on the gate rejects
        // every request, including one already travelling toward a socket that is still open.
        // The async part only closes the listener and cancels in-flight tool work.
        server.revoke()
        token = nil
        endpoint = nil
        isRunning = false
        lastActivity = nil
        Task { await server.stop() }
    }

    // MARK: Client configuration helpers

    /// Ready-to-paste configuration for the selected agent. Nil while the server is not running.
    func snippet(for client: MCPClientKind) -> String? {
        guard let endpoint, let token else { return nil }
        let url = endpoint.absoluteString
        switch client {
        case .claudeCode:
            return "claude mcp add --transport http carmedia-emulator \(url) --header \"Authorization: Bearer \(token)\""

        case .codex:
            // Codex reads the credential from an environment variable rather than the file,
            // so the snippet exports it first and then declares the streamable-HTTP server.
            return """
            export CARMEDIA_MCP_TOKEN="\(token)"

            # ~/.codex/config.toml
            [mcp_servers.carmedia-emulator]
            url = "\(url)"
            bearer_token_env_var = "CARMEDIA_MCP_TOKEN"
            """

        case .cursor:
            return """
            // ~/.cursor/mcp.json
            {
              "mcpServers": {
                "carmedia-emulator": {
                  "url": "\(url)",
                  "headers": { "Authorization": "Bearer \(token)" }
                }
              }
            }
            """

        case .json:
            // Written by hand rather than through JSONSerialization: its pretty printer
            // escapes forward slashes and puts a space before every colon, which looks wrong
            // in a config the user is about to paste.
            return """
            {
              "mcpServers": {
                "carmedia-emulator": {
                  "type": "http",
                  "url": "\(url)",
                  "headers": { "Authorization": "Bearer \(token)" }
                }
              }
            }
            """
        }
    }

    func copyToPasteboard(_ text: String) {
        let pasteboard = NSPasteboard.general
        pasteboard.clearContents()
        pasteboard.setString(text, forType: .string)
    }

    /// Handed to the agent on initialize.
    static let instructions = """
    You control a Lixiang (HU_SS2MAXF) Android Automotive 11 emulator running on this Mac.
    Displays: 0 = driver/center 2880×1620, 1 = passenger 2880×1620, 2 = HUD 800×320. \
    Tap/swipe coordinates are native pixels of the chosen display; take a screenshot or ui_dump first \
    to find targets. Install apps with install_apk (adb path); the guest's own UI installer refuses \
    external sources like the real car. Vehicle signals (speed, gear, fuel, battery, outside temperature, \
    ready) are set through set_vehicle and are mirrored in the app's vehicle panel. \
    Destructive operations (uninstall_app, clear_app_data) refuse the head unit's own packages. \
    set_display_density and set_display_size can make the shell unusable — pass reset=true when done. \
    Only the tools listed here are available; a raw shell exists only if the user enabled advanced mode.
    """
}
