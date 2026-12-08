import Foundation

// Comfort signals: exterior lights, climate, seat heating and ventilation.
//
// These are vendor VHAL properties of the Lixiang head unit, written through the limesh
// bridge broadcast (the same path the app's vehicle panel uses). The ids and their ranges
// were read from `tools/vehicle-properties.tsv` and then verified against a running r113:
// each one was set and the change confirmed on the driver display.
//
// Reads go through `dumpsys car_service --hal`, not `cmd car_service get-property-value` —
// the latter refuses to run on a `user` build, which is what r113 is.
extension EmulatorTools {
    enum VHAL {
        // Exterior lights: ExteriorLightInfo_MSG_*Indicator. int32, 0 or 1.
        static let lowBeam = "614006ee"
        static let highBeam = "614006ef"

        // Climate. ACStatus_MSG_*. Temperatures are float; the head unit shows 16 as LOW,
        // 28 as HIGH and anything outside 16…28 as "- -".
        static let acSwitch = "61400a4b"          // ACSwSts
        static let frontACSwitch = "61400a43"     // FrtACSwSts
        static let driverTemperature = "61600a47" // FrtACLeftSetTempSts (float)
        static let passengerTemperature = "61600a48" // FrtACRightSetTempSts (float)
        static let fanSpeed = "61400a45"          // FrtACBlwrGearManuSts

        static let temperatureRange: ClosedRange<Double> = 16...28
        static let fanRange: ClosedRange<Int> = 0...7
        static let comfortLevelRange: ClosedRange<Int> = 0...3
    }

    /// Seat positions the head unit exposes heating and ventilation for.
    enum SeatPosition: String, CaseIterable {
        case driver, passenger, rearLeft, rearRight

        var heating: String {
            switch self {
            case .driver: return "6140089e"      // DriverSeatStatus_MSG_FLSeatHeatSts
            case .passenger: return "614008c2"   // PassengerSeatStatus_MSG_FRSeatHeatSts
            case .rearLeft: return "614008e8"    // SecLSeatStatus_MSG_SecLSeatHeatSts
            case .rearRight: return "61400916"   // SecRSeatStatus_MSG_SecRSeatHeatSts
            }
        }

        var ventilation: String {
            switch self {
            case .driver: return "6140089b"      // DriverSeatStatus_MSG_FLSeatVentSts
            case .passenger: return "614008bf"   // PassengerSeatStatus_MSG_FRSeatVentSts
            case .rearLeft: return "614008e5"    // SecLSeatStatus_MSG_SecLSeatVentSts
            case .rearRight: return "61400913"   // SecRSeatStatus_MSG_SecRSeatVentSts
            }
        }

        var title: String {
            switch self {
            case .driver: return "водительское"
            case .passenger: return "пассажирское"
            case .rearLeft: return "заднее левое"
            case .rearRight: return "заднее правое"
            }
        }
    }

    // MARK: Tools

    static func setLights(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "set_lights",
            description: "Switch the low beam and high beam indicators. They appear in the top bar of the driver display, exactly as on the real head unit.",
            inputSchema: [
                "type": "object",
                "properties": [
                    "lowBeam": ["type": "boolean"],
                    "highBeam": ["type": "boolean"],
                ],
                "additionalProperties": false,
            ],
            isMutating: true
        ) { args in
            try await requireReady(host)
            var writes: [(String, String)] = []
            var changed: [String] = []
            if args["lowBeam"] != nil {
                let on = try Arg.bool(args, "lowBeam", default: false)
                writes.append((VHAL.lowBeam, on ? "1" : "0"))
                changed.append("ближний \(on ? "включён" : "выключен")")
            }
            if args["highBeam"] != nil {
                let on = try Arg.bool(args, "highBeam", default: false)
                writes.append((VHAL.highBeam, on ? "1" : "0"))
                changed.append("дальний \(on ? "включён" : "выключен")")
            }
            guard !writes.isEmpty else { throw MCPToolError("Provide lowBeam and/or highBeam.") }
            try await applyVHAL(host, writes, what: "set_lights")
            return [.text(changed.joined(separator: ", "))]
        }
    }

    static func setClimate(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "set_climate",
            description: "Air conditioning: on/off, driver and passenger set temperature (16…28 °C; the head unit displays 16 as LOW and 28 as HIGH) and manual fan speed (0…7).",
            inputSchema: [
                "type": "object",
                "properties": [
                    "acOn": ["type": "boolean"],
                    "driverTemperature": ["type": "number", "minimum": 16, "maximum": 28],
                    "passengerTemperature": ["type": "number", "minimum": 16, "maximum": 28],
                    "fanSpeed": ["type": "integer", "minimum": 0, "maximum": 7],
                ],
                "additionalProperties": false,
            ],
            isMutating: true
        ) { args in
            try await requireReady(host)
            var writes: [(String, String)] = []
            var changed: [String] = []
            if args["acOn"] != nil {
                let on = try Arg.bool(args, "acOn", default: false)
                let raw = on ? "1" : "0"
                writes.append((VHAL.acSwitch, raw))
                writes.append((VHAL.frontACSwitch, raw))
                changed.append("кондиционер \(on ? "включён" : "выключен")")
            }
            for (key, property, label) in [("driverTemperature", VHAL.driverTemperature, "водителя"),
                                           ("passengerTemperature", VHAL.passengerTemperature, "пассажира")] {
                guard args[key] != nil else { continue }
                let value = try Arg.double(args, key, range: VHAL.temperatureRange)
                writes.append((property, decimalString(value)))
                changed.append("температура \(label) \(displayTemperature(value))")
            }
            if args["fanSpeed"] != nil {
                let speed = try Arg.int(args, "fanSpeed", range: VHAL.fanRange)
                writes.append((VHAL.fanSpeed, String(speed)))
                changed.append("обдув \(speed)")
            }
            guard !writes.isEmpty else {
                throw MCPToolError("Provide at least one of acOn, driverTemperature, passengerTemperature, fanSpeed.")
            }
            try await applyVHAL(host, writes, what: "set_climate")
            return [.text(changed.joined(separator: ", "))]
        }
    }

    static func setSeatComfort(_ host: MCPHost) -> MCPTool {
        let seats = SeatPosition.allCases.map(\.rawValue)
        return MCPTool(
            name: "set_seat_comfort",
            description: "Seat heating and ventilation, level 0…3 (0 is off). Seats: \(seats.joined(separator: ", ")). The driver display shows the seat icon orange for heating and blue for ventilation.",
            inputSchema: [
                "type": "object",
                "properties": [
                    "seat": ["type": "string", "enum": .array(seats.map { .string($0) })],
                    "heating": ["type": "integer", "minimum": 0, "maximum": 3],
                    "ventilation": ["type": "integer", "minimum": 0, "maximum": 3],
                ],
                "required": ["seat"], "additionalProperties": false,
            ],
            isMutating: true
        ) { args in
            try await requireReady(host)
            let raw = try Arg.string(args, "seat", maxLength: 32)
            guard let seat = SeatPosition(rawValue: raw) else {
                throw MCPToolError("'seat' must be one of \(seats.joined(separator: ", ")); got \(raw)")
            }
            var writes: [(String, String)] = []
            var changed: [String] = []
            if args["heating"] != nil {
                let level = try Arg.int(args, "heating", range: VHAL.comfortLevelRange)
                writes.append((seat.heating, String(level)))
                changed.append("подогрев \(level)")
            }
            if args["ventilation"] != nil {
                let level = try Arg.int(args, "ventilation", range: VHAL.comfortLevelRange)
                writes.append((seat.ventilation, String(level)))
                changed.append("вентиляция \(level)")
            }
            guard !writes.isEmpty else { throw MCPToolError("Provide 'heating' and/or 'ventilation'.") }
            try await applyVHAL(host, writes, what: "set_seat_comfort")
            return [.text("\(seat.title) сиденье: \(changed.joined(separator: ", "))")]
        }
    }

    static func getComfort(_ host: MCPHost) -> MCPTool {
        MCPTool(
            name: "get_comfort",
            description: "Read back lights, climate and per-seat heating/ventilation as the head unit currently has them.",
            inputSchema: ["type": "object", "properties": [:], "additionalProperties": false],
            isMutating: false
        ) { _ in
            try await requireReady(host)
            let dump = await host.runADB(["shell", "dumpsys", "car_service", "--hal"], timeout: 40, maxOutputBytes: 4 * 1024 * 1024)
            try ensure(dump, "dumpsys car_service --hal")
            let values = VHALDump.lastValues(dump.text)

            func number(_ property: String) -> JSONValue {
                guard let value = values[property] else { return .null }
                return .number(value)
            }
            func flag(_ property: String) -> JSONValue {
                guard let value = values[property] else { return .null }
                return .bool(value != 0)
            }

            var seats: [String: JSONValue] = [:]
            for seat in SeatPosition.allCases {
                seats[seat.rawValue] = ["heating": number(seat.heating), "ventilation": number(seat.ventilation)]
            }

            let result: JSONValue = [
                "lights": ["lowBeam": flag(VHAL.lowBeam), "highBeam": flag(VHAL.highBeam)],
                "climate": [
                    "acOn": flag(VHAL.acSwitch),
                    "driverTemperature": number(VHAL.driverTemperature),
                    "passengerTemperature": number(VHAL.passengerTemperature),
                    "fanSpeed": number(VHAL.fanSpeed),
                ],
                "seats": .object(seats),
            ]
            return [.text(result.serializedString)]
        }
    }

    // MARK: Helpers

    /// Sends one limesh VHAL broadcast per property. Property ids are compile-time constants
    /// and values are formatted numbers, so nothing here is attacker-controlled text.
    static func applyVHAL(_ host: MCPHost, _ writes: [(String, String)], what: String) async throws {
        let command = writes
            .map { "am broadcast -f 0x01000000 -a com.carmedia.limesh.VHALSET --es prop \($0.0) --es value \($0.1) >/dev/null" }
            .joined(separator: "; ")
        let result = await host.runADB(["shell", command], timeout: 30, maxOutputBytes: 64 * 1024)
        guard result.succeeded, !result.text.localizedCaseInsensitiveContains("exception") else {
            throw MCPToolError("\(what) failed: \(result.timedOut ? "timed out" : result.text.trimmed.prefix(300))")
        }
    }

    static func decimalString(_ value: Double) -> String {
        String(format: "%.1f", locale: Locale(identifier: "en_US_POSIX"), value)
    }

    /// How the head unit labels the ends of the range.
    static func displayTemperature(_ value: Double) -> String {
        if value <= VHAL.temperatureRange.lowerBound { return "LOW" }
        if value >= VHAL.temperatureRange.upperBound { return "HIGH" }
        return decimalString(value)
    }
}

/// Parses the `lastEvent:` lines of `dumpsys car_service --hal`.
///
/// A line looks like:
/// `event count:1, lastEvent:Property:0x614006ee,status: 0,timestamp:…,zone:0x0,floatValues: [],int32Values: [1],…`
enum VHALDump {
    /// Maps lowercase hex property id (no 0x) to its latest numeric value.
    static func lastValues(_ dump: String) -> [String: Double] {
        var values: [String: Double] = [:]
        for rawLine in dump.split(separator: "\n") {
            let line = String(rawLine)
            guard let propertyRange = line.range(of: "lastEvent:Property:0x") else { continue }
            let afterProperty = line[propertyRange.upperBound...]
            guard let comma = afterProperty.firstIndex(of: ",") else { continue }
            let property = String(afterProperty[..<comma]).lowercased()
            if let value = firstNumber(in: line, after: "int32Values: [") ?? firstNumber(in: line, after: "floatValues: [") {
                values[property] = value
            }
        }
        return values
    }

    private static func firstNumber(in line: String, after marker: String) -> Double? {
        guard let range = line.range(of: marker) else { return nil }
        let rest = line[range.upperBound...]
        guard let close = rest.firstIndex(of: "]") else { return nil }
        let inside = rest[..<close]
        guard let first = inside.split(separator: ",").first else { return nil }
        return Double(first.trimmingCharacters(in: .whitespaces))
    }
}
