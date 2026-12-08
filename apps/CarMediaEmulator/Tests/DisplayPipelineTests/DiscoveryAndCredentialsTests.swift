import CryptoKit
import XCTest
@testable import DisplayPipeline

final class DiscoveryAndCredentialsTests: XCTestCase {
    func testDiscoveryFileParsing() throws {
        let contents = """
        emulator.build=13610412
        avd.id=lixiang-a11
        port.serial=5554
        port.adb=5555
        avd.name=lixiang-a11
        grpc.jwks=/tmp/running/45932/jwks/abc
        emulator.version=35.6.11.0
        cmdline="emulator" "-avd" "lixiang-a11"
        grpc.token=secret
        grpc.jwk_active=/tmp/running/45932/jwks/abc/active.jwk
        grpc.port=8554
        """
        let instance = try EmulatorDiscovery.parse(contents: contents, path: "/tmp/running/pid_45932.ini")
        XCTAssertEqual(instance.pid, 45932)
        XCTAssertEqual(instance.avdName, "lixiang-a11")
        XCTAssertEqual(instance.adbSerial, "emulator-5554")
        XCTAssertEqual(instance.grpcPort, 8554)
        XCTAssertEqual(instance.jwksDirectory.path, "/tmp/running/45932/jwks/abc")
        XCTAssertEqual(instance.activeJWKFile.lastPathComponent, "active.jwk")
        XCTAssertEqual(instance.emulatorVersion, "35.6.11.0")
    }

    func testDiscoveryRejectsFilesWithoutGRPC() {
        XCTAssertThrowsError(try EmulatorDiscovery.parse(contents: "avd.name=x\nport.serial=5554\n", path: "/tmp/pid_1.ini"))
    }

    func testDiscoveryFindsSerialAmongInstances() throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent("discovery-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let pid = ProcessInfo.processInfo.processIdentifier
        try "avd.name=a\nport.serial=5556\ngrpc.port=8555\ngrpc.jwks=/tmp/a\n".write(to: directory.appendingPathComponent("pid_\(pid).ini"), atomically: true, encoding: .utf8)
        try "avd.name=dead\nport.serial=5554\ngrpc.port=8554\ngrpc.jwks=/tmp/b\n".write(to: directory.appendingPathComponent("pid_999999.ini"), atomically: true, encoding: .utf8)
        XCTAssertEqual(try EmulatorDiscovery.instance(serial: "emulator-5556", directory: directory).avdName, "a")
        XCTAssertThrowsError(try EmulatorDiscovery.instance(serial: "emulator-5554", directory: directory)) { error in
            XCTAssertEqual(error as? EmulatorDiscoveryError, .noRunningEmulator(serial: "emulator-5554"))
        }
    }

    func testJWTIsSignedWithPublishedKeyAndCached() throws {
        let credentials = EmulatorCredentials(keyID: "test-kid")
        let set = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(credentials.publicJWKSet.utf8)) as? [String: Any])
        let keys = try XCTUnwrap(set["keys"] as? [[String: Any]])
        XCTAssertEqual(keys.count, 1)
        XCTAssertEqual(keys[0]["kty"] as? String, "EC")
        XCTAssertEqual(keys[0]["crv"] as? String, "P-256")
        XCTAssertEqual(keys[0]["alg"] as? String, "ES256")
        XCTAssertEqual(keys[0]["kid"] as? String, "test-kid")

        func decode(_ text: String) -> Data {
            var base64 = text.replacingOccurrences(of: "-", with: "+").replacingOccurrences(of: "_", with: "/")
            while base64.count % 4 != 0 { base64 += "=" }
            return Data(base64Encoded: base64)!
        }
        let now = Date(timeIntervalSince1970: 1_789_273_000)
        let token = credentials.bearerToken(now: now)
        let parts = token.split(separator: ".").map(String.init)
        XCTAssertEqual(parts.count, 3)
        let header = try XCTUnwrap(JSONSerialization.jsonObject(with: decode(parts[0])) as? [String: Any])
        XCTAssertEqual(header["alg"] as? String, "ES256")
        XCTAssertEqual(header["kid"] as? String, "test-kid")
        XCTAssertNil(header["typ"], "the emulator rejects a typ header")
        let claims = try XCTUnwrap(JSONSerialization.jsonObject(with: decode(parts[1])) as? [String: Any])
        XCTAssertEqual(claims["iss"] as? String, "android-studio")
        XCTAssertEqual(claims["iat"] as? Int, 1_789_273_000)
        XCTAssertEqual(claims["exp"] as? Int, 1_789_273_000 + 3600)

        // Verify the signature with the published public key.
        let x = decode(keys[0]["x"] as! String), y = decode(keys[0]["y"] as! String)
        let publicKey = try P256.Signing.PublicKey(rawRepresentation: x + y)
        let signature = try P256.Signing.ECDSASignature(rawRepresentation: decode(parts[2]))
        XCTAssertTrue(publicKey.isValidSignature(signature, for: Data("\(parts[0]).\(parts[1])".utf8)))

        XCTAssertEqual(credentials.bearerToken(now: now.addingTimeInterval(60)), token, "token is reused while valid")
        XCTAssertNotEqual(credentials.bearerToken(now: now.addingTimeInterval(3500)), token, "token is renewed before expiry")
    }

    func testRegisterPublishesKeyAndWaitsForActivation() async throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent("jwks-\(UUID().uuidString)")
        let jwks = root.appendingPathComponent("jwks")
        let active = jwks.appendingPathComponent("active.jwk")
        try FileManager.default.createDirectory(at: jwks, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: root) }
        let instance = EmulatorInstance(pid: 1, avdName: "a", adbPort: 5555, consolePort: 5554, grpcPort: 8554, jwksDirectory: jwks, activeJWKFile: active, emulatorVersion: "")
        let credentials = EmulatorCredentials(keyID: "kid-1")
        let activator = Task {
            // Simulate the emulator: wait for a client key file and echo it into active.jwk.
            while true {
                let names = (try? FileManager.default.contentsOfDirectory(atPath: jwks.path)) ?? []
                if let name = names.first(where: { $0.hasPrefix("carmedia-") }) {
                    try? FileManager.default.copyItem(at: jwks.appendingPathComponent(name), to: active)
                    return
                }
                try? await Task.sleep(nanoseconds: 10_000_000)
            }
        }
        try await credentials.register(with: instance, timeout: 3)
        await activator.value
        XCTAssertTrue(FileManager.default.fileExists(atPath: jwks.appendingPathComponent("carmedia-kid-1.jwk").path))
        credentials.unregister()
        XCTAssertFalse(FileManager.default.fileExists(atPath: jwks.appendingPathComponent("carmedia-kid-1.jwk").path))
    }

    func testSharedRegionIsPageAlignedZeroedAndUnlinked() throws {
        let region = try SharedFrameRegion(display: 2, size: 800 * 320 * 4)
        XCTAssertEqual(region.size % Int(getpagesize()), 0)
        XCTAssertGreaterThanOrEqual(region.size, 800 * 320 * 4)
        XCTAssertLessThan(region.name.count, 31)
        XCTAssertEqual(region.base.load(fromByteOffset: region.size - 1, as: UInt8.self), 0)
        region.base.storeBytes(of: 0xAB, as: UInt8.self)
        XCTAssertEqual(region.base.load(as: UInt8.self), 0xAB)
        region.unlink()
        region.unlink()
    }
}
