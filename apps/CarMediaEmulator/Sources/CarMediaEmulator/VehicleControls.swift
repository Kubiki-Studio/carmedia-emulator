import Foundation

enum VehicleGear: Int, CaseIterable, Hashable {
    case park = 4
    case reverse = 1
    case neutral = 2
    case drive = 3

    var title: String {
        switch self {
        case .park: return "P"
        case .reverse: return "R"
        case .neutral: return "N"
        case .drive: return "D"
        }
    }
}

@MainActor
final class VehicleController: ObservableObject {
    @Published var outsideTemperature = 22.0
    @Published var emulatedTime = Date()
    @Published var usesSystemTime = true
    @Published var speed = 62.0
    @Published var gear: VehicleGear = .drive
    @Published var batteryLevel = 78.0
    @Published var fuelLevel = 62.0
    @Published var isVehicleReady = true
    @Published private(set) var isApplying = false
    @Published private(set) var statusText = "Параметры готовы к изменению"
    @Published private(set) var hasError = false

    private let serial = "emulator-5554"
    private let previewMode: Bool
    private var operationCount = 0

    init(previewMode: Bool = false) {
        self.previewMode = previewMode
    }

    func refresh(adb: URL?) async {
        guard let adb else { return }
        // Read the live guest state so the panel reflects reality on open instead of hardcoded
        // defaults. The outside temperature is the vendor VHAL prop 0x61600a5d (it drives the top
        // bar); it is read back from the car service HAL dump.
        let tempQuery = "echo TEMP=$(dumpsys car_service --hal 2>/dev/null | grep 'lastEvent:Property:0x61600a5d' | grep -oE 'floatValues: \\[[0-9.]+' | grep -oE '[0-9.]+' | head -1)"
        let result = await CommandRunner.run(
            adb.path,
            ["-s", serial, "shell", "date +%s; settings get global auto_time; \(tempQuery)"],
            environment: nil
        )
        guard result.status == 0 else { return }

        let lines = result.output
            .split(separator: "\n")
            .map { String($0).trimmingCharacters(in: .whitespacesAndNewlines) }
        if let epoch = lines.compactMap(TimeInterval.init).first(where: { $0 > 1_000_000_000 }) {
            emulatedTime = Date(timeIntervalSince1970: epoch)
        }
        if let autoTime = lines.first(where: { $0 == "0" || $0 == "1" }) {
            usesSystemTime = autoTime == "1"
        }
        if let tempLine = lines.first(where: { $0.hasPrefix("TEMP=") }),
           let value = Double(tempLine.dropFirst("TEMP=".count)), value >= -60, value <= 80 {
            outsideTemperature = value.rounded()
        }
    }

    func setOutsideTemperature(_ value: Double, adb: URL?) {
        let roundedValue = value.rounded()
        outsideTemperature = roundedValue
        apply(
            adb: adb,
            command: vhal("61600a5d", decimal(roundedValue, digits: 0)),
            success: "Наружная температура передана"
        )
    }

    func setTime(_ value: Date, adb: URL?) {
        emulatedTime = value
        usesSystemTime = false
        let epoch = Int(value.timeIntervalSince1970)
        apply(
            adb: adb,
            command: "settings put global auto_time 0; date @\(epoch)",
            success: "Время автомобиля изменено"
        )
    }

    func setUsesSystemTime(_ enabled: Bool, adb: URL?) {
        usesSystemTime = enabled
        emulatedTime = Date()
        let epoch = Int(emulatedTime.timeIntervalSince1970)
        apply(
            adb: adb,
            command: enabled
                ? "date @\(epoch); settings put global auto_time 1"
                : "settings put global auto_time 0",
            success: enabled ? "Включено системное время" : "Доступна ручная настройка времени"
        )
    }

    func setSpeed(_ value: Double, adb: URL?) {
        speed = value
        let raw = decimal(value, digits: 0)
        apply(
            adb: adb,
            command: batch([
                ("41600622", raw),
                ("416007e1", raw),
                ("414007e2", "0"),
            ]),
            success: "Скорость передана"
        )
    }

    func setGear(_ value: VehicleGear, adb: URL?) {
        gear = value
        var commands: [(String, String)] = [
            ("414007f7", String(value.rawValue)),
            ("614007b7", String(value.rawValue)),
        ]
        // Keep the shown speed consistent with the gear: a parked car reads 0 (the speed slider is
        // hidden in P); leaving P restores the configured speed to the card and HUD.
        let shownSpeed = value == .park ? "0" : decimal(speed, digits: 0)
        commands += [("41600622", shownSpeed), ("416007e1", shownSpeed), ("414007e2", "0")]
        apply(adb: adb, command: batch(commands), success: "Передача изменена")
    }

    func setBatteryLevel(_ value: Double, adb: URL?) {
        batteryLevel = value
        let raw = decimal(value, digits: 0)
        // The range widget reads dedicated range signals, not the charge %. Derive the electric
        // range from the charge so the card actually moves (maxima chosen so the r112 defaults —
        // 78 % -> 560 WLTC / 620 km — are reproduced exactly).
        let evWltc = String(Int((value / 100 * 718).rounded()))
        let evRange = String(Int((value / 100 * 795).rounded()))
        apply(
            adb: adb,
            command: batch([("414003c2", raw), ("614007b1", raw), ("614007b4", evWltc), ("614007c9", evRange)]),
            success: "Заряд батареи изменён"
        )
    }

    func setFuelLevel(_ value: Double, adb: URL?) {
        fuelLevel = value
        let raw = decimal(value, digits: 0)
        // Same idea as battery: derive the fuel range so the range card responds to the slider
        // (maxima reproduce the r112 defaults — 62 % -> 430 WLTC / 480 km).
        let fuelWltc = String(Int((value / 100 * 694).rounded()))
        let fuelRange = String(Int((value / 100 * 774).rounded()))
        apply(
            adb: adb,
            command: batch([("4140021e", raw), ("614007b2", raw), ("614007b6", fuelWltc), ("614007ca", fuelRange)]),
            success: "Уровень топлива изменён"
        )
    }

    func setVehicleReady(_ value: Bool, adb: URL?) {
        isVehicleReady = value
        apply(
            adb: adb,
            command: batch([
                ("41400222", value ? "1" : "0"),
                ("41400223", "1"),
            ]),
            success: value ? "Автомобиль готов к движению" : "Автомобиль выключен"
        )
    }

    func restoreDefaultsLocally() {
        outsideTemperature = 22
        emulatedTime = Date()
        usesSystemTime = true
        speed = 62
        gear = .drive
        batteryLevel = 78
        fuelLevel = 62
        isVehicleReady = true
        hasError = false
        statusText = "Тестовый сценарий восстановлен"
    }

    /// Completion of the most recent `apply`. The UI keeps its fire-and-forget setters; the
    /// MCP bridge awaits this so it answers the agent only after the guest accepted the change.
    /// Resolves to `true` on success, `false` on failure or when a newer change superseded it.
    private(set) var lastOperation: Task<Bool, Never>?

    private func apply(adb: URL?, command: String, success: String) {
        if previewMode {
            hasError = false
            statusText = success
            lastOperation = Task { true }
            return
        }

        guard let adb else {
            hasError = true
            statusText = "Сначала дождитесь запуска среды"
            lastOperation = Task { false }
            return
        }

        operationCount += 1
        let operation = operationCount
        isApplying = true
        hasError = false

        lastOperation = Task {
            let result = await CommandRunner.run(adb.path, ["-s", serial, "shell", command])
            guard operation == operationCount else { return false }
            isApplying = false
            if result.status == 0, !result.output.localizedCaseInsensitiveContains("exception") {
                statusText = success
                hasError = false
                return true
            } else {
                statusText = Self.concise(result.output)
                hasError = true
                return false
            }
        }
    }

    private func batch(_ values: [(String, String)]) -> String {
        values.map { vhal($0.0, $0.1) }.joined(separator: "; ")
    }

    private func vhal(_ property: String, _ value: String) -> String {
        "am broadcast -f 0x01000000 -a com.carmedia.limesh.VHALSET --es prop \(property) --es value \(value) >/dev/null"
    }

    private func decimal(_ value: Double, digits: Int) -> String {
        String(format: "%.*f", locale: Locale(identifier: "en_US_POSIX"), digits, value)
    }

    private static func concise(_ output: String) -> String {
        let text = output.trimmingCharacters(in: .whitespacesAndNewlines)
        return text.isEmpty ? "Команда не выполнена" : String(text.prefix(180))
    }
}
