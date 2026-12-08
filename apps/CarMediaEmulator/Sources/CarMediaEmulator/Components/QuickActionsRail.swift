import AppKit

/// Vertical strip of quick actions along the right edge of a display window.
///
/// It is part of the window chrome, not an overlay: the window is widened by `width` points
/// and the mirrored screen keeps the rest, so the rail never covers what is being mirrored.
/// That also keeps it out of the layer-backed surface, whose IOSurface compositing hides any
/// view placed above it.
@MainActor
final class QuickActionsRail: NSView {
    struct Action {
        let symbol: String
        let title: String
        let handler: () -> Void
    }

    /// Width of the strip, in points.
    static let width: CGFloat = 54

    private static let buttonSize = NSSize(width: 38, height: 34)
    private static let buttonSpacing: CGFloat = 6

    private let stack = NSStackView()
    /// Space kept free at the top so the buttons clear the window's title area.
    var topInset: CGFloat = 34 {
        didSet { needsLayout = true }
    }

    init() {
        super.init(frame: .zero)
        wantsLayer = true
        layer?.backgroundColor = NSColor(calibratedWhite: 0.045, alpha: 1).cgColor

        stack.orientation = .vertical
        stack.spacing = Self.buttonSpacing
        stack.alignment = .centerX
        addSubview(stack)
    }

    required init?(coder: NSCoder) { nil }

    func setActions(_ actions: [Action]) {
        for view in stack.arrangedSubviews {
            stack.removeArrangedSubview(view)
            view.removeFromSuperview()
        }
        for action in actions {
            stack.addArrangedSubview(makeButton(action))
        }
        needsLayout = true
    }

    override func layout() {
        super.layout()
        let count = CGFloat(stack.arrangedSubviews.count)
        let height = count * Self.buttonSize.height + max(0, count - 1) * Self.buttonSpacing
        stack.frame = NSRect(x: (bounds.width - Self.buttonSize.width) / 2,
                             y: bounds.maxY - topInset - height,
                             width: Self.buttonSize.width,
                             height: height)
    }

    /// Hairline separating the rail from the mirrored screen.
    override func draw(_ dirtyRect: NSRect) {
        super.draw(dirtyRect)
        NSColor(calibratedWhite: 0.16, alpha: 1).setFill()
        NSRect(x: bounds.minX, y: bounds.minY, width: 1, height: bounds.height).fill()
    }

    private func makeButton(_ action: Action) -> NSButton {
        let button = RailButton()
        button.bezelStyle = .regularSquare
        button.isBordered = false
        button.imagePosition = .imageOnly
        button.image = NSImage(systemSymbolName: action.symbol, accessibilityDescription: action.title)
        button.symbolConfiguration = .init(pointSize: 15, weight: .medium)
        button.contentTintColor = NSColor(calibratedWhite: 0.72, alpha: 1)
        button.toolTip = action.title
        button.setAccessibilityLabel(action.title)
        button.translatesAutoresizingMaskIntoConstraints = false
        button.widthAnchor.constraint(equalToConstant: Self.buttonSize.width).isActive = true
        button.heightAnchor.constraint(equalToConstant: Self.buttonSize.height).isActive = true
        button.onClick = action.handler
        button.target = button
        button.action = #selector(RailButton.fire)
        return button
    }
}

/// Rail button with a hover highlight, and one that reacts to the click that also activates
/// the window — the mirrored surface accepts first mouse too, so the rail should match.
private final class RailButton: NSButton {
    var onClick: (() -> Void)?
    private var tracking: NSTrackingArea?

    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }

    @objc func fire() { onClick?() }

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        if let tracking { removeTrackingArea(tracking) }
        let area = NSTrackingArea(rect: bounds,
                                  options: [.mouseEnteredAndExited, .activeInActiveApp, .inVisibleRect],
                                  owner: self)
        addTrackingArea(area)
        tracking = area
    }

    override func mouseEntered(with event: NSEvent) {
        wantsLayer = true
        layer?.backgroundColor = NSColor(calibratedWhite: 1, alpha: 0.10).cgColor
        layer?.cornerRadius = 8
        layer?.cornerCurve = .continuous
        contentTintColor = NSColor(calibratedWhite: 0.96, alpha: 1)
    }

    override func mouseExited(with event: NSEvent) {
        layer?.backgroundColor = NSColor.clear.cgColor
        contentTintColor = NSColor(calibratedWhite: 0.72, alpha: 1)
    }
}
