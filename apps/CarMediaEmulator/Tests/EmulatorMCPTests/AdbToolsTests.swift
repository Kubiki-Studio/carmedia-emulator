import XCTest
@testable import EmulatorMCP

/// The adb-shaped tools: permissions, app lifecycle, display geometry, text and files.
/// Each test asserts both the exact argv that would reach adb and that invalid input is
/// refused before anything is executed.
final class AdbToolsTests: XCTestCase {
    private var host: FakeHost!
    private var registry: MCPToolRegistry!
    private var advanced: MCPFlag!

    override func setUp() {
        super.setUp()
        host = FakeHost()
        advanced = MCPFlag(false)
        registry = EmulatorTools.registry(host: host, advanced: advanced)
    }

    private func call(_ tool: String, _ arguments: JSONValue = [:]) async -> (text: String, isError: Bool) {
        let outcome = await registry.call(tool, arguments: arguments)
        let text = outcome.content.compactMap { if case let .text(value) = $0 { return value } else { return nil } }.joined(separator: "\n")
        return (text, outcome.isError)
    }

    // MARK: Permissions

    func testGrantAndRevokeQuoteAndValidate() async {
        var result = await call("grant_permission", ["package": "com.example.app", "permission": "android.permission.CAMERA"])
        XCTAssertFalse(result.isError, result.text)
        XCTAssertEqual(host.lastCall, ["shell", "pm", "grant", "'com.example.app'", "'android.permission.CAMERA'"])

        result = await call("revoke_permission", ["package": "com.example.app", "permission": "android.permission.CAMERA"])
        XCTAssertFalse(result.isError, result.text)
        XCTAssertEqual(host.lastCall?[2], "revoke")

        // Injection attempts never reach adb.
        let before = host.calls.count
        result = await call("grant_permission", ["package": "com.example.app", "permission": "android.permission.CAMERA; rm -rf /"])
        XCTAssertTrue(result.isError)
        result = await call("grant_permission", ["package": "com.example.app && id", "permission": "android.permission.CAMERA"])
        XCTAssertTrue(result.isError)
        XCTAssertEqual(host.calls.count, before, "invalid arguments must not run anything")
    }

    func testGrantReportsFailureFromPm() async {
        host.scripted = [("shell pm grant", ADBResult(status: 255, output: Data("Operation not allowed: not a changeable permission type".utf8)))]
        let result = await call("grant_permission", ["package": "com.example.app", "permission": "android.permission.INTERNET"])
        XCTAssertTrue(result.isError)
        XCTAssertTrue(result.text.contains("not a changeable permission"), result.text)
    }

    // MARK: Protected packages

    func testDestructiveToolsRefuseHeadUnitPackages() async {
        for package in ["com.lixiang.sidebar", "com.android.systemui", "android", "com.chehejia.oc", "com.carmedia.limesh"] {
            let uninstall = await call("uninstall_app", ["package": .string(package)])
            XCTAssertTrue(uninstall.isError, "uninstall of \(package) must be refused")
            let clear = await call("clear_app_data", ["package": .string(package)])
            XCTAssertTrue(clear.isError, "clearing \(package) must be refused")
        }
        XCTAssertTrue(host.calls.isEmpty, "nothing may reach adb for protected packages")
    }

    func testDestructiveToolsAllowThirdPartyPackages() async {
        host.scripted = [("uninstall", ADBResult(status: 0, output: Data("Success\n".utf8))),
                         ("shell pm clear", ADBResult(status: 0, output: Data("Success\n".utf8)))]
        var result = await call("uninstall_app", ["package": "com.example.app"])
        XCTAssertFalse(result.isError, result.text)
        XCTAssertEqual(host.lastCall, ["uninstall", "com.example.app"])

        result = await call("clear_app_data", ["package": "com.example.app"])
        XCTAssertFalse(result.isError, result.text)
        XCTAssertEqual(host.lastCall, ["shell", "pm", "clear", "'com.example.app'"])
    }

    func testForceStopIsAllowedEverywhereBecauseItIsRecoverable() async {
        let result = await call("force_stop", ["package": "com.lixiang.sidebar"])
        XCTAssertFalse(result.isError, result.text)
        XCTAssertEqual(host.lastCall, ["shell", "am", "force-stop", "'com.lixiang.sidebar'"])
    }

    // MARK: Display geometry

    func testDensityRequiresValueOrResetAndClampsRange() async {
        var result = await call("set_display_density", ["display": 0])
        XCTAssertTrue(result.isError, "neither density nor reset given")

        result = await call("set_display_density", ["display": 0, "density": 20])
        XCTAssertTrue(result.isError, "below the allowed range")

        result = await call("set_display_density", ["display": 0, "density": 240])
        XCTAssertFalse(result.isError, result.text)
        XCTAssertEqual(host.calls[host.calls.count - 2], ["shell", "wm", "density", "240", "-d", "0"])

        result = await call("set_display_density", ["display": 1, "reset": true])
        XCTAssertFalse(result.isError, result.text)
        XCTAssertEqual(host.calls[host.calls.count - 2], ["shell", "wm", "density", "reset", "-d", "1"])
    }

    func testDisplaySizeNeedsBothEdgesOrReset() async {
        var result = await call("set_display_size", ["width": 1920])
        XCTAssertTrue(result.isError, "height missing")

        result = await call("set_display_size", ["display": 2, "width": 1920, "height": 1080])
        XCTAssertFalse(result.isError, result.text)
        XCTAssertEqual(host.calls[host.calls.count - 2], ["shell", "wm", "size", "1920x1080", "-d", "2"])

        result = await call("set_display_size", ["display": 2, "reset": true])
        XCTAssertFalse(result.isError, result.text)
        XCTAssertEqual(host.calls[host.calls.count - 2], ["shell", "wm", "size", "reset", "-d", "2"])
    }

    func testCurrentActivityFiltersLocally() async {
        let dump = """
        Display #0
          mResumedActivity: ActivityRecord{1 u0 com.lixiang.sidebar/.MainLauncher t48}
          some other line
        Display #1
          mResumedActivity: ActivityRecord{2 u0 com.lixiang.psglauncher/.Launcher t50}
        """
        host.scripted = [("shell dumpsys activity", ADBResult(status: 0, output: Data(dump.utf8)))]
        let result = await call("current_activity")
        XCTAssertFalse(result.isError, result.text)
        XCTAssertTrue(result.text.contains("com.lixiang.sidebar"))
        XCTAssertTrue(result.text.contains("com.lixiang.psglauncher"))
        XCTAssertFalse(result.text.contains("some other line"))
        XCTAssertEqual(host.lastCall, ["shell", "dumpsys", "activity", "activities"], "no shell pipeline")
    }

    // MARK: Properties

    func testGetPropByNameAndPrefix() async {
        host.scripted = [("shell getprop 'ro.build.type'", ADBResult(status: 0, output: Data("user\n".utf8)))]
        var result = await call("get_prop", ["name": "ro.build.type"])
        XCTAssertFalse(result.isError, result.text)
        XCTAssertTrue(result.text.contains("ro.build.type=user"))

        host.scripted = [("shell getprop", ADBResult(status: 0, output: Data("[ro.build.type]: [user]\n[persist.sys.locale]: [ru-RU]\n".utf8)))]
        result = await call("get_prop", ["prefix": "ro."])
        XCTAssertFalse(result.isError, result.text)
        XCTAssertTrue(result.text.contains("ro.build.type"))
        XCTAssertFalse(result.text.contains("persist.sys.locale"))

        result = await call("get_prop", [:])
        XCTAssertTrue(result.isError, "either name or prefix is required")

        result = await call("get_prop", ["name": "ro.build.type; id"])
        XCTAssertTrue(result.isError, "invalid property name")
    }

    // MARK: Text input

    func testInputTextValidatesCharset() async {
        var result = await call("input_text", ["text": "hello world"])
        XCTAssertFalse(result.isError, result.text)
        XCTAssertEqual(host.lastCall, ["shell", "input", "-d", "0", "text", "'hello world'"])

        let before = host.calls.count
        result = await call("input_text", ["text": "it's"])
        XCTAssertTrue(result.isError, "single quote would break device-shell quoting")
        result = await call("input_text", ["text": "привет"])
        XCTAssertTrue(result.isError, "adb input text is ASCII only")
        result = await call("input_text", ["text": ""])
        XCTAssertTrue(result.isError)
        XCTAssertEqual(host.calls.count, before)
    }

    // MARK: Files

    func testPushRejectsReadOnlyImagePartitions() async throws {
        let temp = FileManager.default.temporaryDirectory.appendingPathComponent("mcp-push-\(UUID().uuidString).bin")
        try Data("payload".utf8).write(to: temp)
        defer { try? FileManager.default.removeItem(at: temp) }

        for destination in ["/system/app/x.apk", "/vendor/etc/x.conf", "relative/path", "/sdcard/../system/x"] {
            let result = await call("push_file", ["localPath": .string(temp.path), "devicePath": .string(destination)])
            XCTAssertTrue(result.isError, "\(destination) must be refused")
        }
        XCTAssertTrue(host.calls.isEmpty)

        let ok = await call("push_file", ["localPath": .string(temp.path), "devicePath": "/data/local/tmp/x.bin"])
        XCTAssertFalse(ok.isError, ok.text)
        XCTAssertEqual(host.lastCall, ["push", temp.path, "/data/local/tmp/x.bin"])
    }

    func testPushRequiresAnExistingLocalFile() async {
        let result = await call("push_file", ["localPath": "/definitely/missing.bin", "devicePath": "/sdcard/x.bin"])
        XCTAssertTrue(result.isError)
        XCTAssertTrue(host.calls.isEmpty)
    }

    func testPullRefusesSystemFoldersAndSilentOverwrite() async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent("mcp-pull-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let target = directory.appendingPathComponent("out.txt")

        var result = await call("pull_file", ["devicePath": "/sdcard/a.txt", "localPath": "/usr/bin/evil"])
        XCTAssertTrue(result.isError, "system folders are refused")

        result = await call("pull_file", ["devicePath": "/sdcard/a.txt", "localPath": .string(directory.appendingPathComponent("missing/out.txt").path)])
        XCTAssertTrue(result.isError, "destination folder must exist")

        result = await call("pull_file", ["devicePath": "/sdcard/a.txt", "localPath": .string(target.path)])
        XCTAssertFalse(result.isError, result.text)
        XCTAssertEqual(host.lastCall, ["pull", "/sdcard/a.txt", target.path])

        try Data("already here".utf8).write(to: target)
        result = await call("pull_file", ["devicePath": "/sdcard/a.txt", "localPath": .string(target.path)])
        XCTAssertTrue(result.isError, "must not silently overwrite")
        result = await call("pull_file", ["devicePath": "/sdcard/a.txt", "localPath": .string(target.path), "overwrite": true])
        XCTAssertFalse(result.isError, result.text)
    }

    // MARK: dumpsys parsing

    func testPackageDumpFieldExtraction() {
        let dump = """
        Packages:
          Package [com.example.app] (abc):
            userId=10123
            codePath=/data/app/com.example.app-1
            versionCode=42 minSdk=30 targetSdk=33
            versionName=1.2.3
            firstInstallTime=2026-09-20 10:00:00
        """
        XCTAssertEqual(PackageDump.field("versionName", in: dump), "1.2.3")
        XCTAssertEqual(PackageDump.field("versionCode", in: dump), "42", "must stop at the first space")
        XCTAssertEqual(PackageDump.field("targetSdk", in: dump), nil, "not at line start, so not extracted")
        XCTAssertEqual(PackageDump.field("codePath", in: dump), "/data/app/com.example.app-1")
        XCTAssertNil(PackageDump.field("nonexistent", in: dump))
    }

    func testAppInfoRefusesUnknownPackage() async {
        host.scripted = [("shell dumpsys package", ADBResult(status: 0, output: Data("Packages:\n".utf8)))]
        let result = await call("app_info", ["package": "com.example.missing"])
        XCTAssertTrue(result.isError)
        XCTAssertTrue(result.text.contains("not installed"), result.text)
    }
}
