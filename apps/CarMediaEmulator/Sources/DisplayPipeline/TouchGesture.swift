import CoreGraphics
import Foundation

/// One ordered step of a single-finger touch gesture in Android display pixels.
public enum TouchPhase: Equatable, Sendable {
    case began
    case moved
    case ended
    /// The gesture was interrupted (cursor left the framebuffer, focus loss, window closed,
    /// connection dropped). Android must still receive a release for the active contact.
    case cancelled
}

public struct TouchSample: Equatable, Sendable {
    public let phase: TouchPhase
    public let point: CGPoint
    public let sequence: Int
    public let timestamp: TimeInterval

    public init(phase: TouchPhase, point: CGPoint, sequence: Int, timestamp: TimeInterval) {
        self.phase = phase
        self.point = point
        self.sequence = sequence
        self.timestamp = timestamp
    }
}

/// Turns raw pointer events into a well-formed touch sequence.
///
/// Guarantees:
/// - a `began` is always followed by exactly one `ended` or `cancelled`;
/// - `moved` samples never appear outside an active gesture;
/// - points outside the framebuffer never start a gesture;
/// - leaving the framebuffer during a drag finishes the gesture at the edge.
///
/// The tracker is pure and synchronous; it does not know about threads or transports.
public struct TouchGestureTracker: Sendable {
    public private(set) var isActive = false
    private var sequence = 0
    private var lastPoint = CGPoint.zero

    public init() {}

    public mutating func pointerDown(at viewPoint: CGPoint, geometry: DisplayGeometry, timestamp: TimeInterval) -> [TouchSample] {
        var samples: [TouchSample] = []
        if isActive {
            // A second press without a release (e.g. missed mouseUp) closes the previous gesture first.
            samples.append(makeSample(.cancelled, lastPoint, timestamp))
            isActive = false
        }
        guard let point = geometry.devicePoint(for: viewPoint) else { return samples }
        isActive = true
        lastPoint = point
        samples.append(makeSample(.began, point, timestamp))
        return samples
    }

    public mutating func pointerMoved(to viewPoint: CGPoint, geometry: DisplayGeometry, timestamp: TimeInterval) -> [TouchSample] {
        guard isActive else { return [] }
        if geometry.contains(viewPoint) {
            let point = geometry.clampedDevicePoint(for: viewPoint)
            guard point != lastPoint else { return [] }
            lastPoint = point
            return [makeSample(.moved, point, timestamp)]
        }
        // The cursor left the framebuffer: release at the edge, like a finger sliding off the glass.
        let edge = geometry.clampedDevicePoint(for: viewPoint)
        let previous = lastPoint
        isActive = false
        lastPoint = edge
        var samples: [TouchSample] = []
        if edge != previous { samples.append(makeSample(.moved, edge, timestamp)) }
        samples.append(makeSample(.ended, edge, timestamp))
        return samples
    }

    public mutating func pointerUp(at viewPoint: CGPoint, geometry: DisplayGeometry, timestamp: TimeInterval) -> [TouchSample] {
        guard isActive else { return [] }
        let point = geometry.clampedDevicePoint(for: viewPoint)
        isActive = false
        var samples: [TouchSample] = []
        if point != lastPoint { samples.append(makeSample(.moved, point, timestamp)) }
        lastPoint = point
        samples.append(makeSample(.ended, point, timestamp))
        return samples
    }

    /// Interrupts the active gesture (focus loss, window close, connection drop).
    public mutating func cancel(timestamp: TimeInterval) -> [TouchSample] {
        guard isActive else { return [] }
        isActive = false
        return [makeSample(.cancelled, lastPoint, timestamp)]
    }

    private mutating func makeSample(_ phase: TouchPhase, _ point: CGPoint, _ timestamp: TimeInterval) -> TouchSample {
        sequence += 1
        return TouchSample(phase: phase, point: point, sequence: sequence, timestamp: timestamp)
    }
}

/// Coalesces pending touch samples so that at most one `moved` sample waits for delivery,
/// while `began`, `ended` and `cancelled` are never dropped and stay ordered.
public struct TouchSampleQueue: Sendable {
    private var pending: [TouchSample] = []

    public init() {}

    public var isEmpty: Bool { pending.isEmpty }
    public var count: Int { pending.count }

    public mutating func enqueue(_ sample: TouchSample) {
        if sample.phase == .moved, let last = pending.last, last.phase == .moved {
            pending[pending.count - 1] = sample
        } else {
            pending.append(sample)
        }
    }

    public mutating func enqueue(contentsOf samples: [TouchSample]) {
        samples.forEach { enqueue($0) }
    }

    public mutating func dequeue() -> TouchSample? {
        pending.isEmpty ? nil : pending.removeFirst()
    }

    public mutating func removeAll() {
        pending.removeAll()
    }
}
