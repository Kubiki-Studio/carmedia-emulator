import Accelerate
import Foundation
import IOSurface

/// A presentable RGBA frame backed by an `IOSurface` that Core Animation composites directly.
public final class FrameSurface: @unchecked Sendable {
    public let surface: IOSurface
    public let width: Int
    public let height: Int
    public let bytesPerRow: Int
    public var trace: FrameTrace?
    private let swizzleRGBAtoBGRA: Bool

    init(width: Int, height: Int, pixelFormat: OSType, swizzleRGBAtoBGRA: Bool) throws {
        self.width = width
        self.height = height
        self.swizzleRGBAtoBGRA = swizzleRGBAtoBGRA
        let properties: [IOSurfacePropertyKey: Any] = [
            .width: width,
            .height: height,
            .bytesPerElement: 4,
            .pixelFormat: pixelFormat,
        ]
        guard let surface = IOSurface(properties: properties) else {
            throw FrameSurfaceError.allocationFailed(width, height)
        }
        self.surface = surface
        bytesPerRow = surface.bytesPerRow
    }

    /// Copies tightly packed RGBA8888 rows from `source` into the surface, swapping to BGRA
    /// (the byte order Core Animation composites reliably) when the surface is BGRA.
    public func fill(from source: UnsafeRawPointer, sourceBytesPerRow: Int, rows: Int) {
        surface.lock(options: [], seed: nil)
        let destination = surface.baseAddress
        if swizzleRGBAtoBGRA {
            var src = vImage_Buffer(data: UnsafeMutableRawPointer(mutating: source), height: vImagePixelCount(rows),
                                    width: vImagePixelCount(width), rowBytes: sourceBytesPerRow)
            var dst = vImage_Buffer(data: destination, height: vImagePixelCount(rows),
                                    width: vImagePixelCount(width), rowBytes: bytesPerRow)
            // RGBA byte order -> BGRA byte order: dst[0]=src[2], dst[1]=src[1], dst[2]=src[0], dst[3]=src[3].
            var map: [UInt8] = [2, 1, 0, 3]
            vImagePermuteChannels_ARGB8888(&src, &dst, &map, vImage_Flags(kvImageDoNotTile))
        } else {
            let rowBytes = min(sourceBytesPerRow, bytesPerRow)
            if sourceBytesPerRow == bytesPerRow {
                memcpy(destination, source, rowBytes * rows)
            } else {
                for row in 0..<rows {
                    memcpy(destination + row * bytesPerRow, source + row * sourceBytesPerRow, rowBytes)
                }
            }
        }
        surface.unlock(options: [], seed: nil)
    }
}

public enum FrameSurfaceError: LocalizedError {
    case allocationFailed(Int, Int)

    public var errorDescription: String? {
        switch self {
        case let .allocationFailed(w, h): return "IOSurface \(w)×\(h) could not be allocated."
        }
    }
}

/// Small pool of surfaces so a frame being composited is never overwritten by the next copy.
public final class FrameSurfacePool: @unchecked Sendable {
    public static let rgbaPixelFormat: OSType = 0x52474241 // 'RGBA'
    public static let bgraPixelFormat: OSType = 0x42475241 // 'BGRA'

    private let lock = NSLock()
    private var surfaces: [FrameSurface] = []
    private var cursor = 0
    private let depth: Int
    private let pixelFormat: OSType
    private let swizzleRGBAtoBGRA: Bool
    public private(set) var width = 0
    public private(set) var height = 0

    /// - Parameter pixelFormat: BGRA by default so Core Animation composites without conversion;
    ///   frames arrive as RGBA8888 and are swizzled during the copy.
    public init(depth: Int = 3, pixelFormat: OSType = FrameSurfacePool.bgraPixelFormat) {
        self.depth = max(2, depth)
        self.pixelFormat = pixelFormat
        swizzleRGBAtoBGRA = pixelFormat == FrameSurfacePool.bgraPixelFormat
    }

    /// Returns a surface of the requested size that is not currently in use by the window server.
    public func acquire(width: Int, height: Int) throws -> FrameSurface {
        lock.lock()
        defer { lock.unlock() }
        if width != self.width || height != self.height {
            surfaces.removeAll()
            self.width = width
            self.height = height
            cursor = 0
        }
        if surfaces.count < depth {
            let surface = try FrameSurface(width: width, height: height, pixelFormat: pixelFormat, swizzleRGBAtoBGRA: swizzleRGBAtoBGRA)
            surfaces.append(surface)
            return surface
        }
        for _ in 0..<depth {
            let candidate = surfaces[cursor]
            cursor = (cursor + 1) % depth
            if !candidate.surface.isInUse { return candidate }
        }
        // Every surface is still referenced by the compositor; reuse the oldest one.
        let fallback = surfaces[cursor]
        cursor = (cursor + 1) % depth
        return fallback
    }

    public func drain() {
        lock.lock()
        surfaces.removeAll()
        width = 0
        height = 0
        lock.unlock()
    }
}
