import SwiftUI

struct ScreenRow: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @EnvironmentObject private var emulator: EmulatorController
    @EnvironmentObject private var displays: DisplayWindowManager
    let screen: EmulatorScreen

    var body: some View {
        HStack(spacing: 16) {
            RoundedRectangle(cornerRadius: 14)
                .fill(AppPalette.tertiary)
                .frame(width: 56, height: 56)
                .overlay {
                    Image(systemName: screen.symbol)
                        .font(.system(size: 21, weight: .medium))
                        .foregroundStyle(AppPalette.textSecondary)
                }

            VStack(alignment: .leading, spacing: 4) {
                Text(screen.title)
                    .font(AppFont.bold(17))
                    .foregroundStyle(AppPalette.textMain)
                Text(screen.subtitle)
                    .font(AppFont.regular(13))
                    .foregroundStyle(AppPalette.textSecondary)
            }

            Spacer()

            if displays.isOpen(screen) {
                HStack(spacing: 7) {
                    Circle().fill(AppPalette.green).frame(width: 8, height: 8)
                    Text("Открыт")
                        .font(AppFont.medium(13))
                        .foregroundStyle(AppPalette.textSecondary)
                }
                Button("Закрыть") {
                    withAnimation(reduceMotion ? nil : AppMotion.selection) {
                        displays.close(screen)
                    }
                }
                .buttonStyle(ActiveButtonStyle())
            } else {
                Button("Открыть") {
                    if let adb = emulator.adbURL {
                        withAnimation(reduceMotion ? nil : AppMotion.selection) {
                            displays.open(screen, adb: adb)
                        }
                        // A guest framework restart drops the passenger display and HUD while the
                        // emulator keeps re-sending their last frame; bring them back in the background.
                        if screen != .driver {
                            Task { await emulator.ensureDisplays() }
                        }
                    }
                }
                .buttonStyle(ActionButtonStyle())
                .disabled(!emulator.isReady || emulator.adbURL == nil)
                .opacity(emulator.isReady ? 1 : 0.42)
            }
        }
        .padding(.horizontal, 18)
        .frame(height: 82)
        .cardSurface()
    }
}
