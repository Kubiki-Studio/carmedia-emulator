import AppKit
import SwiftUI

final class CarMediaEmulatorAppDelegate: NSObject, NSApplicationDelegate {
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        false
    }
}

@main
struct CarMediaEmulatorApp: App {
    @NSApplicationDelegateAdaptor(CarMediaEmulatorAppDelegate.self) private var appDelegate

    var body: some Scene {
        WindowGroup {
            AppContent()
                .frame(minWidth: 1000, minHeight: 680)
        }
        .windowStyle(.hiddenTitleBar)
        .defaultSize(width: 1180, height: 760)
        .commands {
            CommandGroup(replacing: .newItem) { }
        }
    }
}

private struct AppContent: View {
    var body: some View {
#if DEBUG
        if ProcessInfo.processInfo.environment["CARMEDIA_DISPLAY_HARNESS"] == "1" {
            DisplayHarnessRoot()
        } else if ProcessInfo.processInfo.environment["CARMEDIA_REAL_RUNTIME"] == "1" {
            ProductionAppContent()
        } else {
            DevelopmentPreviewRoot()
        }
#elseif HARNESS
        if ProcessInfo.processInfo.environment["CARMEDIA_DISPLAY_HARNESS"] == "1" {
            DisplayHarnessRoot()
        } else {
            ProductionAppContent()
        }
#else
        ProductionAppContent()
#endif
    }
}

private struct ProductionAppContent: View {
    @StateObject private var emulator = EmulatorController()
    @StateObject private var displays = DisplayWindowManager()
    @StateObject private var vehicle = VehicleController()
    @StateObject private var mcp = MCPController()

    var body: some View {
        LauncherView(vehicle: vehicle, mcp: mcp)
            .environmentObject(emulator)
            .environmentObject(displays)
            .background { AppWindowBackground() }
            .onAppear {
                mcp.attach(emulator: emulator, vehicle: vehicle, displays: displays)
                displays.setHidesCarModel(!emulator.carModelEnabled)
            }
            .onChange(of: emulator.carModelEnabled) { enabled in
                displays.setHidesCarModel(!enabled)
            }
            .onDisappear {
                mcp.detach()
                displays.closeAll()
            }
            .overlay(alignment: .topTrailing) {
                HStack(spacing: 6) {
                    if mcp.isRunning {
                        Text("MCP")
                            .padding(.horizontal, 6)
                            .padding(.vertical, 1)
                            .background(AppPalette.green.opacity(0.18), in: Capsule())
                            .foregroundStyle(AppPalette.green)
                            .accessibilityLabel("MCP-сервер работает")
                        Text("·")
                    }
                    Text(AppInfo.credit)
                    Text("·")
                    Text(AppInfo.versionLabel)
                }
                .font(AppFont.medium(11))
                .foregroundStyle(AppPalette.textSecondary.opacity(0.5))
                .padding(.top, 12)
                .padding(.trailing, 18)
                .allowsHitTesting(false)
                .accessibilityElement(children: .combine)
            }
    }

}

/// App metadata for display.
enum AppInfo {
    /// Attribution shown in the window header.
    static let credit = "by CarMedia Team"

    /// Short version string from the bundle, e.g. "v0.1.0".
    static var versionLabel: String {
        let short = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "0.0.0"
        return "v\(short)"
    }
}
