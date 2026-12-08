import Foundation

enum EmulatorPhase: Equatable {
    case stopped
    case preparing
    case starting
    case ready
    case stopping
    case error
}

@MainActor
final class EmulatorController: ObservableObject {
    private static let carModelEnabledKey = "emulator.carModelEnabled"
    /// Unity-карточка машины в левой панели. Её процесс крутится непрерывно.
    private static let carModelPackage = "com.lixiang.eid"

    @Published private(set) var softwareRendering = false
    @Published private(set) var phase: EmulatorPhase = .stopped
    @Published private(set) var detail = "Среда ещё не запущена"
    /// Показывать трёхмерную модель. Выключение останавливает `com.lixiang.eid`.
    @Published var carModelEnabled: Bool {
        didSet {
            guard !previewMode, carModelEnabled != oldValue else { return }
            UserDefaults.standard.set(carModelEnabled, forKey: Self.carModelEnabledKey)
            Task { await applyCarModel() }
        }
    }

    let expectedImageName = "Lixiang"
    private let previewMode: Bool
    private var ensuringDisplays = false
    private var lastDisplayCheck: TimeInterval = 0
    /// Minimum spacing between two display checks (each one is a few ADB calls).
    private static let displayCheckInterval: TimeInterval = 20

    var isReady: Bool { phase == .ready }
    var isBusy: Bool { [.preparing, .starting, .stopping].contains(phase) }

    init(previewReady: Bool = false) {
        previewMode = previewReady
        if UserDefaults.standard.object(forKey: Self.carModelEnabledKey) == nil {
            carModelEnabled = true
        } else {
            carModelEnabled = UserDefaults.standard.bool(forKey: Self.carModelEnabledKey)
        }
        if previewReady {
            phase = .ready
            detail = "Lixiang готов к работе"
            return
        }

        Task { await refresh() }
    }

    func refresh() async {
        guard !previewMode, !isBusy else { return }
        guard let adb = sdkPaths?.adb else {
            phase = .stopped
            detail = bundledSDKExists ? "Компоненты будут установлены при первом запуске" : "Нужен Android SDK для macOS"
            return
        }
        let result = await CommandRunner.run(adb.path, ["-s", "emulator-5554", "shell", "getprop", "sys.boot_completed"])
        if result.status == 0, result.output.trimmingCharacters(in: .whitespacesAndNewlines) == "1" {
            guard !isBusy else { return }
            phase = .ready
            detail = "Lixiang готов к работе"
            await checkRenderer(adb: adb)
            await applyCarModel()
        } else if !isBusy {
            softwareRendering = false
            phase = .stopped
            detail = "Среда ещё не запущена"
        }
    }

    func startIfNeeded() async {
        await refresh()
        switch phase {
        case .stopped:
            start()
        case .ready:
            // Android was already running (the app was restarted): a framework restart inside
            // the guest silently drops the passenger display and HUD, so check them now.
            await ensureDisplays()
        default:
            break
        }
    }

    /// Re-creates the passenger display and HUD if Android lost them and puts the docks back.
    /// A `system_server` restart inside the guest removes both virtual displays while the
    /// emulator keeps streaming their last frame, so the windows look frozen. Runs the bundled
    /// `screen.sh displays`: a cheap no-op when everything is in place; it never restarts
    /// Android and never rewrites vehicle data. Throttled and never run twice at once.
    func ensureDisplays() async {
        guard !previewMode, phase == .ready, !ensuringDisplays else { return }
        guard Date().timeIntervalSinceReferenceDate - lastDisplayCheck >= Self.displayCheckInterval else { return }
        ensuringDisplays = true
        defer { ensuringDisplays = false }
        do {
            let paths = try requireSDK()
            let script = try screenScript()
            let result = await CommandRunner.run("/bin/bash", [script.path, "displays"], environment: runtimeEnvironment(paths))
            lastDisplayCheck = Date().timeIntervalSinceReferenceDate
            if result.status != 0 {
                NSLog("[emulator] display check failed: %@", Self.concise(result.output))
            }
            if !carModelEnabled {
                await applyCarModel()
            }
        } catch {
            NSLog("[emulator] display check skipped: %@", error.localizedDescription)
        }
    }

    /// Снимает нагрузку с отрисовки машины или возвращает её.
    /// Пакет и его главный поток не останавливаются: `SIGSTOP` замирает весь
    /// процесс, карточка теряет `MultiScreenEventService` и мигает «загрузкой»,
    /// а последний кадр машины всё равно остаётся на экране.
    private func applyCarModel() async {
        guard !previewMode, phase == .ready, let adb = sdkPaths?.adb else { return }
        let policy = carModelEnabled ? "o" : "i"
        let script = """
        pm enable --user 0 \(Self.carModelPackage) >/dev/null 2>&1 || true
        pid=$(pidof \(Self.carModelPackage) | awk '{print $1}')
        [ -n "$pid" ] || exit 0
        # Предыдущая версия переключателя останавливала процесс целиком.
        kill -CONT "$pid" >/dev/null 2>&1 || true
        for d in /proc/$pid/task/*; do
          name=$(cat "$d/comm" 2>/dev/null) || continue
          case "$name" in
            UnityGfxDeviceW|UnityChoreograp|RenderThread)
              chrt -\(policy) -p "$(basename "$d")" 0 >/dev/null 2>&1 || true
              ;;
          esac
        done
        """
        let result = await CommandRunner.run(adb.path, ["-s", "emulator-5554", "shell", script])
        if result.status != 0 {
            NSLog("[emulator] car model %@: %@", policy, Self.concise(result.output))
        }
    }

    private func checkRenderer(adb: URL) async {
        let result = await CommandRunner.run(adb.path, ["-s", "emulator-5554", "shell", "dumpsys", "SurfaceFlinger"])
        guard phase == .ready else { return }
        let renderer = result.output.split(separator: "\n").first { $0.hasPrefix("GLES:") }
        guard result.status == 0, let renderer else {
            detail = "Среда запущена; проверить графическое ускорение не удалось"
            return
        }
        softwareRendering = renderer.localizedCaseInsensitiveContains("SwiftShader")
        detail = softwareRendering
            ? "Графика нагружает CPU. Перезапустите среду с GPU Mac."
            : "Lixiang готов к работе"
    }

    func restartWithGPU() {
        start(restarting: true)
    }

    func start(restarting: Bool = false) {
        if previewMode {
            phase = .ready
            detail = "Lixiang готов к работе"
            return
        }
        guard !isBusy else { return }
        softwareRendering = false
        phase = .preparing
        detail = "Проверяем компоненты…"

        Task {
            do {
                let paths = try await prepareSDK()
                try requireSystemImage(paths)
                try installAVDIfNeeded()

                phase = .starting
                detail = "Загружаем систему и экраны…"
                let script = try screenScript()
                let result = await CommandRunner.run("/bin/bash", [script.path, restarting ? "restart" : "start"], environment: runtimeEnvironment(paths))
                guard result.status == 0 else {
                    throw EmulatorControlError.commandFailed(Self.concise(result.output, lastLineOnly: true))
                }
                phase = .ready
                detail = "Lixiang готов к работе"
                await checkRenderer(adb: paths.adb)
                await applyCarModel()
            } catch {
                phase = .error
                detail = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
            }
        }
    }

    func stop() {
        if previewMode {
            phase = .stopped
            detail = "Среда остановлена"
            return
        }
        guard !isBusy else { return }
        softwareRendering = false
        phase = .stopping
        detail = "Останавливаем среду…"
        Task {
            do {
                let paths = try requireSDK()
                let script = try screenScript()
                let result = await CommandRunner.run("/bin/bash", [script.path, "stop"], environment: runtimeEnvironment(paths))
                guard result.status == 0 else { throw EmulatorControlError.commandFailed(Self.concise(result.output)) }
                phase = .stopped
                detail = "Среда остановлена"
            } catch {
                phase = .error
                detail = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
            }
        }
    }

    var adbURL: URL? {
        previewMode ? URL(fileURLWithPath: "/usr/bin/true") : sdkPaths?.adb
    }

    private struct SDKPaths {
        let root: URL
        let adb: URL
        let emulator: URL
    }

    private var sdkPaths: SDKPaths? {
        if bundledSDKExists {
            return paths(at: managedSDKRoot)
        }
        let environment = ProcessInfo.processInfo.environment
        if let configured = environment["ANDROID_SDK_ROOT"], !configured.isEmpty {
            return paths(at: URL(fileURLWithPath: configured))
        }
        // A lightweight upgrade can reuse the complete SDK from a standalone install.
        let managedImage = managedSDKRoot.appendingPathComponent(Self.systemImagePath)
        if FileManager.default.fileExists(atPath: managedImage.path), let managed = paths(at: managedSDKRoot) {
            return managed
        }
        return paths(at: FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Android/sdk"))
    }

    private func paths(at root: URL) -> SDKPaths? {
        let paths = SDKPaths(
            root: root,
            adb: root.appendingPathComponent("platform-tools/adb"),
            emulator: root.appendingPathComponent("emulator/emulator")
        )
        guard FileManager.default.isExecutableFile(atPath: paths.adb.path),
              FileManager.default.isExecutableFile(atPath: paths.emulator.path) else { return nil }
        return paths
    }

    private var bundledSDKRoot: URL {
        runtimeRoot.appendingPathComponent("android-sdk")
    }

    private var bundledSDKExists: Bool {
        FileManager.default.isExecutableFile(atPath: bundledSDKRoot.appendingPathComponent("emulator/emulator").path) &&
            FileManager.default.isExecutableFile(atPath: bundledSDKRoot.appendingPathComponent("platform-tools/adb").path)
    }

    private var managedSDKRoot: URL {
        FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("CarMedia Emulator/android-sdk")
    }

    private func prepareSDK() async throws -> SDKPaths {
        if let sdkPaths { return sdkPaths }
        guard bundledSDKExists else { throw EmulatorControlError.missingSDK }

        detail = "Устанавливаем движок эмулятора…"
        let manager = FileManager.default
        try manager.createDirectory(at: managedSDKRoot, withIntermediateDirectories: true)
        for component in ["emulator", "platform-tools"] {
            let source = bundledSDKRoot.appendingPathComponent(component)
            let destination = managedSDKRoot.appendingPathComponent(component)
            if manager.fileExists(atPath: destination.path) { try manager.removeItem(at: destination) }
            let result = await CommandRunner.run("/usr/bin/ditto", [source.path, destination.path])
            guard result.status == 0 else { throw EmulatorControlError.commandFailed(Self.concise(result.output)) }
        }
        guard let paths = paths(at: managedSDKRoot) else { throw EmulatorControlError.missingSDK }
        return paths
    }

    /// Environment for the bundled `screen.sh`: managed SDK, our serial, headless QEMU.
    private func runtimeEnvironment(_ paths: SDKPaths) -> [String: String] {
        var environment = ProcessInfo.processInfo.environment
        environment["ANDROID_SDK_ROOT"] = paths.root.path
        environment["ANDROID_SERIAL"] = "emulator-5554"
        environment["LIXIANG_HEADLESS"] = "1"
        environment["PATH"] = "\(paths.root.appendingPathComponent("platform-tools").path):\(environment["PATH"] ?? "/usr/bin:/bin")"
        return environment
    }

    private func requireSDK() throws -> SDKPaths {
        guard let sdkPaths else { throw EmulatorControlError.missingSDK }
        return sdkPaths
    }

    private static let systemImagePath = "system-images/android-30/android-automotive-lixiang/arm64-v8a/system.img"

    private func requireSystemImage(_ paths: SDKPaths) throws {
        let image = paths.root.appendingPathComponent(Self.systemImagePath)
        guard FileManager.default.fileExists(atPath: image.path) else {
            throw EmulatorControlError.missingImage
        }
    }

    private func installAVDIfNeeded() throws {
        let home = FileManager.default.homeDirectoryForCurrentUser
        let avdRoot = home.appendingPathComponent(".android/avd")
        let destination = avdRoot.appendingPathComponent("lixiang-a11.avd")
        let source = runtimeRoot.appendingPathComponent("avd/lixiang-a11.avd")
        let manager = FileManager.default

        if !manager.fileExists(atPath: destination.appendingPathComponent("config.ini").path) {
            try manager.createDirectory(at: avdRoot, withIntermediateDirectories: true)
            try manager.copyItem(at: source, to: destination)
        }

        let ini = avdRoot.appendingPathComponent("lixiang-a11.ini")
        if !manager.fileExists(atPath: ini.path) {
            let value = """
            avd.ini.encoding=UTF-8
            path=\(destination.path)
            path.rel=avd/lixiang-a11.avd
            target=android-30
            """
            try value.write(to: ini, atomically: true, encoding: .utf8)
        }
    }

    private var runtimeRoot: URL {
        if let bundled = Bundle.main.resourceURL?.appendingPathComponent("runtime"),
           FileManager.default.fileExists(atPath: bundled.path) {
            return bundled
        }
        return Self.sourceAppRoot.appendingPathComponent("Runtime")
    }

    private func screenScript() throws -> URL {
        let bundled = runtimeRoot.appendingPathComponent("tools/screen.sh")
        if FileManager.default.fileExists(atPath: bundled.path) { return bundled }
        let source = Self.sourceAppRoot
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .appendingPathComponent("tools/screen.sh")
        guard FileManager.default.fileExists(atPath: source.path) else {
            throw EmulatorControlError.missingRuntime
        }
        return source
    }

    /// Package root for runs from the source tree (debug/harness builds only).
    /// Release builds never embed local paths: they always ship the bundled runtime,
    /// so the fallback points inside the bundle and simply fails the existence checks.
    private static var sourceAppRoot: URL {
#if DEBUG || HARNESS
        return URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()
            .deletingLastPathComponent()
            .deletingLastPathComponent()
#else
        return Bundle.main.bundleURL
#endif
    }

    private static func concise(_ output: String, lastLineOnly: Bool = false) -> String {
        let plain = output.replacingOccurrences(of: "\u{001B}\\[[0-9;]*m", with: "", options: .regularExpression)
        let lines = plain.split(whereSeparator: \.isNewline).suffix(lastLineOnly ? 1 : 8)
        return lines.joined(separator: "\n")
    }
}

private enum EmulatorControlError: LocalizedError {
    case missingSDK
    case missingImage
    case missingRuntime
    case commandFailed(String)

    var errorDescription: String? {
        switch self {
        case .missingSDK:
            return "Android SDK не найден. Установите Android Studio или укажите ANDROID_SDK_ROOT."
        case .missingImage:
            return "Совместимый системный образ не найден. Установите его отдельно — см. README проекта."
        case .missingRuntime:
            return "В приложении отсутствуют файлы запуска эмулятора."
        case let .commandFailed(message):
            return message.isEmpty ? "Команда запуска завершилась с ошибкой." : message
        }
    }
}

struct CommandResult {
    let status: Int32
    let output: String
}

enum CommandRunner {
    static func run(_ executable: String, _ arguments: [String], environment: [String: String]? = nil) async -> CommandResult {
        await Task.detached(priority: .userInitiated) {
            let process = Process()
            let pipe = Pipe()
            process.executableURL = URL(fileURLWithPath: executable)
            process.arguments = arguments
            process.environment = environment
            process.standardOutput = pipe
            process.standardError = pipe
            do {
                try process.run()
                let data = pipe.fileHandleForReading.readDataToEndOfFile()
                process.waitUntilExit()
                return CommandResult(status: process.terminationStatus, output: String(decoding: data, as: UTF8.self))
            } catch {
                return CommandResult(status: -1, output: error.localizedDescription)
            }
        }.value
    }
}
