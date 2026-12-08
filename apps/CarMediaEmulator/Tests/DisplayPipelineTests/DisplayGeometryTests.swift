import XCTest
@testable import DisplayPipeline

final class DisplayGeometryTests: XCTestCase {
    private let driver = CGSize(width: 2880, height: 1620)

    func testContentRectKeepsAspectRatioInsideBezel() {
        let geometry = DisplayGeometry(pixelSize: driver, bounds: CGRect(x: 0, y: 0, width: 1160, height: 675), bezel: 14, topInset: 34)
        let rect = geometry.contentRect
        XCTAssertEqual(rect.width / rect.height, 2880.0 / 1620.0, accuracy: 0.001)
        XCTAssertGreaterThanOrEqual(rect.minX, 14)
        XCTAssertGreaterThanOrEqual(rect.minY, 14)
        XCTAssertLessThanOrEqual(rect.maxY, 675 - 34 + 0.001)
    }

    func testCornersMapToDevicePixelsWithFlippedY() {
        let geometry = DisplayGeometry(pixelSize: driver, bounds: CGRect(x: 0, y: 0, width: 1160, height: 675), bezel: 14, topInset: 34)
        let rect = geometry.contentRect
        // Top-left of the framebuffer in AppKit coordinates is (minX, maxY).
        let topLeft = geometry.devicePoint(for: CGPoint(x: rect.minX + 0.01, y: rect.maxY - 0.01))
        XCTAssertEqual(topLeft, CGPoint(x: 0, y: 0))
        let bottomRight = geometry.devicePoint(for: CGPoint(x: rect.maxX - 0.01, y: rect.minY + 0.01))
        XCTAssertEqual(bottomRight, CGPoint(x: 2879, y: 1619))
        let centre = geometry.devicePoint(for: CGPoint(x: rect.midX, y: rect.midY))
        XCTAssertEqual(centre, CGPoint(x: 1440, y: 810))
    }

    func testPointsOnBezelAreRejectedButClampedWhenRequested() {
        let geometry = DisplayGeometry(pixelSize: driver, bounds: CGRect(x: 0, y: 0, width: 1160, height: 675), bezel: 14, topInset: 34)
        XCTAssertNil(geometry.devicePoint(for: CGPoint(x: 2, y: 2)))
        XCTAssertNil(geometry.devicePoint(for: CGPoint(x: 600, y: 670)))
        XCTAssertEqual(geometry.clampedDevicePoint(for: CGPoint(x: -50, y: -50)), CGPoint(x: 0, y: 1619))
        XCTAssertEqual(geometry.clampedDevicePoint(for: CGPoint(x: 5000, y: 5000)), CGPoint(x: 2879, y: 0))
    }

    func testHUDGeometryUsesItsOwnResolution() {
        let hud = DisplayGeometry(pixelSize: CGSize(width: 800, height: 320), bounds: CGRect(x: 0, y: 0, width: 900, height: 390), bezel: 18, topInset: 36)
        let rect = hud.contentRect
        XCTAssertEqual(rect.width / rect.height, 2.5, accuracy: 0.001)
        XCTAssertEqual(hud.devicePoint(for: CGPoint(x: rect.midX, y: rect.midY)), CGPoint(x: 400, y: 160))
    }

    func testTransportFrameSizeFollowsBackingScaleAndNeverUpscales() {
        let aspect: CGFloat = 2880.0 / 1620.0
        let geometry = DisplayGeometry(pixelSize: driver, bounds: CGRect(x: 0, y: 0, width: 1160, height: 675), bezel: 14, topInset: 34)
        let retina = geometry.transportFrameSize(backingScale: 2, transportAspect: aspect)
        XCTAssertEqual(retina.width, Int((geometry.contentRect.width * 2).rounded(.up)))
        XCTAssertEqual(retina.height, Int((CGFloat(retina.width) / aspect).rounded()))
        XCTAssertLessThan(retina.width, 2880)
        let huge = DisplayGeometry(pixelSize: driver, bounds: CGRect(x: 0, y: 0, width: 4000, height: 2400), bezel: 14, topInset: 34)
        let native = huge.transportFrameSize(backingScale: 2, transportAspect: aspect)
        XCTAssertEqual(native.width, 2880)
        XCTAssertEqual(native.height, 1620)
        let empty = DisplayGeometry(pixelSize: driver, bounds: .zero, bezel: 14, topInset: 34)
        XCTAssertEqual(empty.transportFrameSize(backingScale: 2, transportAspect: aspect).width, 0)
    }

    func testHUDTransportSizeIsCappedAtNativeWidthWithMainDisplayAspect() {
        let aspect: CGFloat = 2880.0 / 1620.0
        let hud = DisplayGeometry(pixelSize: CGSize(width: 800, height: 320), bounds: CGRect(x: 0, y: 0, width: 900, height: 390), bezel: 18, topInset: 36)
        let size = hud.transportFrameSize(backingScale: 2, transportAspect: aspect)
        XCTAssertEqual(size.width, 800, "the HUD is never upscaled by the emulator")
        XCTAssertEqual(size.height, 450, "the emulator stretches the HUD into the main display aspect")
    }
}
