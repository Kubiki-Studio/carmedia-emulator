import CoreGraphics
import Foundation

/// Maps between the macOS view of a display window and Android display pixels.
///
/// The view keeps a physical-style bezel around the framebuffer; the framebuffer
/// is letterboxed inside the remaining area while preserving the Android aspect ratio.
/// Coordinates use AppKit's default (non-flipped) orientation: `y` grows upwards.
public struct DisplayGeometry: Equatable, Sendable {
    /// Android display resolution in pixels.
    public let pixelSize: CGSize
    /// Bounds of the hosting view in points.
    public let bounds: CGRect
    /// Bezel width on the left, right and bottom.
    public let bezel: CGFloat
    /// Extra inset at the top for the window title area.
    public let topInset: CGFloat

    public init(pixelSize: CGSize, bounds: CGRect, bezel: CGFloat, topInset: CGFloat) {
        self.pixelSize = pixelSize
        self.bounds = bounds
        self.bezel = bezel
        self.topInset = topInset
    }

    /// Rectangle (in view points) where the framebuffer is drawn.
    public var contentRect: CGRect {
        let available = CGRect(
            x: bounds.minX + bezel,
            y: bounds.minY + bezel,
            width: max(0, bounds.width - bezel * 2),
            height: max(0, bounds.height - bezel - topInset)
        )
        guard pixelSize.width > 0, pixelSize.height > 0, available.width > 0, available.height > 0 else {
            return CGRect(origin: available.origin, size: .zero)
        }
        let ratio = pixelSize.width / pixelSize.height
        var width = available.width
        var height = width / ratio
        if height > available.height {
            height = available.height
            width = height * ratio
        }
        return CGRect(
            x: available.midX - width / 2,
            y: available.midY - height / 2,
            width: width,
            height: height
        )
    }

    /// Size to request from the emulator for this view.
    ///
    /// The emulator scales every display's screenshot into the aspect ratio of the main display
    /// (`transportAspect`), even for the 800×320 HUD, so the request follows the backing width
    /// and derives the height from that aspect. The width never exceeds the display's native
    /// width: upscaling is left to the GPU.
    public func transportFrameSize(backingScale: CGFloat, transportAspect: CGFloat) -> (width: Int, height: Int) {
        let rect = contentRect
        guard rect.width > 0, rect.height > 0, transportAspect > 0 else { return (0, 0) }
        var width = Int((rect.width * backingScale).rounded(.up))
        width = min(width, Int(pixelSize.width))
        width = max(width, 16)
        let height = max(9, Int((CGFloat(width) / transportAspect).rounded()))
        return (width, height)
    }

    /// Converts a view point into Android display pixels; `nil` when outside the framebuffer.
    public func devicePoint(for point: CGPoint) -> CGPoint? {
        let rect = contentRect
        guard rect.width > 0, rect.height > 0, rect.contains(point) else { return nil }
        return unclampedDevicePoint(for: point, in: rect)
    }

    /// Converts a view point into Android display pixels, clamping to the framebuffer edges.
    public func clampedDevicePoint(for point: CGPoint) -> CGPoint {
        let rect = contentRect
        guard rect.width > 0, rect.height > 0 else { return .zero }
        let clamped = CGPoint(
            x: min(max(point.x, rect.minX), rect.maxX),
            y: min(max(point.y, rect.minY), rect.maxY)
        )
        return unclampedDevicePoint(for: clamped, in: rect)
    }

    public func contains(_ point: CGPoint) -> Bool {
        contentRect.contains(point)
    }

    private func unclampedDevicePoint(for point: CGPoint, in rect: CGRect) -> CGPoint {
        let x = (point.x - rect.minX) / rect.width * pixelSize.width
        let y = (rect.maxY - point.y) / rect.height * pixelSize.height
        let maxX = pixelSize.width - 1
        let maxY = pixelSize.height - 1
        return CGPoint(
            x: min(max(x.rounded(.down), 0), maxX),
            y: min(max(y.rounded(.down), 0), maxY)
        )
    }
}
