import Foundation
import Security

/// The security layer that gates every HTTP request before it reaches the protocol.
///
/// Threat model: the server listens on loopback only, but loopback is reachable by every
/// local process and, through DNS rebinding or a malicious page, by the user's browser.
/// So each request must carry a per-session bearer token that only the authenticated app UI
/// ever shows, and browser-originated requests are rejected by Host/Origin validation.
public enum MCPSecurity {
    /// 32 random bytes as URL-safe base64 (43 characters). Fresh on every server start.
    public static func generateToken() -> String {
        var bytes = [UInt8](repeating: 0, count: 32)
        let status = SecRandomCopyBytes(kSecRandomDefault, bytes.count, &bytes)
        precondition(status == errSecSuccess, "SecRandomCopyBytes failed: \(status)")
        return Data(bytes).base64EncodedString()
            .replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "=", with: "")
    }

    /// Constant-time comparison so a local attacker cannot learn the token byte by byte
    /// from response timing.
    public static func constantTimeEquals(_ a: String, _ b: String) -> Bool {
        let lhs = Array(a.utf8), rhs = Array(b.utf8)
        guard lhs.count == rhs.count else { return false }
        var diff: UInt8 = 0
        for index in lhs.indices { diff |= lhs[index] ^ rhs[index] }
        return diff == 0
    }

    /// Extracts the bearer credential from an `Authorization` header value.
    public static func bearerToken(from authorization: String?) -> String? {
        guard let authorization else { return nil }
        let parts = authorization.split(separator: " ", maxSplits: 1, omittingEmptySubsequences: true)
        guard parts.count == 2, parts[0].lowercased() == "bearer" else { return nil }
        let token = parts[1].trimmingCharacters(in: .whitespaces)
        return token.isEmpty ? nil : token
    }

    /// Hosts we are willing to answer as. Anything else means the request was addressed to a
    /// name that resolved to us (DNS rebinding) or was proxied; refuse it.
    public static func isAllowedHost(_ host: String?, port: Int) -> Bool {
        guard let host = host?.trimmingCharacters(in: .whitespaces).lowercased(), !host.isEmpty else { return false }
        let allowedNames = ["127.0.0.1", "localhost", "[::1]"]
        for name in allowedNames {
            if host == name || host == "\(name):\(port)" { return true }
        }
        return false
    }

    /// Browsers attach `Origin` to cross-site requests. Non-browser clients (Claude Code,
    /// Cursor, curl) send none, which is allowed. A present Origin must be a loopback page;
    /// `null` (sandboxed frames, file pages) is rejected.
    public static func isAllowedOrigin(_ origin: String?, port: Int) -> Bool {
        guard let origin = origin?.trimmingCharacters(in: .whitespaces).lowercased() else { return true }
        if origin.isEmpty { return true }
        let allowed = ["http://127.0.0.1", "http://localhost", "http://[::1]"]
        for base in allowed {
            if origin == base || origin == "\(base):\(port)" { return true }
        }
        return false
    }
}

/// Outcome of the pre-protocol request gate. Kept as data so it is trivially unit-testable
/// and so the HTTP layer only has to map it to a status code.
public enum MCPRequestGate: Equatable, Sendable {
    case allowed
    case unauthorized           // 401: missing or wrong bearer token
    case forbiddenOrigin        // 403: browser origin or foreign Host
    case methodNotAllowed       // 405: only POST carries JSON-RPC
    case notFound               // 404: wrong path or unknown session
    case payloadTooLarge        // 413
    case unsupportedMediaType   // 415: body must be JSON

    public static let maxBodyBytes = 1_048_576

    /// Evaluates everything that can be decided from the request line and headers.
    /// The body size is checked separately while it streams in.
    ///
    /// `expectedToken` is optional so a revoked server fails closed: once the credential is
    /// cleared (launcher close, MCP stop) every request is unauthorized, even one already in flight
    /// toward a socket that has not finished closing yet.
    public static func evaluate(
        method: String,
        path: String,
        headers: [(String, String)],
        expectedToken: String?,
        expectedSessionID: String?,
        port: Int
    ) -> MCPRequestGate {
        func header(_ name: String) -> String? {
            headers.first { $0.0.caseInsensitiveCompare(name) == .orderedSame }?.1
        }

        // Path first so probing for other endpoints reveals nothing about auth state.
        let normalizedPath = path.split(separator: "?", maxSplits: 1).first.map(String.init) ?? path
        guard normalizedPath == "/mcp" || normalizedPath == "/mcp/" else { return .notFound }

        // Host/Origin before the token: a rebinding page never gets to see a 401 vs 403 difference
        // for a token it does not have anyway, and a foreign Host is refused even with a token.
        guard MCPSecurity.isAllowedHost(header("Host"), port: port) else { return .forbiddenOrigin }
        guard MCPSecurity.isAllowedOrigin(header("Origin"), port: port) else { return .forbiddenOrigin }

        guard let expectedToken,
              let presented = MCPSecurity.bearerToken(from: header("Authorization")),
              MCPSecurity.constantTimeEquals(presented, expectedToken) else { return .unauthorized }

        switch method.uppercased() {
        case "POST":
            break
        case "DELETE":
            // Session termination is accepted (no body). Handled by the caller.
            return .allowed
        default:
            // GET would open a server-to-client SSE stream, which this server does not offer.
            return .methodNotAllowed
        }

        if let contentType = header("Content-Type") {
            guard contentType.lowercased().hasPrefix("application/json") else { return .unsupportedMediaType }
        } else {
            return .unsupportedMediaType
        }

        if let length = header("Content-Length").flatMap(Int.init), length > maxBodyBytes {
            return .payloadTooLarge
        }

        if let expectedSessionID, let presentedSession = header("Mcp-Session-Id"),
           !MCPSecurity.constantTimeEquals(presentedSession, expectedSessionID) {
            // Per the MCP spec an unknown session is 404, prompting the client to re-initialize.
            return .notFound
        }

        return .allowed
    }
}
