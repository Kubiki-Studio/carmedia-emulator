import AppKit
import DisplayPipeline
import QuartzCore

/// Native surface of one display window: a Lixiang-style bezel drawn by AppKit and a
/// Core Animation layer that composites emulator frames straight from IOSurfaces.
///
/// Pointer events are translated into display pixels and handed to the touch router;
/// nothing here talks to the transport directly.
final class DisplaySurfaceView: NSView {
    let screen: EmulatorScreen
    private let frameLayer = CALayer()
    private let dimLayer = CALayer()
    /// Прямоугольник поверх машинки на карточке водителя. Картинка нарисована
    /// внутри той же поверхности, что скорость и плеер, отдельного слоя у неё нет.
    private let carCover = CALayer()
    private var hidesCar = false
    private let statusLabel = NSTextField(labelWithString: "")
    private var status = ""
    private var showsStaleOverlay = false

    var router: TouchInputRouter?
    var onGeometryChange: ((DisplayGeometry) -> Void)?
    var onBack: (() -> Void)?


    private var bezel: CGFloat { screen == .hud ? 18 : 14 }
    private var topInset: CGFloat { screen == .hud ? 36 : 34 }
    private var cornerRadius: CGFloat { screen == .hud ? 10 : 7 }

    init(screen: EmulatorScreen) {
        self.screen = screen
        super.init(frame: .zero)
        wantsLayer = true
        // Redraw the bezel and title at each resize step; otherwise the cached layer (and the
        // drawn title) just stretches during a live resize and the label appears to slide away.
        layerContentsRedrawPolicy = .duringViewResize

        frameLayer.contentsGravity = .resize
        frameLayer.backgroundColor = NSColor.black.cgColor
        frameLayer.cornerRadius = cornerRadius
        frameLayer.masksToBounds = true
        frameLayer.minificationFilter = .linear
        frameLayer.magnificationFilter = .linear
        frameLayer.actions = ["contents": NSNull(), "bounds": NSNull(), "position": NSNull(), "frame": NSNull()]
        layer?.addSublayer(frameLayer)

        dimLayer.backgroundColor = NSColor(calibratedWhite: 0.045, alpha: 0.72).cgColor
        dimLayer.cornerRadius = cornerRadius
        dimLayer.isHidden = true
        dimLayer.actions = ["hidden": NSNull(), "bounds": NSNull(), "position": NSNull()]
        layer?.addSublayer(dimLayer)

        carCover.isHidden = true
        carCover.backgroundColor = NSColor(srgbRed: 236 / 255, green: 239 / 255, blue: 244 / 255, alpha: 1).cgColor
        carCover.actions = ["hidden": NSNull(), "bounds": NSNull(), "position": NSNull(), "backgroundColor": NSNull()]
        layer?.addSublayer(carCover)

        statusLabel.alignment = .center
        statusLabel.font = NSFont.systemFont(ofSize: 14, weight: .medium)
        statusLabel.textColor = NSColor(calibratedWhite: 0.78, alpha: 1)
        statusLabel.lineBreakMode = .byWordWrapping
        statusLabel.maximumNumberOfLines = 3
        statusLabel.isHidden = true
        addSubview(statusLabel)
    }

    required init?(coder: NSCoder) { nil }

    override var acceptsFirstResponder: Bool { true }
    override var isOpaque: Bool { true }

    var geometry: DisplayGeometry {
        DisplayGeometry(pixelSize: screen.pixelSize, bounds: bounds, bezel: bezel, topInset: topInset)
    }

    // MARK: Frames

    /// Shows `surface`; call on the main thread.
    func present(_ surface: FrameSurface) {
        // Core Animation only re-reads an IOSurface when the contents object changes.
        if let current = frameLayer.contents as AnyObject?, current === surface.surface {
            frameLayer.contents = nil
        }
        frameLayer.contents = surface.surface
        lastFrame = surface
        if hidesCar {
            carCover.backgroundColor = Self.cardColor(of: surface)
        }
    }

    func setHidesCar(_ hides: Bool) {
        hidesCar = hides && screen == .driver
        carCover.isHidden = !hidesCar
        layoutCarCover()
        if hidesCar, let frame = lastFrame {
            carCover.backgroundColor = Self.cardColor(of: frame)
        }
    }

    /// Most recently presented frame, used as a fallback source for screenshots when the
    /// managed ADB is unavailable. It is the streamed frame, so its size follows the window.
    private(set) var lastFrame: FrameSurface?

    /// PNG of the last presented frame, read straight out of its IOSurface.
    /// Lower resolution than an ADB screencap — the streamed frame is sized to the window —
    /// but it needs nothing outside this process.
    func lastFramePNG() -> Data? {
        guard let frame = lastFrame else { return nil }
        let surface = frame.surface
        try? surface.lock(options: .readOnly, seed: nil)
        defer { try? surface.unlock(options: .readOnly, seed: nil) }
        let base = surface.baseAddress
        // Frames reach us as BGRA; that is little-endian 32-bit with the alpha byte first.
        let context = CGContext(
            data: base,
            width: frame.width,
            height: frame.height,
            bitsPerComponent: 8,
            bytesPerRow: frame.bytesPerRow,
            space: CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGImageAlphaInfo.noneSkipFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue
        )
        guard let image = context?.makeImage() else { return nil }
        return NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:])
    }

    func setStatus(_ text: String, stale: Bool) {
        status = text
        showsStaleOverlay = stale
        statusLabel.stringValue = text
        statusLabel.isHidden = text.isEmpty
        dimLayer.isHidden = !stale
        layoutStatus()
    }

    var hasFrame: Bool { frameLayer.contents != nil }

    // MARK: Layout

    override func layout() {
        super.layout()
        let rect = geometry.contentRect
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        frameLayer.frame = rect
        dimLayer.frame = rect
        layoutCarCover()
        CATransaction.commit()
        layoutStatus()
        onGeometryChange?(geometry)
    }

    override func viewDidChangeBackingProperties() {
        super.viewDidChangeBackingProperties()
        frameLayer.contentsScale = window?.backingScaleFactor ?? 2
        onGeometryChange?(geometry)
    }

    private func layoutStatus() {
        let rect = geometry.contentRect
        let width = max(200, rect.width - 80)
        statusLabel.frame = NSRect(x: rect.midX - width / 2, y: rect.midY - 30, width: width, height: 60)
    }

    /// Машинка на карточке водителя, в долях кадра 2880×1620.
    /// Снизу обрезана по краю плеера, чтобы не закрасить его.
    private func layoutCarCover() {
        let rect = geometry.contentRect
        guard hidesCar, rect.width > 0, rect.height > 0 else { return }
        let box = CGRect(x: 0.135, y: 0.520, width: 0.070, height: 0.135)
        let height = box.height * rect.height
        carCover.frame = CGRect(
            x: rect.minX + box.minX * rect.width,
            y: rect.maxY - (box.minY + box.height) * rect.height,
            width: box.width * rect.width,
            height: height
        )
    }

    /// Цвет пустого поля карточки рядом с машинкой, чтобы плашка совпала с темой.
    private static func cardColor(of frame: FrameSurface) -> CGColor {
        let x = min(frame.width - 1, max(0, Int((0.10 * Double(frame.width)).rounded(.down))))
        let y = min(frame.height - 1, max(0, Int((0.31 * Double(frame.height)).rounded(.down))))
        frame.surface.lock(options: .readOnly, seed: nil)
        defer { frame.surface.unlock(options: .readOnly, seed: nil) }
        let pixel = frame.surface.baseAddress.advanced(by: y * frame.bytesPerRow + x * 4)
        let bytes = pixel.assumingMemoryBound(to: UInt8.self)
        return NSColor(srgbRed: CGFloat(bytes[2]) / 255,
                       green: CGFloat(bytes[1]) / 255,
                       blue: CGFloat(bytes[0]) / 255,
                       alpha: 1).cgColor
    }

    // MARK: Bezel

    override func draw(_ dirtyRect: NSRect) {
        NSColor(calibratedWhite: 0.045, alpha: 1).setFill()
        bounds.fill()
        let outer = bounds.insetBy(dx: bezel * 0.45, dy: bezel * 0.45)
        NSColor(calibratedWhite: 0.085, alpha: 1).setFill()
        NSBezierPath(roundedRect: outer, xRadius: 18, yRadius: 18).fill()

        let label = screen.title as NSString
        label.draw(
            at: NSPoint(x: bezel + 68, y: bounds.maxY - 25),
            withAttributes: [
                .font: NSFont.systemFont(ofSize: 12, weight: .semibold),
                .foregroundColor: NSColor(calibratedWhite: 0.78, alpha: 1),
            ]
        )
    }

    // MARK: Input

    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }

    override func mouseDown(with event: NSEvent) {
        let p = convert(event.locationInWindow, from: nil)
        // Clicks on the bezel/title frame (outside the emulator screen) drag the window; only the
        // screen area itself is treated as touch input. Without this the surface view swallows every
        // click and the window can't be moved by its frame.
        if !geometry.contains(p) {
            window?.performDrag(with: event)
            return
        }
        window?.makeFirstResponder(self)
        router?.pointerDown(at: p, geometry: geometry)
    }


    override func mouseDragged(with event: NSEvent) {
        router?.pointerMoved(to: convert(event.locationInWindow, from: nil), geometry: geometry)
    }

    override func mouseUp(with event: NSEvent) {
        router?.pointerUp(at: convert(event.locationInWindow, from: nil), geometry: geometry)
    }

    override func rightMouseDown(with event: NSEvent) {
        guard geometry.contains(convert(event.locationInWindow, from: nil)) else { return }
        onBack?()
    }

    override func keyDown(with event: NSEvent) {
        if event.keyCode == 53 {
            onBack?()
        } else {
            super.keyDown(with: event)
        }
    }
}
