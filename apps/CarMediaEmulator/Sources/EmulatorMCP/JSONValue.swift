import Foundation

/// Minimal JSON model used for JSON-RPC payloads, tool arguments and results.
/// Self-contained so the protocol layer has no dependency on Foundation's untyped `Any`.
public enum JSONValue: Equatable, Sendable {
    case null
    case bool(Bool)
    case number(Double)
    case string(String)
    case array([JSONValue])
    case object([String: JSONValue])

    // MARK: Typed accessors

    public subscript(key: String) -> JSONValue? {
        if case let .object(dict) = self { return dict[key] }
        return nil
    }

    public var stringValue: String? {
        if case let .string(value) = self { return value }
        return nil
    }

    public var doubleValue: Double? {
        if case let .number(value) = self { return value }
        return nil
    }

    /// Integers are accepted only when the number has no fractional part.
    public var intValue: Int? {
        guard case let .number(value) = self, value.rounded() == value,
              value >= Double(Int.min), value <= Double(Int.max) else { return nil }
        return Int(value)
    }

    public var boolValue: Bool? {
        if case let .bool(value) = self { return value }
        return nil
    }

    public var arrayValue: [JSONValue]? {
        if case let .array(value) = self { return value }
        return nil
    }

    public var objectValue: [String: JSONValue]? {
        if case let .object(value) = self { return value }
        return nil
    }

    public var isNull: Bool {
        if case .null = self { return true }
        return false
    }

    // MARK: Foundation bridging

    /// Parses JSON text. Rejects fragments that are not objects or arrays at the top level
    /// only where the caller asks for it; JSON-RPC always expects an object.
    public static func parse(_ data: Data) throws -> JSONValue {
        let raw = try JSONSerialization.jsonObject(with: data, options: [.fragmentsAllowed])
        return try JSONValue(foundation: raw)
    }

    public init(foundation raw: Any) throws {
        switch raw {
        case is NSNull:
            self = .null
        case let number as NSNumber:
            // NSNumber hides booleans; CFBoolean is the only reliable discriminator.
            if CFGetTypeID(number) == CFBooleanGetTypeID() {
                self = .bool(number.boolValue)
            } else {
                self = .number(number.doubleValue)
            }
        case let string as String:
            self = .string(string)
        case let array as [Any]:
            self = .array(try array.map(JSONValue.init(foundation:)))
        case let dict as [String: Any]:
            var object: [String: JSONValue] = [:]
            for (key, value) in dict { object[key] = try JSONValue(foundation: value) }
            self = .object(object)
        default:
            throw JSONValueError.unsupportedType(String(describing: type(of: raw)))
        }
    }

    public var foundationObject: Any {
        switch self {
        case .null: return NSNull()
        case let .bool(value): return value
        case let .number(value):
            if value.rounded() == value, abs(value) < 9_007_199_254_740_992 { return Int64(value) }
            return value
        case let .string(value): return value
        case let .array(values): return values.map(\.foundationObject)
        case let .object(dict): return dict.mapValues(\.foundationObject)
        }
    }

    public func serialized(prettyPrinted: Bool = false) -> Data {
        var options: JSONSerialization.WritingOptions = [.fragmentsAllowed, .sortedKeys]
        if prettyPrinted { options.insert(.prettyPrinted) }
        // Every case of JSONValue maps to a valid Foundation JSON object, so this cannot fail.
        return (try? JSONSerialization.data(withJSONObject: foundationObject, options: options)) ?? Data("null".utf8)
    }

    public var serializedString: String {
        String(decoding: serialized(), as: UTF8.self)
    }
}

public enum JSONValueError: Error, Equatable {
    case unsupportedType(String)
}

// MARK: - Literals, so schemas and results read like JSON

extension JSONValue: ExpressibleByNilLiteral, ExpressibleByBooleanLiteral, ExpressibleByIntegerLiteral,
    ExpressibleByFloatLiteral, ExpressibleByStringLiteral, ExpressibleByArrayLiteral, ExpressibleByDictionaryLiteral {
    public init(nilLiteral: ()) { self = .null }
    public init(booleanLiteral value: Bool) { self = .bool(value) }
    public init(integerLiteral value: Int) { self = .number(Double(value)) }
    public init(floatLiteral value: Double) { self = .number(value) }
    public init(stringLiteral value: String) { self = .string(value) }
    public init(arrayLiteral elements: JSONValue...) { self = .array(elements) }
    public init(dictionaryLiteral elements: (String, JSONValue)...) {
        var object: [String: JSONValue] = [:]
        for (key, value) in elements { object[key] = value }
        self = .object(object)
    }
}

extension JSONValue {
    public init(_ int: Int) { self = .number(Double(int)) }
    public init(_ double: Double) { self = .number(double) }
    public init(_ string: String) { self = .string(string) }
    public init(_ bool: Bool) { self = .bool(bool) }
}
