import SwiftUI

/// The "MCP server" card in the Emulator tab. Off, it is one line and the app's own switch.
/// On, it shows an agent selector and a single ready-to-paste connection snippet that changes
/// with the selection.
struct MCPSettingsCard: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @ObservedObject var controller: MCPController
    @State private var client: MCPClientKind = .claudeCode
    @State private var copied = false

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            header

            if controller.isRunning, let snippet = controller.snippet(for: client) {
                LixiangSettingGroup(title: "Агент") {
                    AOSPChoiceBar(
                        options: MCPClientKind.allCases,
                        selection: $client,
                        title: { $0.title },
                        onSelect: { _ in copied = false }
                    )
                }
                .padding(.top, 28)

                snippetBlock(snippet)
                    .padding(.top, 18)

                Divider()
                    .overlay(AppPalette.buttonSecondary)
                    .padding(.top, 22)

                advancedRow
                    .padding(.top, 18)
            } else if let error = controller.lastError {
                Text(error)
                    .font(AppFont.regular(13))
                    .foregroundStyle(AppPalette.red)
                    .padding(.top, 14)
            }
        }
        .padding(20)
        .cardSurface()
        .animation(reduceMotion ? nil : AppMotion.content, value: controller.isRunning)
        .animation(reduceMotion ? nil : AppMotion.content, value: client)
    }

    private var header: some View {
        HStack(alignment: .top, spacing: 20) {
            VStack(alignment: .leading, spacing: 6) {
                Text("MCP-сервер для агентов")
                    .font(AppFont.medium(17))
                    .foregroundStyle(AppPalette.textMain)
                Text("Claude Code, Cursor и другие агенты управляют эмулятором: скриншоты, нажатия, установка APK, logcat, сигналы автомобиля.")
                    .font(AppFont.regular(14))
                    .foregroundStyle(AppPalette.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }

            Spacer(minLength: 12)

            AOSPSwitch(isOn: $controller.isEnabled) {
                copied = false
            }
        }
    }

    private var advancedRow: some View {
        HStack(alignment: .top, spacing: 20) {
            VStack(alignment: .leading, spacing: 6) {
                Text("Продвинутый режим")
                    .font(AppFont.medium(17))
                    .foregroundStyle(AppPalette.textMain)
                Text(controller.isAdvancedEnabled
                     ? "Агенту доступен сырой adb shell: любая команда в госте, включая те, что ломают образ."
                     : "Добавляет инструмент adb_shell — произвольные команды в эмуляторе. Без него агент ограничен проверенным набором.")
                    .font(AppFont.regular(14))
                    .foregroundStyle(controller.isAdvancedEnabled ? AppPalette.red : AppPalette.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }

            Spacer(minLength: 12)

            AOSPSwitch(isOn: $controller.isAdvancedEnabled) { }
        }
        .animation(reduceMotion ? nil : AppMotion.content, value: controller.isAdvancedEnabled)
    }

    private func snippetBlock(_ text: String) -> some View {
        HStack(alignment: .top, spacing: 14) {
            Text(text)
                .font(.system(size: 12.5, weight: .regular, design: .monospaced))
                .foregroundStyle(AppPalette.textMain)
                .textSelection(.enabled)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)

            Button(copied ? "Скопировано" : "Копировать") {
                controller.copyToPasteboard(text)
                copied = true
                Task { @MainActor in
                    try? await Task.sleep(nanoseconds: 2_000_000_000)
                    copied = false
                }
            }
            .buttonStyle(ActionButtonStyle())
            .fixedSize()
        }
        .padding(16)
        .background(AppPalette.tertiary, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
        .animation(reduceMotion ? nil : AppMotion.selection, value: copied)
    }
}
