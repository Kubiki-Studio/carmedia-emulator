#if DEBUG
import SwiftUI

@MainActor
struct DevelopmentPreviewRoot: View {
    @StateObject private var emulator = EmulatorController(previewReady: true)
    @StateObject private var displays = DisplayWindowManager(
        previewOpenScreens: [.passenger],
        previewMode: true
    )
    @StateObject private var vehicle = VehicleController(previewMode: true)
    @StateObject private var mcp = MCPController()

    /// CARMEDIA_PREVIEW_SECTION=emulator opens the emulator tab (handy for checking the MCP card).
    private var initialSection: LauncherSection {
        ProcessInfo.processInfo.environment["CARMEDIA_PREVIEW_SECTION"] == "emulator" ? .emulator : .vehicle
    }

    var body: some View {
        ZStack {
            AppWindowBackground()
            LauncherView(
                startsEmulatorAutomatically: false,
                previewVehicleControls: true,
                initialSection: initialSection,
                vehicle: vehicle,
                mcp: mcp
            )
                .environmentObject(emulator)
                .environmentObject(displays)
        }
        .onAppear {
            mcp.attach(emulator: emulator, vehicle: vehicle, displays: displays)
        }
        .onDisappear { mcp.detach() }
    }
}

#endif

#if DEBUG || HARNESS
import AppKit
import SwiftUI

/// Dev-only harness (DEBUG or -DHARNESS): opens real display windows against a running emulator
/// to exercise the full window, IOSurface and input path.
/// Enable with CARMEDIA_DISPLAY_HARNESS=1; choose screens with CARMEDIA_HARNESS_SCREENS=0,1,2.
@MainActor
struct DisplayHarnessRoot: View {
    @StateObject private var displays = DisplayWindowManager()
    @State private var activity: NSObjectProtocol?

    var body: some View {
        VStack(spacing: 12) {
            Text("Display harness")
                .font(.title2.bold())
            Text("Opening real display windows against emulator-5554")
                .foregroundStyle(.secondary)
        }
        .frame(width: 360, height: 160)
        .task {
            // Prevent App Nap so a shell-launched measurement runs at full rate.
            activity = ProcessInfo.processInfo.beginActivity(options: [.userInitiated, .idleSystemSleepDisabled], reason: "display harness measurement")
            NSApp.setActivationPolicy(.regular)
            NSApp.activate(ignoringOtherApps: true)
            let raw = ProcessInfo.processInfo.environment["CARMEDIA_HARNESS_SCREENS"] ?? "0,1,2"
            // The quick actions rail needs a real adb for a native-resolution screencap;
            // without one the window falls back to the frame it is showing.
            let adb = ProcessInfo.processInfo.environment["CARMEDIA_HARNESS_ADB"]
                .map { URL(fileURLWithPath: $0) } ?? URL(fileURLWithPath: "/usr/bin/true")
            for token in raw.split(separator: ",") {
                if let value = Int(token), let screen = EmulatorScreen(rawValue: value) {
                    displays.open(screen, adb: adb)
                }
            }
            if let cyclesText = ProcessInfo.processInfo.environment["CARMEDIA_HARNESS_CYCLES"], let cycles = Int(cyclesText) {
                try? await Task.sleep(nanoseconds: 1_500_000_000)
                for index in 0..<cycles {
                    displays.close(.driver)
                    try? await Task.sleep(nanoseconds: 250_000_000)
                    displays.open(.driver, adb: adb)
                    try? await Task.sleep(nanoseconds: 400_000_000)
                    NSLog("[harness] open/close cycle %d/%d rss=%.0f MB", index + 1, cycles, Self.residentMB())
                }
                NSLog("[harness] cycles complete")
            }
        }
    }

    private static func residentMB() -> Double {
        var info = task_vm_info_data_t()
        var count = mach_msg_type_number_t(MemoryLayout<task_vm_info_data_t>.size / MemoryLayout<integer_t>.size)
        let result = withUnsafeMutablePointer(to: &info) {
            $0.withMemoryRebound(to: integer_t.self, capacity: Int(count)) {
                task_info(mach_task_self_, task_flavor_t(TASK_VM_INFO), $0, &count)
            }
        }
        return result == KERN_SUCCESS ? Double(info.phys_footprint) / 1_048_576 : 0
    }
}
#endif
