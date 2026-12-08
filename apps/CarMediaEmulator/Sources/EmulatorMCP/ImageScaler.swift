import CoreGraphics
import Foundation
import ImageIO

/// Downscales screenshots before they are handed to an agent. A native 2880×1620 PNG is
/// ~600 KB and, base64-encoded, would eat a large slice of a model's context for no gain.
public enum ImageScaler {
    public struct Result: Equatable {
        public var data: Data
        public var width: Int
        public var height: Int
    }

    public enum ScaleError: Error, Equatable {
        case undecodable
        case encodingFailed
    }

    /// Returns the image resized so its width is at most `maxWidth`, re-encoded as PNG.
    /// Images already narrow enough are returned as-is (still decoded once to report size).
    public static func downscalePNG(_ data: Data, maxWidth: Int) throws -> Result {
        guard let source = CGImageSourceCreateWithData(data as CFData, nil),
              CGImageSourceGetCount(source) > 0,
              let properties = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any],
              let width = properties[kCGImagePropertyPixelWidth] as? Int,
              let height = properties[kCGImagePropertyPixelHeight] as? Int else {
            throw ScaleError.undecodable
        }
        if width <= maxWidth {
            return Result(data: data, width: width, height: height)
        }

        // Thumbnail size limits the larger dimension; every Lixiang display is wider than tall,
        // so this pins the width. For portrait input the height would be pinned instead, which
        // still honours the byte-budget intent.
        let options: [CFString: Any] = [
            kCGImageSourceCreateThumbnailFromImageAlways: true,
            kCGImageSourceCreateThumbnailWithTransform: true,
            kCGImageSourceThumbnailMaxPixelSize: max(maxWidth, Int(Double(maxWidth) * Double(height) / Double(width))),
        ]
        guard let image = CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary) else {
            throw ScaleError.undecodable
        }

        let output = NSMutableData()
        guard let destination = CGImageDestinationCreateWithData(output, "public.png" as CFString, 1, nil) else {
            throw ScaleError.encodingFailed
        }
        CGImageDestinationAddImage(destination, image, nil)
        guard CGImageDestinationFinalize(destination) else { throw ScaleError.encodingFailed }
        return Result(data: output as Data, width: image.width, height: image.height)
    }
}
