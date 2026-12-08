import AppKit
import Foundation

struct TopRect {
    let x: CGFloat
    let y: CGFloat
    let width: CGFloat
    let height: CGFloat

    var description: String {
        "\(Int(x)),\(Int(y)),\(Int(width)),\(Int(height))"
    }
}

struct Options {
    var adb = ""
    var serial = "emulator-5554"
    var log = ""
    var showHUD = false
    var dryRun = false
}

func parseOptions() -> Options? {
    var options = Options()
    var index = 1
    let arguments = CommandLine.arguments

    while index < arguments.count {
        switch arguments[index] {
        case "--serial":
            index += 1
            guard index < arguments.count else { return nil }
            options.serial = arguments[index]
        case "--adb":
            index += 1
            guard index < arguments.count else { return nil }
            options.adb = arguments[index]
        case "--log":
            index += 1
            guard index < arguments.count else { return nil }
            options.log = arguments[index]
        case "--hud":
            options.showHUD = true
        case "--dry-run":
            options.dryRun = true
        default:
            return nil
        }
        index += 1
    }

    if !options.dryRun && options.adb.isEmpty {
        return nil
    }
    return options
}

final class Logger {
    private let handle: FileHandle?
    private let queue = DispatchQueue(label: "lixiang.cockpit.log")

    init(path: String) {
        guard !path.isEmpty else {
            handle = nil
            return
        }
        FileManager.default.createFile(atPath: path, contents: nil)
        handle = FileHandle(forWritingAtPath: path)
    }

    func write(_ message: String) {
        guard let handle, let data = "\(Date()): \(message)\n".data(using: .utf8) else { return }
        queue.async {
            handle.write(data)
        }
    }
}

final class DisplayView: NSView {
    private let adb: String
    private let serial: String
    private let displayID: Int
    private let nativeSize: NSSize
    private let refreshDelay: TimeInterval
    private let logger: Logger
    private let captureQueue: DispatchQueue
    private let inputQueue: DispatchQueue
    private var currentImage: NSImage?
    private var stopped = false
    private var dragStart: NSPoint?
    private var dragStartTime = Date()

    init(
        frame: NSRect,
        adb: String,
        serial: String,
        displayID: Int,
        nativeSize: NSSize,
        refreshDelay: TimeInterval,
        logger: Logger
    ) {
        self.adb = adb
        self.serial = serial
        self.displayID = displayID
        self.nativeSize = nativeSize
        self.refreshDelay = refreshDelay
        self.logger = logger
        captureQueue = DispatchQueue(label: "lixiang.cockpit.capture.\(displayID)", qos: .userInteractive)
        inputQueue = DispatchQueue(label: "lixiang.cockpit.input.\(displayID)", qos: .userInitiated)
        super.init(frame: frame)
        wantsLayer = true
        layer?.backgroundColor = NSColor.black.cgColor
        layer?.cornerRadius = displayID == 2 ? 8 : 12
        layer?.masksToBounds = true
    }

    required init?(coder: NSCoder) {
        nil
    }

    override var acceptsFirstResponder: Bool { true }

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        if window != nil && currentImage == nil {
            startCaptureLoop()
        }
    }

    override func draw(_ dirtyRect: NSRect) {
        NSColor.black.setFill()
        NSBezierPath(rect: bounds).fill()
        guard let currentImage else {
            let label = displayID == 2 ? "HUD" : "Подключение к экрану…"
            let paragraph = NSMutableParagraphStyle()
            paragraph.alignment = .center
            let attributes: [NSAttributedString.Key: Any] = [
                .font: NSFont.systemFont(ofSize: displayID == 2 ? 14 : 18, weight: .medium),
                .foregroundColor: NSColor(calibratedWhite: 0.68, alpha: 1),
                .paragraphStyle: paragraph
            ]
            NSString(string: label).draw(
                in: NSRect(x: 0, y: bounds.midY - 12, width: bounds.width, height: 24),
                withAttributes: attributes
            )
            return
        }
        currentImage.draw(
            in: bounds,
            from: NSRect(origin: .zero, size: currentImage.size),
            operation: .copy,
            fraction: 1,
            respectFlipped: false,
            hints: [.interpolation: NSImageInterpolation.high]
        )
    }

    private func startCaptureLoop() {
        captureQueue.async { [weak self] in
            guard let self else { return }
            while !self.stopped {
                self.captureFrame()
                if !self.stopped {
                    Thread.sleep(forTimeInterval: self.refreshDelay)
                }
            }
        }
    }

    private func captureFrame() {
        let process = Process()
        let pipe = Pipe()
        process.executableURL = URL(fileURLWithPath: adb)
        process.arguments = ["-s", serial, "exec-out", "screencap", "-d", "\(displayID)", "-p"]
        process.standardOutput = pipe
        process.standardError = FileHandle.nullDevice

        do {
            try process.run()
            let data = pipe.fileHandleForReading.readDataToEndOfFile()
            process.waitUntilExit()
            if process.terminationStatus == 0, let image = NSImage(data: data) {
                DispatchQueue.main.async { [weak self] in
                    guard let self else { return }
                    self.currentImage = image
                    self.needsDisplay = true
                }
            } else {
                logger.write("display \(displayID): screencap failed (\(process.terminationStatus))")
            }
        } catch {
            logger.write("display \(displayID): \(error)")
        }

    }

    private func androidPoint(from event: NSEvent) -> NSPoint {
        let local = convert(event.locationInWindow, from: nil)
        let x = max(0, min(nativeSize.width - 1, local.x / bounds.width * nativeSize.width))
        let y = max(0, min(nativeSize.height - 1, (bounds.height - local.y) / bounds.height * nativeSize.height))
        return NSPoint(x: x, y: y)
    }

    private func runInput(_ arguments: [String]) {
        inputQueue.async { [adb, serial, displayID, logger] in
            let process = Process()
            process.executableURL = URL(fileURLWithPath: adb)
            process.arguments = ["-s", serial, "shell", "input", "-d", "\(displayID)"] + arguments
            process.standardOutput = FileHandle.nullDevice
            process.standardError = FileHandle.nullDevice
            do {
                try process.run()
                process.waitUntilExit()
                if process.terminationStatus != 0 {
                    logger.write("display \(displayID): input failed (\(process.terminationStatus))")
                }
            } catch {
                logger.write("display \(displayID): input error: \(error)")
            }
        }
    }

    override func mouseDown(with event: NSEvent) {
        window?.makeFirstResponder(self)
        dragStart = androidPoint(from: event)
        dragStartTime = Date()
    }

    override func mouseUp(with event: NSEvent) {
        guard let start = dragStart else { return }
        dragStart = nil
        let end = androidPoint(from: event)
        let distance = hypot(end.x - start.x, end.y - start.y)
        if distance < 12 {
            runInput(["tap", "\(Int(start.x))", "\(Int(start.y))"])
        } else {
            let duration = max(100, min(1500, Int(Date().timeIntervalSince(dragStartTime) * 1000)))
            runInput([
                "swipe", "\(Int(start.x))", "\(Int(start.y))",
                "\(Int(end.x))", "\(Int(end.y))", "\(duration)"
            ])
        }
    }

    override func rightMouseDown(with event: NSEvent) {
        runInput(["keyevent", "KEYCODE_BACK"])
    }

    override func keyDown(with event: NSEvent) {
        if event.keyCode == 53 {
            NSApp.terminate(nil)
            return
        }
        let key: String?
        switch event.keyCode {
        case 36: key = "KEYCODE_ENTER"
        case 51: key = "KEYCODE_DEL"
        case 123: key = "KEYCODE_DPAD_LEFT"
        case 124: key = "KEYCODE_DPAD_RIGHT"
        case 125: key = "KEYCODE_DPAD_DOWN"
        case 126: key = "KEYCODE_DPAD_UP"
        default: key = nil
        }
        if let key {
            runInput(["keyevent", key])
        } else {
            super.keyDown(with: event)
        }
    }

    deinit {
        stopped = true
    }
}

final class BezelView: NSView {
    private let compact: Bool

    init(frame frameRect: NSRect, compact: Bool) {
        self.compact = compact
        super.init(frame: frameRect)
        wantsLayer = true
    }

    required init?(coder: NSCoder) {
        nil
    }

    override var mouseDownCanMoveWindow: Bool { true }

    override func draw(_ dirtyRect: NSRect) {
        let radius: CGFloat = compact ? 14 : 22
        let body = NSBezierPath(
            roundedRect: bounds.insetBy(dx: 0.75, dy: 0.75),
            xRadius: radius,
            yRadius: radius
        )
        NSGradient(
            starting: NSColor(calibratedRed: 0.13, green: 0.14, blue: 0.15, alpha: 1),
            ending: NSColor(calibratedRed: 0.018, green: 0.021, blue: 0.024, alpha: 1)
        )?.draw(in: body, angle: -90)

        NSColor(calibratedWhite: 0.34, alpha: 0.75).setStroke()
        body.lineWidth = 1.2
        body.stroke()

        let highlight = NSBezierPath()
        highlight.move(to: NSPoint(x: radius, y: bounds.height - 2))
        highlight.line(to: NSPoint(x: bounds.width - radius, y: bounds.height - 2))
        NSColor(calibratedWhite: 0.55, alpha: 0.22).setStroke()
        highlight.lineWidth = 1
        highlight.stroke()
    }
}

func appKitRect(from rect: TopRect, on screen: NSScreen) -> NSRect {
    NSRect(
        x: rect.x,
        y: screen.frame.maxY - rect.y - rect.height,
        width: rect.width,
        height: rect.height
    )
}

func makeWindow(rect: TopRect, screen: NSScreen, compact: Bool) -> NSWindow {
    let window = NSWindow(
        contentRect: appKitRect(from: rect, on: screen),
        styleMask: [.borderless],
        backing: .buffered,
        defer: false,
        screen: screen
    )
    window.isOpaque = false
    window.backgroundColor = .clear
    window.hasShadow = true
    window.level = .floating
    window.isMovableByWindowBackground = true
    window.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
    window.contentView = BezelView(frame: NSRect(origin: .zero, size: window.frame.size), compact: compact)
    return window
}

func installMainMenu() {
    let menu = NSMenu()
    let appItem = NSMenuItem()
    menu.addItem(appItem)
    let appMenu = NSMenu()
    appMenu.addItem(withTitle: "Закрыть Lixiang Cockpit", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
    appItem.submenu = appMenu
    NSApp.mainMenu = menu
}

guard let options = parseOptions() else {
    fputs("Usage: LixiangCockpit --adb PATH [--serial SERIAL] [--log PATH] [--hud] [--dry-run]\n", stderr)
    exit(2)
}

guard let screen = NSScreen.main ?? NSScreen.screens.first else {
    fputs("No macOS display is available.\n", stderr)
    exit(1)
}

let visible = screen.visibleFrame
let visibleTop = screen.frame.maxY - visible.maxY
let margin: CGFloat = 28
let bezel: CGFloat = 14
let divider: CGFloat = 12
let hudBezel: CGFloat = 10
let verticalGap: CGFloat = options.showHUD ? 18 : 0

let hudInnerWidth = floor(min(620, max(360, visible.width * 0.22)))
let hudInnerHeight = floor(hudInnerWidth * 320 / 800)
let hudFrameHeight = options.showHUD ? hudInnerHeight + hudBezel * 2 : 0
let reservedHeight = hudFrameHeight + verticalGap

let widthLimit = (visible.width - margin * 2 - bezel * 2 - divider) / 2
let heightLimit = (visible.height - margin * 2 - reservedHeight - bezel * 2) * 16 / 9
let displayWidth = floor(max(320, min(widthLimit, heightLimit)))
let displayHeight = floor(displayWidth * 9 / 16)
let cockpitWidth = displayWidth * 2 + bezel * 2 + divider
let cockpitHeight = displayHeight + bezel * 2
let groupHeight = cockpitHeight + reservedHeight
let groupTop = visibleTop + max(margin, floor((visible.height - groupHeight) / 2))
let cockpitX = floor(visible.minX + (visible.width - cockpitWidth) / 2)
let cockpitTop = groupTop + reservedHeight

let cockpitFrame = TopRect(x: cockpitX, y: cockpitTop, width: cockpitWidth, height: cockpitHeight)
let driver = TopRect(x: cockpitX + bezel, y: cockpitTop + bezel, width: displayWidth, height: displayHeight)
let passenger = TopRect(
    x: driver.x + displayWidth + divider,
    y: driver.y,
    width: displayWidth,
    height: displayHeight
)

var hudFrame: TopRect?
var hud: TopRect?
if options.showHUD {
    let frameWidth = hudInnerWidth + hudBezel * 2
    let frameX = floor(visible.minX + (visible.width - frameWidth) / 2)
    hudFrame = TopRect(x: frameX, y: groupTop, width: frameWidth, height: hudFrameHeight)
    hud = TopRect(x: frameX + hudBezel, y: groupTop + hudBezel, width: hudInnerWidth, height: hudInnerHeight)
}

if options.dryRun {
    print("cockpit=\(cockpitFrame.description)")
    print("driver=\(driver.description)")
    print("passenger=\(passenger.description)")
    if let hudFrame, let hud {
        print("hud-frame=\(hudFrame.description)")
        print("hud=\(hud.description)")
    }
    exit(0)
}

let app = NSApplication.shared
app.setActivationPolicy(.regular)
installMainMenu()
app.finishLaunching()

let logger = Logger(path: options.log)
let cockpitWindow = makeWindow(rect: cockpitFrame, screen: screen, compact: false)
guard let cockpitContent = cockpitWindow.contentView else { exit(1) }
let driverView = DisplayView(
    frame: NSRect(x: bezel, y: bezel, width: displayWidth, height: displayHeight),
    adb: options.adb,
    serial: options.serial,
    displayID: 0,
    nativeSize: NSSize(width: 2880, height: 1620),
    refreshDelay: 0.18,
    logger: logger
)
let passengerView = DisplayView(
    frame: NSRect(x: bezel + displayWidth + divider, y: bezel, width: displayWidth, height: displayHeight),
    adb: options.adb,
    serial: options.serial,
    displayID: 1,
    nativeSize: NSSize(width: 2880, height: 1620),
    refreshDelay: 0.18,
    logger: logger
)
cockpitContent.addSubview(driverView)
cockpitContent.addSubview(passengerView)

var windows = [cockpitWindow]
if let hudFrame {
    let hudWindow = makeWindow(rect: hudFrame, screen: screen, compact: true)
    if let hudContent = hudWindow.contentView {
        let hudView = DisplayView(
            frame: NSRect(x: hudBezel, y: hudBezel, width: hudInnerWidth, height: hudInnerHeight),
            adb: options.adb,
            serial: options.serial,
            displayID: 2,
            nativeSize: NSSize(width: 800, height: 320),
            refreshDelay: 0.35,
            logger: logger
        )
        hudContent.addSubview(hudView)
    }
    windows.append(hudWindow)
}

windows.forEach { $0.orderFrontRegardless() }
cockpitWindow.makeKeyAndOrderFront(nil)
NSRunningApplication.current.activate(options: [.activateAllWindows])

withExtendedLifetime(windows) {
    app.run()
}
