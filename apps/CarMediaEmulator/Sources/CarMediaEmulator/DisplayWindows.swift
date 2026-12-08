import AppKit
import DisplayPipeline
import Foundation

enum EmulatorScreen: Int, CaseIterable, Identifiable, Hashable {
    case driver = 0
    case passenger = 1
    case hud = 2

    var id: Int { rawValue }

    var title: String {
        switch self {
        case .driver: return "Основной экран"
        case .passenger: return "Пассажирский экран"
        case .hud: return "HUD"
        }
    }

    var subtitle: String {
        switch self {
        case .driver: return "2880 × 1620 · пользователь 0"
        case .passenger: return "2880 × 1620 · профиль 21473"
        case .hud: return "800 × 320 · проекционный дисплей"
        }
    }

    var symbol: String {
        switch self {
        case .driver: return "rectangle.inset.filled"
        case .passenger: return "rectangle.on.rectangle"
        case .hud: return "speedometer"
        }
    }

    var pixelSize: NSSize {
        switch self {
        case .driver, .passenger: return NSSize(width: 2880, height: 1620)
        case .hud: return NSSize(width: 800, height: 320)
        }
    }

    var defaultWindowSize: NSSize {
        switch self {
        case .driver, .passenger: return NSSize(width: 1160, height: 675)
        case .hud: return NSSize(width: 900, height: 390)
        }
    }
}

@MainActor
final class DisplayWindowManager: ObservableObject {
    @Published private(set) var openScreens = Set<EmulatorScreen>()
    private var controllers: [EmulatorScreen: DisplayWindowController] = [:]
    private let previewMode: Bool
    private let serial = "emulator-5554"
    private lazy var backend = DisplayBackend(serial: serial)
    private var hidesCarModel = false

    init(previewOpenScreens: Set<EmulatorScreen> = [], previewMode: Bool = false) {
        openScreens = previewOpenScreens
        self.previewMode = previewMode
    }

    func isOpen(_ screen: EmulatorScreen) -> Bool {
        openScreens.contains(screen)
    }

    func open(_ screen: EmulatorScreen, adb: URL) {
        if previewMode {
            openScreens.insert(screen)
            return
        }
        if let existing = controllers[screen] {
            if screen == .driver {
                existing.setHidesCarModel(hidesCarModel)
            }
            existing.show()
            return
        }

        let controller = DisplayWindowController(screen: screen, backend: backend, adb: adb) { [weak self] closed in
            self?.controllers[closed] = nil
            self?.openScreens.remove(closed)
        }
        if screen == .driver {
            controller.setHidesCarModel(hidesCarModel)
        }
        controllers[screen] = controller
        openScreens.insert(screen)
        controller.show()
    }

    func setHidesCarModel(_ hides: Bool) {
        hidesCarModel = hides
        controllers[.driver]?.setHidesCarModel(hides)
    }

    func close(_ screen: EmulatorScreen) {
        if previewMode {
            openScreens.remove(screen)
            return
        }
        controllers[screen]?.close()
    }

    func closeAll() {
        let windows = Array(controllers.values)
        windows.forEach { $0.close() }
        controllers.removeAll()
        openScreens.removeAll()
        if !previewMode { backend.disconnect() }
    }
}

/// Owns one display window: its native surface, frame session, input router and their
/// lifecycle. It coordinates the pipeline components but never implements transport itself.
/// Window content: the mirrored surface on the left, the quick actions rail on the right.
private final class DisplayContainerView: NSView {
    var onLayout: (() -> Void)?

    override func layout() {
        super.layout()
        onLayout?()
    }
}

@MainActor
private final class DisplayWindowController: NSObject, NSWindowDelegate {
    private let screen: EmulatorScreen
    private let backend: DisplayBackend
    /// Managed ADB, used only for full-resolution screenshots from the quick actions rail.
    private let adb: URL
    private let window: NSWindow
    private let surface: DisplaySurfaceView
    /// Quick actions live in the window chrome on the right, not on top of the frame.
    private let rail = QuickActionsRail()
    private let container = DisplayContainerView()
    /// Aspect ratio of the mirrored part of the window, rail excluded.
    private let mirrorAspect: CGFloat
    private let didClose: (EmulatorScreen) -> Void

    private var session: DisplayFrameSession?
    private var touchSink: GRPCTouchSink?
    private var router: TouchInputRouter?
    private var connectTask: Task<Void, Never>?
    private var diagnosticsTimer: Timer?
    private var connection: EmulatorConnection?
    private var watchdogTimer: Timer?
    private var recovering = false
    private var lastReceivedCount = 0
    private var stalledSeconds = 0
    /// Rebuild the connection if the frame stream delivers nothing at all for this many seconds
    /// while streaming. Keyed off received (not presented) frames: a static or slow screen still
    /// receives frames, so it never trips this — only a genuine stream stall does.
    private static let frameStallSeconds = 3
    private var notified = false
    private var active = false
    private var paused = false
    private var openedAt: TimeInterval = 0
    private var firstFrameLogged = false

    /// The emulator scales every display's screenshot into the main display's aspect ratio.
    private let transportAspect: CGFloat = 2880.0 / 1620.0
    /// Headless measurement: keep streaming even when the window reports non-visible.
    private let ignoreVisibilityPause = ProcessInfo.processInfo.environment["CARMEDIA_DISPLAY_NO_PAUSE"] == "1"

    init(screen: EmulatorScreen, backend: DisplayBackend, adb: URL, didClose: @escaping (EmulatorScreen) -> Void) {
        self.screen = screen
        self.backend = backend
        self.adb = adb
        self.didClose = didClose
        surface = DisplaySurfaceView(screen: screen)

        let initial = screen.defaultWindowSize
        mirrorAspect = initial.width / initial.height
        window = NSWindow(
            contentRect: NSRect(origin: .zero, size: NSSize(width: initial.width + QuickActionsRail.width,
                                                            height: initial.height)),
            styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView],
            backing: .buffered,
            defer: false
        )
        super.init()

        window.delegate = self
        window.isReleasedWhenClosed = false
        window.title = "Lixiang · \(screen.title)"
        window.titlebarAppearsTransparent = true
        window.titleVisibility = .visible
        window.backgroundColor = NSColor(calibratedWhite: 0.055, alpha: 1)
        window.isMovableByWindowBackground = false
        container.onLayout = { [weak self] in self?.layoutContainer() }
        container.addSubview(surface)
        container.addSubview(rail)
        window.contentView = container
        // The minimum height follows the mirrored aspect: AppKit clamps to contentMinSize after
        // windowWillResize returns, so a hand-picked height would fight the ratio at the low end.
        let minimumMirrorWidth: CGFloat = screen == .hud ? 520 : 640
        window.contentMinSize = NSSize(width: minimumMirrorWidth + QuickActionsRail.width,
                                       height: (minimumMirrorWidth / mirrorAspect).rounded())
        // The aspect ratio is held in windowWillResize: the rail takes a fixed width, which
        // contentAspectRatio cannot express.
        window.collectionBehavior = [.fullScreenPrimary]
        // Suffix bumped with the rail: frames saved by earlier builds are 54 pt too narrow, and a
        // restored frame is applied directly, without going through windowWillResize.
        window.setFrameAutosaveName("CarMediaEmulator.\(screen.rawValue).rail")

        surface.onGeometryChange = { [weak self] geometry in
            self?.updateFrameSize(for: geometry)
        }
        surface.onBack = { [weak self] in
            self?.sendBack()
        }

        rail.setActions([
            .init(symbol: "camera", title: "Снимок экрана") { [weak self] in
                self?.captureScreenshot()
            },
            .init(symbol: "chevron.backward", title: "Назад") { [weak self] in
                self?.sendBack()
            },
            .init(symbol: "arrow.clockwise", title: "Переподключить поток") { [weak self] in
                self?.reconnectFromQuickActions()
            },
        ])
    }

    /// Mirrored surface on the left, fixed-width rail on the right.
    private func layoutContainer() {
        let bounds = container.bounds
        let railWidth = min(QuickActionsRail.width, bounds.width)
        surface.frame = NSRect(x: 0, y: 0, width: bounds.width - railWidth, height: bounds.height)
        rail.frame = NSRect(x: bounds.width - railWidth, y: 0, width: railWidth, height: bounds.height)
        rail.topInset = screen == .hud ? 36 : 34
    }

    /// Keeps the mirrored part at the display's aspect ratio while the rail keeps its fixed width.
    /// Zoom and full-screen ask for the whole visible frame, so the height is clamped to the screen
    /// and the width follows from it; otherwise zoom would make the window taller than the display.
    func windowWillResize(_ sender: NSWindow, to frameSize: NSSize) -> NSSize {
        var width = frameSize.width
        var height = (max(1, width - QuickActionsRail.width) / mirrorAspect).rounded()
        let limit = (sender.screen ?? NSScreen.main)?.visibleFrame.height ?? height
        if height > limit {
            height = limit.rounded(.down)
            width = (height * mirrorAspect).rounded() + QuickActionsRail.width
        }
        return NSSize(width: width, height: height)
    }

    /// Action feedback goes into the window subtitle: the rail is far too narrow for text.
    private var subtitleWorkItem: DispatchWorkItem?

    private func showToast(_ text: String, seconds: TimeInterval = 2.6) {
        window.subtitle = text
        subtitleWorkItem?.cancel()
        let work = DispatchWorkItem { [weak self] in self?.window.subtitle = "" }
        subtitleWorkItem = work
        DispatchQueue.main.asyncAfter(deadline: .now() + seconds, execute: work)
    }

    // MARK: Quick actions

    /// Screenshot of this display. Prefers a full-resolution ADB screencap; if the managed SDK
    /// is unavailable it falls back to the frame currently on screen, which is sized to the
    /// window rather than the display.
    private func captureScreenshot() {
        showToast("Снимаю экран…", seconds: 12)
        let display = screen.rawValue
        Task { @MainActor [weak self] in
            let result = await BoundedProcess.run(
                adb.path,
                ["-s", "emulator-5554", "exec-out", "screencap", "-d", String(display), "-p"],
                timeout: 20,
                maxOutputBytes: 64 * 1024 * 1024
            )
            guard let self else { return }
            // adb merges stderr into the stream, so a daemon banner can precede the image;
            // start the file at the PNG signature instead of assuming offset zero.
            if result.status == 0, let start = result.output.firstRange(of: Self.pngSignature)?.lowerBound {
                self.saveScreenshot(result.output[start...], downscaled: false)
            } else {
                // Screencap can fail while the guest is restarting; the presented frame still works.
                self.saveScreenshot(self.surface.lastFramePNG(), downscaled: true)
            }
        }
    }

    private static let pngSignature = Data([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A])

    private func saveScreenshot(_ data: Data?, downscaled: Bool) {
        guard let data, !data.isEmpty else {
            showToast("Не удалось снять экран")
            return
        }
        let stamp = Self.screenshotDateFormatter.string(from: Date())
        let name = "CarMedia \(screen.title) \(stamp).png"
        let desktop = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Desktop")
        let target = desktop.appendingPathComponent(name)
        do {
            try data.write(to: target)
        } catch {
            showToast("Не удалось сохранить снимок")
            return
        }
        if let image = NSImage(data: data) {
            NSPasteboard.general.clearContents()
            NSPasteboard.general.writeObjects([image])
        }
        showToast(
            downscaled ? "Снимок на рабочем столе · в размере окна" : "Снимок на рабочем столе · скопирован"
        )
    }

    private static let screenshotDateFormatter: DateFormatter = {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "ru_RU")
        formatter.dateFormat = "yyyy-MM-dd 'в' HH.mm.ss"
        return formatter
    }()

    private func reconnectFromQuickActions() {
        showToast("Переподключаю поток…")
        recoverStalledConnection()
    }

    func show() {
        if !window.isVisible {
            positionIfNeeded()
        }
        surface.setStatus("Подключаемся к экрану…", stale: false)
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        active = true
        paused = false
        openedAt = MonotonicClock.now()
        firstFrameLogged = false
        startConnectIfNeeded()
    }

    func setHidesCarModel(_ hides: Bool) {
        surface.setHidesCar(hides)
    }

    func close() {
        active = false
        teardownPipeline()
        if window.isVisible {
            window.performClose(nil)
        } else {
            notifyClosed()
        }
    }

    // MARK: Pipeline
    //
    // Recovery ownership: DisplayFrameSession retries its own screenshot stream with backoff on
    // the shared gRPC channel, which auto-reconnects transient drops. The controller never closes
    // the shared connection on a single display's error, so one display can never take down the
    // others. Only a full initial-connect failure is retried here, since no session exists yet.

    /// Builds the pipeline once. Idempotent: does nothing while a session exists or a connect is
    /// already in flight.
    private func startConnectIfNeeded() {
        guard active, session == nil, connectTask == nil else { return }
        let backend = self.backend
        let display = screen.rawValue
        let transport = FrameTransportKind.grpc
        let initialSize = currentFrameSize()

        connectTask = Task { @MainActor [weak self] in
            do {
                let connection = try await backend.connection()
                let inputConnection = try await backend.inputConnection()
                try Task.checkCancellation()
                guard let self, self.active else { return }

                let source = GRPCFrameSource(connection: connection)
                // Input rides its own connection so a saturated frame stream can never starve touches.
                let sink = GRPCTouchSink(connection: inputConnection)
                let router = TouchInputRouter(display: display, sink: sink)
                let session = DisplayFrameSession(
                    display: display, source: source, transport: transport,
                    width: initialSize.width, height: initialSize.height
                )
                session.onFrame { [weak self] in
                    Task { @MainActor in self?.presentNextFrame() }
                }
                session.onStateChange { [weak self] state in
                    Task { @MainActor in self?.handleState(state) }
                }

                self.session = session
                self.touchSink = sink
                self.connection = connection
                self.router = router
                self.surface.router = router
                self.connectTask = nil
                if !self.paused { session.start() }
                self.startWatchdog()
                self.startDiagnosticsIfRequested()
            } catch is CancellationError {
                return
            } catch {
                guard let self, self.active else { return }
                self.connectTask = nil
                self.surface.setStatus("Нет связи с эмулятором…", stale: true)
                self.scheduleConnectRetry()
            }
        }
    }

    /// Fully releases this display's pipeline. The shared connection is untouched.
    private func teardownPipeline() {
        connectTask?.cancel()
        connectTask = nil
        diagnosticsTimer?.invalidate()
        diagnosticsTimer = nil
        watchdogTimer?.invalidate()
        watchdogTimer = nil
        router?.stop()
        touchSink?.closeStream()
        session?.stop()
        surface.router = nil
        router = nil
        touchSink = nil
        session = nil
        connection = nil
    }

    // MARK: Stall recovery
    //
    // The session retries its own screenshot stream on error, but only on the SAME connection. If a
    // connection wedges without the stream erroring, a fresh connection is needed, so this watchdog
    // rebuilds it when no frames arrive at all for a few seconds.

    private func startWatchdog() {
        watchdogTimer?.invalidate()
        lastReceivedCount = session?.framesReceived ?? 0
        stalledSeconds = 0
        watchdogTimer = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] _ in
            self?.checkFrameStall()
        }
    }

    private func checkFrameStall() {
        guard active, !paused, !recovering, let session else { return }
        let received = session.framesReceived
        if received != lastReceivedCount {
            lastReceivedCount = received
            stalledSeconds = 0
            return
        }
        stalledSeconds += 1
        if stalledSeconds >= Self.frameStallSeconds { recoverStalledConnection() }
    }

    /// Rebuilds the connection after a frame-stream stall: drops the wedged connection so the
    /// backend dials a fresh one (with a fresh HTTP/2 flow-control window) and reconnects.
    private func recoverStalledConnection() {
        guard active, !recovering else { return }
        recovering = true
        let stalled = connection
        teardownPipeline()
        if let stalled { backend.invalidate(stalled) }
        surface.setStatus("Восстанавливаем соединение…", stale: true)
        recovering = false
        startConnectIfNeeded()
    }

    /// Pulls the newest prepared frame and presents it, dropping any older pending frame.
    private func presentNextFrame() {
        guard let session, let first = session.mailbox.take() else { return }
        // Keep only the newest frame if several arrived while dispatching to the main thread.
        var newest = first
        while let later = session.mailbox.take() {
            session.diagnostics.recordReplaced()
            newest = later
        }
        surface.present(newest)
        surface.setStatus("", stale: false)
        session.markPresented(newest)
        if !firstFrameLogged, ProcessInfo.processInfo.environment["CARMEDIA_DISPLAY_DIAGNOSTICS"] == "1" {
            firstFrameLogged = true
            NSLog("[display %d] first fresh frame %.0f ms after open", screen.rawValue, (MonotonicClock.now() - openedAt) * 1000)
        }
    }

    private func handleState(_ state: DisplaySessionState) {
        switch state {
        case .reconnecting:
            // The session retries on its own; only reflect it in the window if nothing is shown yet.
            if !surface.hasFrame {
                surface.setStatus("Восстанавливаем соединение…", stale: true)
            }
        case .streaming, .connecting, .idle, .stopped:
            break
        }
    }

    private func scheduleConnectRetry() {
        guard active, session == nil else { return }
        Task { @MainActor [weak self] in
            try? await Task.sleep(nanoseconds: 600_000_000)
            guard let self, self.active, self.session == nil else { return }
            self.startConnectIfNeeded()
        }
    }

    private func currentFrameSize() -> (width: Int, height: Int) {
        let scale = window.backingScaleFactor > 0 ? window.backingScaleFactor : 2
        return surface.geometry.transportFrameSize(backingScale: scale, transportAspect: transportAspect)
    }

    private func updateFrameSize(for geometry: DisplayGeometry) {
        let scale = window.backingScaleFactor > 0 ? window.backingScaleFactor : 2
        let size = geometry.transportFrameSize(backingScale: scale, transportAspect: transportAspect)
        session?.updateFrameSize(width: size.width, height: size.height)
    }

    private func sendBack() {
        guard let sink = touchSink else { return }
        let display = screen.rawValue
        Task { try? await sink.sendBack(display: display) }
    }

    // MARK: Diagnostics

    private func startDiagnosticsIfRequested() {
        guard ProcessInfo.processInfo.environment["CARMEDIA_DISPLAY_DIAGNOSTICS"] == "1" else { return }
        diagnosticsTimer = Timer.scheduledTimer(withTimeInterval: 2, repeats: true) { [weak self] _ in
            guard let self, let session = self.session else { return }
            let stats = session.diagnostics.statistics()
            // Never logs frame content or tokens: only aggregate timing.
            NSLog("[display %d] fps=%.1f received=%d skipped=%d presented=%d interval_p95=%.1fms age_p95=%.1fms recv→present_p95=%.1fms dropped=%d replaced=%d",
                  self.screen.rawValue, stats.uniqueFramesPerSecond, session.framesReceived, session.duplicatesSkipped, stats.framesPresented,
                  stats.presentIntervalP95 * 1000, stats.frameAgeP95 * 1000, stats.receiveToPresentP95 * 1000, stats.framesDropped, stats.framesReplacedInMailbox)
        }
    }

    // MARK: Window lifecycle

    func windowWillClose(_ notification: Notification) {
        active = false
        teardownPipeline()
        notifyClosed()
    }

    func windowDidMiniaturize(_ notification: Notification) {
        guard !ignoreVisibilityPause else { return }
        pause()
    }

    func windowDidDeminiaturize(_ notification: Notification) {
        resume()
    }

    func windowDidChangeOcclusionState(_ notification: Notification) {
        // Only ever RESUME here, never pause. macOS reports the window as occluded transiently
        // during interaction and window reordering even while it is on screen, and the matching
        // "visible" event may not follow — pausing there froze frames and input for good. Real
        // hiding is handled by miniaturize; a merely covered window keeps streaming.
        guard !ignoreVisibilityPause else { return }
        if window.occlusionState.contains(.visible), !window.isMiniaturized {
            resume()
        }
    }

    func windowDidResignKey(_ notification: Notification) {
        // Do not leave a contact pressed if focus is lost mid-gesture.
        router?.cancelGesture()
    }

    /// Pauses frame work for a hidden window while keeping the session and connection for a
    /// fast return. Never presents a stale frame as live: the paused session stops producing.
    private func pause() {
        guard active else { return }
        paused = true
        router?.cancelGesture()
        session?.stop()
    }

    private func resume() {
        guard active else { return }
        paused = false
        if let session {
            let size = currentFrameSize()
            session.updateFrameSize(width: size.width, height: size.height)
            session.start()
        } else {
            startConnectIfNeeded()
        }
    }

    private func notifyClosed() {
        guard !notified else { return }
        notified = true
        let closedScreen = screen
        let completion = didClose
        // Let AppKit finish the window-close transaction before the manager
        // releases this controller and its NSWindow.
        DispatchQueue.main.async {
            completion(closedScreen)
        }
    }

    private func positionIfNeeded() {
        guard window.frame.origin == .zero, let visible = NSScreen.main?.visibleFrame else {
            window.center()
            return
        }
        var frame = window.frame
        let margin: CGFloat = 34
        switch screen {
        case .driver:
            frame.origin = NSPoint(x: visible.minX + margin, y: visible.maxY - frame.height - margin)
        case .passenger:
            frame.origin = NSPoint(x: visible.maxX - frame.width - margin, y: visible.maxY - frame.height - 78)
        case .hud:
            frame.origin = NSPoint(x: visible.midX - frame.width / 2, y: visible.maxY - frame.height - margin)
        }
        window.setFrame(frame, display: false)
    }
}
