import SwiftUI

struct VehicleView: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @EnvironmentObject private var emulator: EmulatorController
    @ObservedObject var vehicle: VehicleController

    var body: some View {
        ZStack(alignment: .bottomTrailing) {
            ScrollView {
                VStack(alignment: .leading, spacing: 52) {
                    environmentControls
                    movementControls
                    energyControls
                }
                .padding(.horizontal, 36)
                .padding(.vertical, 30)
                .frame(maxWidth: 960, alignment: .leading)
            }

            if vehicle.hasError {
                Text(vehicle.statusText)
                    .font(AppFont.medium(13))
                    .foregroundStyle(AppPalette.red)
                    .lineLimit(2)
                    .multilineTextAlignment(.trailing)
                    .frame(maxWidth: 220, alignment: .trailing)
                    .padding(24)
            }
        }
        .background(Color.clear)
        .disabled(!emulator.isReady)
        .overlay {
            if !emulator.isReady {
                Color.clear
                    .contentShape(Rectangle())
                    .allowsHitTesting(true)
                    .accessibilityLabel("Настройки автомобиля станут доступны после запуска среды")
            }
        }
        .task {
            if emulator.isReady {
                await vehicle.refresh(adb: emulator.adbURL)
            }
        }
    }

    private var environmentControls: some View {
        VStack(alignment: .leading, spacing: 52) {
            LixiangSettingGroup(
                title: "Наружная температура",
                description: "Отображается в верхней строке и влияет на климатические экраны."
            ) {
                AOSPValueSlider(
                    value: $vehicle.outsideTemperature,
                    range: -30...45,
                    step: 1,
                    formattedValue: "\(Int(vehicle.outsideTemperature.rounded())) °C",
                    style: .thumb,
                    leadingSystemImage: "snowflake",
                    trailingSystemImage: "sun.max.fill",
                    onCommit: { vehicle.setOutsideTemperature(vehicle.outsideTemperature, adb: emulator.adbURL) }
                )
            }

            LixiangSettingGroup(
                title: "Дата и время автомобиля"
            ) {
                VStack(alignment: .leading, spacing: 18) {
                    SettingsToggleControl(
                        title: "Системное время",
                        isOn: $vehicle.usesSystemTime
                    ) {
                        vehicle.setUsesSystemTime(vehicle.usesSystemTime, adb: emulator.adbURL)
                    }

                    if !vehicle.usesSystemTime {
                        VStack(alignment: .leading, spacing: 14) {
                            AOSPDateTimePicker(
                                selection: $vehicle.emulatedTime
                            )

                            Button("Применить") {
                                vehicle.setTime(vehicle.emulatedTime, adb: emulator.adbURL)
                            }
                            .buttonStyle(ActionButtonStyle())
                        }
                        .transition(
                            reduceMotion
                                ? .identity
                                : .opacity.combined(with: .move(edge: .top))
                        )
                    }
                }
                .animation(reduceMotion ? nil : AppMotion.content, value: vehicle.usesSystemTime)
            }
        }
    }

    private var movementControls: some View {
        VStack(alignment: .leading, spacing: 52) {
            HStack(alignment: .top, spacing: 28) {
                LixiangSettingGroup(
                    title: "Передача",
                    description: "Меняет передачу на центральной карточке, нижнем баре и HUD."
                ) {
                    AOSPChoiceBar(
                        options: VehicleGear.allCases,
                        selection: $vehicle.gear,
                        title: { $0.title },
                        onSelect: { vehicle.setGear($0, adb: emulator.adbURL) }
                    )
                }
                .frame(maxWidth: .infinity, alignment: .leading)

                LixiangSettingGroup(
                    title: "Готов к движению",
                    description: "Состояние READY для системных ограничений."
                ) {
                    AOSPSwitch(isOn: $vehicle.isVehicleReady) {
                        vehicle.setVehicleReady(vehicle.isVehicleReady, adb: emulator.adbURL)
                    }
                }
                .frame(width: 190, alignment: .leading)
            }

            if vehicle.gear != .park {
                LixiangSettingGroup(
                    title: "Скорость",
                    description: "Применяется к карточке автомобиля и проекционному дисплею."
                ) {
                    AOSPValueSlider(
                        value: $vehicle.speed,
                        range: 0...180,
                        step: 1,
                        formattedValue: "\(Int(vehicle.speed)) км/ч",
                        style: .thumb,
                        leadingSystemImage: "gauge.low",
                        trailingSystemImage: "gauge.high",
                        onCommit: { vehicle.setSpeed(vehicle.speed, adb: emulator.adbURL) }
                    )
                }
                .transition(reduceMotion ? .identity : .opacity.combined(with: .move(edge: .top)))
            }
        }
        .animation(reduceMotion ? nil : AppMotion.content, value: vehicle.gear)
    }

    private var energyControls: some View {
        VStack(alignment: .leading, spacing: 52) {
            LixiangSettingGroup(
                title: "Заряд батареи",
                description: "Обновляет заряд в верхнем баре и карточке запаса хода."
            ) {
                AOSPValueSlider(
                    value: $vehicle.batteryLevel,
                    range: 0...100,
                    step: 1,
                    formattedValue: "\(Int(vehicle.batteryLevel))%",
                    style: .filled,
                    onCommit: { vehicle.setBatteryLevel(vehicle.batteryLevel, adb: emulator.adbURL) }
                )
            }

            LixiangSettingGroup(
                title: "Уровень топлива",
                description: "Обновляет запас топлива в системном баре и виджетах."
            ) {
                AOSPValueSlider(
                    value: $vehicle.fuelLevel,
                    range: 0...100,
                    step: 1,
                    formattedValue: "\(Int(vehicle.fuelLevel))%",
                    style: .filled,
                    onCommit: { vehicle.setFuelLevel(vehicle.fuelLevel, adb: emulator.adbURL) }
                )
            }
        }
    }
}
