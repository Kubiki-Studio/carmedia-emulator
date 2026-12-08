#!/usr/bin/env swift

import AppKit
import Foundation

func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data((message + "\n").utf8))
    exit(1)
}

guard CommandLine.arguments.count == 3 else {
    fail("Usage: mask-app-icon.swift input.png output.png")
}

let inputURL = URL(fileURLWithPath: CommandLine.arguments[1])
let outputURL = URL(fileURLWithPath: CommandLine.arguments[2])

guard let image = NSImage(contentsOf: inputURL) else {
    fail("Unable to load icon source: \(inputURL.path)")
}

let canvas = NSSize(width: 1024, height: 1024)
guard let bitmap = NSBitmapImageRep(
    bitmapDataPlanes: nil,
    pixelsWide: Int(canvas.width),
    pixelsHigh: Int(canvas.height),
    bitsPerSample: 8,
    samplesPerPixel: 4,
    hasAlpha: true,
    isPlanar: false,
    colorSpaceName: .deviceRGB,
    bytesPerRow: 0,
    bitsPerPixel: 0
) else {
    fail("Unable to create icon bitmap")
}

bitmap.size = canvas
guard let context = NSGraphicsContext(bitmapImageRep: bitmap) else {
    fail("Unable to create icon graphics context")
}

NSGraphicsContext.saveGraphicsState()
NSGraphicsContext.current = context
context.imageInterpolation = .high
context.cgContext.clear(CGRect(origin: .zero, size: canvas))

// The source SVG uses top-left coordinates. AppKit's bitmap context starts at
// the bottom-left, so y=58 becomes y=86 for the 880-point shell.
let shell = NSRect(x: 72, y: 86, width: 880, height: 880)
NSBezierPath(roundedRect: shell, xRadius: 206, yRadius: 206).addClip()
image.draw(
    in: NSRect(origin: .zero, size: canvas),
    from: .zero,
    operation: .sourceOver,
    fraction: 1
)
context.flushGraphics()
NSGraphicsContext.restoreGraphicsState()

guard let png = bitmap.representation(using: .png, properties: [:]) else {
    fail("Unable to encode icon PNG")
}

do {
    try png.write(to: outputURL, options: .atomic)
} catch {
    fail("Unable to save icon PNG: \(error.localizedDescription)")
}
