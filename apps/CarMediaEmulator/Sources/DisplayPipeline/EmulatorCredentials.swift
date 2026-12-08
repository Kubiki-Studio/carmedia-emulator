import CryptoKit
import Foundation

/// Signs short-lived JWTs for the emulator gRPC endpoint.
///
/// The emulator trusts JWK sets placed into its per-instance `jwks` directory and
/// rewrites `active.jwk` with the keys it has loaded. Keys are ephemeral: a fresh
/// P-256 key is generated for every process and is never persisted or logged.
public final class EmulatorCredentials: @unchecked Sendable {
    public static let issuer = "android-studio"

    private let privateKey: P256.Signing.PrivateKey
    public let keyID: String
    private let lock = NSLock()
    private var registeredFile: URL?
    private var cachedToken: (value: String, expiry: Date)?

    public init(keyID: String = UUID().uuidString) {
        privateKey = P256.Signing.PrivateKey()
        self.keyID = keyID
    }

    deinit {
        unregister()
    }

    /// JWK set containing only the public verification key.
    public var publicJWKSet: String {
        let raw = privateKey.publicKey.rawRepresentation
        let x = raw.prefix(32)
        let y = raw.suffix(32)
        let jwk: [String: Any] = [
            "kty": "EC",
            "crv": "P-256",
            "alg": "ES256",
            "use": "sig",
            "kid": keyID,
            "x": Self.base64URL(x),
            "y": Self.base64URL(y),
        ]
        let set: [String: Any] = ["keys": [jwk]]
        let data = try! JSONSerialization.data(withJSONObject: set, options: [.sortedKeys])
        return String(decoding: data, as: UTF8.self)
    }

    /// Publishes the public key to the emulator and waits until the emulator reports it as loaded.
    public func register(with instance: EmulatorInstance, timeout: TimeInterval = 8) async throws {
        let file = instance.jwksDirectory.appendingPathComponent("carmedia-\(keyID).jwk")
        try FileManager.default.createDirectory(at: instance.jwksDirectory, withIntermediateDirectories: true)
        try publicJWKSet.write(to: file, atomically: true, encoding: .utf8)
        remember(file)

        let deadline = Date().addingTimeInterval(timeout)
        while Date() < deadline {
            if let active = try? String(contentsOf: instance.activeJWKFile, encoding: .utf8),
               active.contains(keyID) {
                return
            }
            try await Task.sleep(nanoseconds: 40_000_000)
        }
        throw EmulatorCredentialsError.keyNotAccepted(instance.activeJWKFile.path)
    }

    private func remember(_ file: URL) {
        lock.lock()
        registeredFile = file
        lock.unlock()
    }

    /// Removes the published key. Safe to call repeatedly.
    public func unregister() {
        lock.lock()
        let file = registeredFile
        registeredFile = nil
        lock.unlock()
        if let file { try? FileManager.default.removeItem(at: file) }
    }

    /// A bearer token valid for at least `minimumRemaining` seconds.
    public func bearerToken(now: Date = Date(), lifetime: TimeInterval = 3600, minimumRemaining: TimeInterval = 300) -> String {
        lock.lock()
        defer { lock.unlock() }
        if let cached = cachedToken, cached.expiry.timeIntervalSince(now) > minimumRemaining {
            return cached.value
        }
        let expiry = now.addingTimeInterval(lifetime)
        let token = mint(issuedAt: now, expiry: expiry)
        cachedToken = (token, expiry)
        return token
    }

    func mint(issuedAt: Date, expiry: Date) -> String {
        // The emulator's validator rejects a `typ` header, so only `alg` and `kid` are sent.
        let header: [String: Any] = ["alg": "ES256", "kid": keyID]
        let claims: [String: Any] = [
            "iss": Self.issuer,
            "iat": Int(issuedAt.timeIntervalSince1970),
            "exp": Int(expiry.timeIntervalSince1970),
        ]
        let headerData = try! JSONSerialization.data(withJSONObject: header, options: [.sortedKeys])
        let claimsData = try! JSONSerialization.data(withJSONObject: claims, options: [.sortedKeys])
        let signingInput = "\(Self.base64URL(headerData)).\(Self.base64URL(claimsData))"
        let signature = try! privateKey.signature(for: Data(signingInput.utf8))
        return "\(signingInput).\(Self.base64URL(signature.rawRepresentation))"
    }

    static func base64URL<D: DataProtocol>(_ data: D) -> String {
        Data(data).base64EncodedString()
            .replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "=", with: "")
    }
}

public enum EmulatorCredentialsError: LocalizedError {
    case keyNotAccepted(String)

    public var errorDescription: String? {
        switch self {
        case let .keyNotAccepted(path):
            return "Эмулятор не подтвердил ключ доступа gRPC (\(path))."
        }
    }
}
