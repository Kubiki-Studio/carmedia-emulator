import SwiftUI

enum LauncherSection: Hashable {
    case emulator
    case vehicle
}

struct LauncherView: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @EnvironmentObject private var emulator: EmulatorController
    @EnvironmentObject private var displays: DisplayWindowManager
    @StateObject private var vehicle: VehicleController
    @State private var selection: LauncherSection = .emulator
    @Namespace private var sidebarSelection
    private let startsEmulatorAutomatically: Bool
    /// Present only in the real app; previews pass nil and get no MCP card.
    private let mcp: MCPController?

    init(
        startsEmulatorAutomatically: Bool = true,
        previewVehicleControls: Bool = false,
        initialSection: LauncherSection = .emulator,
        vehicle: VehicleController? = nil,
        mcp: MCPController? = nil
    ) {
        self.startsEmulatorAutomatically = startsEmulatorAutomatically
        self.mcp = mcp
        // The app owns one VehicleController shared with the MCP bridge, so agent changes move
        // the sliders; previews still get a private instance.
        _vehicle = StateObject(wrappedValue: vehicle ?? VehicleController(previewMode: previewVehicleControls))
        _selection = State(initialValue: initialSection)
    }

    var body: some View {
        HStack(spacing: 0) {
            sidebar
                .frame(width: 210)

            Divider()
                .overlay(AppPalette.buttonSecondary)

            ZStack(alignment: .topLeading) {
                content
                    .id(selection)
                    .transition(reduceMotion ? .identity : .opacity)
            }
            .animation(reduceMotion ? nil : AppMotion.content, value: selection)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
        .background(Color.clear)
        .task {
            guard startsEmulatorAutomatically else { return }
            await emulator.startIfNeeded()
            if emulator.isReady {
                await vehicle.refresh(adb: emulator.adbURL)
            }
        }
        .onChange(of: emulator.phase) { phase in
            guard startsEmulatorAutomatically, phase == .ready else { return }
            Task { await vehicle.refresh(adb: emulator.adbURL) }
        }
    }

    @ViewBuilder
    private var content: some View {
        switch selection {
        case .emulator:
            emulatorContent
        case .vehicle:
            VehicleView(vehicle: vehicle)
        }
    }

    private var sidebar: some View {
        VStack(spacing: 0) {
            CarMediaMark(size: 62, tint: AppPalette.textMain)
                .padding(.top, 38)
                .padding(.bottom, 34)

            VStack(spacing: 10) {
                SidebarButton(
                    title: "Эмулятор",
                    isSelected: selection == .emulator,
                    selectionNamespace: sidebarSelection
                ) {
                    select(.emulator)
                }
                SidebarButton(
                    title: "Автомобиль",
                    isSelected: selection == .vehicle,
                    selectionNamespace: sidebarSelection
                ) {
                    select(.vehicle)
                }
            }
            .padding(.horizontal, 20)

            Spacer()
        }
        .background(AppPalette.secondary.opacity(0.72))
    }

    private var emulatorContent: some View {
        ScrollView(.vertical, showsIndicators: false) {
            VStack(alignment: .leading, spacing: 0) {
                VStack(alignment: .leading, spacing: 7) {
                    Text("Эмулятор Lixiang")
                        .font(AppFont.bold(38))
                        .foregroundStyle(AppPalette.textMain)
                    Text("Каждый дисплей открывается в отдельном окне")
                        .font(AppFont.regular(18))
                        .foregroundStyle(AppPalette.textSecondary)
                }
                .padding(.top, 42)

                environmentRow
                    .padding(.top, 28)

                Text("Экраны")
                    .font(AppFont.bold(22))
                    .foregroundStyle(AppPalette.textMain)
                    .padding(.top, 28)
                    .padding(.bottom, 14)

                VStack(spacing: 12) {
                    ForEach(EmulatorScreen.allCases) { screen in
                        ScreenRow(screen: screen)
                    }
                }

                carModelCard
                    .padding(.top, 28)

                if let mcp {
                    MCPSettingsCard(controller: mcp)
                        .padding(.top, 16)
                }
            }
            .padding(.horizontal, 38)
            .padding(.bottom, 32)
            .frame(maxWidth: 940, alignment: .leading)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .background(Color.clear)
    }

    private var environmentRow: some View {
        HStack(spacing: 16) {
            RoundedRectangle(cornerRadius: 14)
                .fill(AppPalette.tertiary)
                .frame(width: 56, height: 56)
                .overlay {
                    if emulator.isBusy {
                        ProgressView().controlSize(.small)
                    } else {
                        Image(systemName: statusSymbol)
                            .font(.system(size: 21, weight: .semibold))
                            .foregroundStyle(statusColor)
                    }
                }

            VStack(alignment: .leading, spacing: 4) {
                Text(environmentTitle)
                    .font(AppFont.bold(18))
                    .foregroundStyle(AppPalette.textMain)
                Text(emulator.detail)
                    .font(AppFont.regular(14))
                    .foregroundStyle(emulator.phase == .error ? AppPalette.red : AppPalette.textSecondary)
                    .lineLimit(2)
            }

            Spacer()

            if emulator.isReady && emulator.softwareRendering {
                Button("Перезапустить с GPU") {
                    displays.closeAll()
                    emulator.restartWithGPU()
                }
                .buttonStyle(ActionButtonStyle())
            }

            if emulator.isReady {
                Button("Остановить") {
                    displays.closeAll()
                    emulator.stop()
                }
                .buttonStyle(ActionButtonStyle())
            } else if !emulator.isBusy {
                Button(emulator.phase == .error ? "Повторить" : "Запустить") {
                    emulator.start()
                }
                .buttonStyle(ActionButtonStyle())
            }
        }
        .padding(18)
        .cardSurface()
    }

    private var carModelCard: some View {
        HStack(alignment: .top, spacing: 20) {
            VStack(alignment: .leading, spacing: 6) {
                Text("3D-модель машины")
                    .font(AppFont.medium(17))
                    .foregroundStyle(AppPalette.textMain)
                Text("Выключение убирает машину с основного экрана и отдаёт процессор остальным задачам. Скорость и плеер остаются, карточка не уходит в загрузку.")
                    .font(AppFont.regular(14))
                    .foregroundStyle(AppPalette.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }

            Spacer(minLength: 12)

            AOSPSwitch(isOn: $emulator.carModelEnabled) { }
                .disabled(!emulator.isReady)
                .opacity(emulator.isReady ? 1 : 0.45)
        }
        .padding(20)
        .cardSurface()
    }

    private var environmentTitle: String {
        switch emulator.phase {
        case .ready: return "Среда запущена"
        case .preparing: return "Подготовка"
        case .starting: return "Запуск Lixiang"
        case .stopping: return "Остановка"
        case .error: return "Нужна проверка"
        case .stopped: return "Среда Lixiang"
        }
    }

    private var statusColor: Color {
        switch emulator.phase {
        case .ready: return AppPalette.green
        case .error: return AppPalette.red
        default: return AppPalette.textSecondary
        }
    }

    private var statusSymbol: String {
        switch emulator.phase {
        case .ready: return "checkmark.circle.fill"
        case .error: return "exclamationmark.triangle.fill"
        case .stopped: return "power"
        default: return "ellipsis"
        }
    }

    private func select(_ destination: LauncherSection) {
        withAnimation(reduceMotion ? nil : AppMotion.selection) {
            selection = destination
        }
    }
}
