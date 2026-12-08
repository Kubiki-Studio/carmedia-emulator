import XCTest
@testable import EmulatorMCP

final class MCPSecurityTests: XCTestCase {
    func testTokensAreLongRandomAndURLSafe() {
        let a = MCPSecurity.generateToken(), b = MCPSecurity.generateToken()
        XCTAssertNotEqual(a, b)
        XCTAssertEqual(a.count, 43)
        XCTAssertNil(a.rangeOfCharacter(from: CharacterSet(charactersIn: "+/=")))
    }

    func testConstantTimeEquals() {
        XCTAssertTrue(MCPSecurity.constantTimeEquals("abc", "abc"))
        XCTAssertFalse(MCPSecurity.constantTimeEquals("abc", "abd"))
        XCTAssertFalse(MCPSecurity.constantTimeEquals("abc", "abcd"))
        XCTAssertFalse(MCPSecurity.constantTimeEquals("", "a"))
    }

    func testBearerParsing() {
        XCTAssertEqual(MCPSecurity.bearerToken(from: "Bearer tok"), "tok")
        XCTAssertEqual(MCPSecurity.bearerToken(from: "bearer tok"), "tok")
        XCTAssertNil(MCPSecurity.bearerToken(from: "Basic dXNlcjpwYXNz"))
        XCTAssertNil(MCPSecurity.bearerToken(from: "Bearer "))
        XCTAssertNil(MCPSecurity.bearerToken(from: nil))
    }

    func testHostAllowsOnlyLoopbackNames() {
        XCTAssertTrue(MCPSecurity.isAllowedHost("127.0.0.1:7391", port: 7391))
        XCTAssertTrue(MCPSecurity.isAllowedHost("localhost:7391", port: 7391))
        XCTAssertTrue(MCPSecurity.isAllowedHost("127.0.0.1", port: 7391))
        XCTAssertFalse(MCPSecurity.isAllowedHost("127.0.0.1:7392", port: 7391), "port must match")
        XCTAssertFalse(MCPSecurity.isAllowedHost("evil.example:7391", port: 7391), "DNS rebinding host")
        XCTAssertFalse(MCPSecurity.isAllowedHost("127.0.0.1.evil.example:7391", port: 7391))
        XCTAssertFalse(MCPSecurity.isAllowedHost(nil, port: 7391))
        XCTAssertFalse(MCPSecurity.isAllowedHost("", port: 7391))
    }

    func testOriginPolicy() {
        XCTAssertTrue(MCPSecurity.isAllowedOrigin(nil, port: 7391), "non-browser clients send no Origin")
        XCTAssertTrue(MCPSecurity.isAllowedOrigin("http://127.0.0.1:7391", port: 7391))
        XCTAssertTrue(MCPSecurity.isAllowedOrigin("http://localhost", port: 7391))
        XCTAssertFalse(MCPSecurity.isAllowedOrigin("https://evil.example", port: 7391))
        XCTAssertFalse(MCPSecurity.isAllowedOrigin("null", port: 7391), "sandboxed frames are not trusted")
        XCTAssertFalse(MCPSecurity.isAllowedOrigin("http://127.0.0.1:9999", port: 7391))
    }

    // MARK: Gate matrix

    private let token = "t0ken"

    private func gate(method: String = "POST", path: String = "/mcp", host: String? = "127.0.0.1:7391",
                      origin: String? = nil, auth: String? = "Bearer t0ken", contentType: String? = "application/json",
                      contentLength: String? = nil, session: String? = nil, expectedSession: String? = nil) -> MCPRequestGate {
        var headers: [(String, String)] = []
        if let host { headers.append(("Host", host)) }
        if let origin { headers.append(("Origin", origin)) }
        if let auth { headers.append(("Authorization", auth)) }
        if let contentType { headers.append(("Content-Type", contentType)) }
        if let contentLength { headers.append(("Content-Length", contentLength)) }
        if let session { headers.append(("Mcp-Session-Id", session)) }
        return MCPRequestGate.evaluate(method: method, path: path, headers: headers, expectedToken: token,
                                       expectedSessionID: expectedSession, port: 7391)
    }

    func testHappyPath() {
        XCTAssertEqual(gate(), .allowed)
        XCTAssertEqual(gate(path: "/mcp?x=1"), .allowed)
        XCTAssertEqual(gate(contentType: "application/json; charset=utf-8"), .allowed)
        XCTAssertEqual(gate(method: "DELETE", contentType: nil), .allowed)
    }

    func testTokenIsMandatoryEverywhere() {
        XCTAssertEqual(gate(auth: nil), .unauthorized)
        XCTAssertEqual(gate(auth: "Bearer wrong"), .unauthorized)
        XCTAssertEqual(gate(auth: "Basic abc"), .unauthorized)
        XCTAssertEqual(gate(method: "DELETE", auth: nil, contentType: nil), .unauthorized)
    }

    func testForeignHostOrBrowserOriginIsRefusedEvenWithToken() {
        XCTAssertEqual(gate(host: "attacker.example:7391"), .forbiddenOrigin)
        XCTAssertEqual(gate(origin: "https://attacker.example"), .forbiddenOrigin)
        XCTAssertEqual(gate(host: nil), .forbiddenOrigin)
    }

    func testOnlyPostCarriesMessages() {
        XCTAssertEqual(gate(method: "GET", contentType: nil), .methodNotAllowed)
        XCTAssertEqual(gate(method: "OPTIONS", contentType: nil), .methodNotAllowed)
        XCTAssertEqual(gate(method: "PUT"), .methodNotAllowed)
    }

    func testPathAndPayloadChecks() {
        XCTAssertEqual(gate(path: "/"), .notFound)
        XCTAssertEqual(gate(path: "/mcp/../admin"), .notFound)
        XCTAssertEqual(gate(contentType: "text/plain"), .unsupportedMediaType)
        XCTAssertEqual(gate(contentType: nil), .unsupportedMediaType)
        XCTAssertEqual(gate(contentLength: String(MCPRequestGate.maxBodyBytes + 1)), .payloadTooLarge)
    }

    func testSessionMismatchIs404ButAbsentSessionIsFine() {
        XCTAssertEqual(gate(session: "other", expectedSession: "mine"), .notFound)
        XCTAssertEqual(gate(session: "mine", expectedSession: "mine"), .allowed)
        XCTAssertEqual(gate(session: nil, expectedSession: "mine"), .allowed)
    }

    func testUnauthorizedIsCheckedBeforeMethodSoProbesLearnNothing() {
        // A GET without a token is 401, not 405: the method is only evaluated for holders of the token.
        XCTAssertEqual(gate(method: "GET", auth: nil, contentType: nil), .unauthorized)
    }
}
