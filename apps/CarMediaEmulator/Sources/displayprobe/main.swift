import CoreGraphics
import DisplayPipeline
import EmulatorControlAPI
import Foundation
import GRPC
import ImageIO
import UniformTypeIdentifiers

// displayprobe — measures the emulator display path without the UI.
//
//   displayprobe status
//   displayprobe snapshot --display 0 [--width W --height H] [--out file.png]
//   displayprobe stream --display 0 [--display 1 ...] [--seconds 10] [--transport grpc|shm] [--width W --height H]
//   displayprobe tap --display 0 --x X --y Y [--count N]
//   displayprobe drag --display 0 --from X,Y --to X,Y [--ms 800] [--repeat N]
//   displayprobe latency --display 0 --x X --y Y [--count 20]

struct Arguments {
    var command = "status"
    var displays: [Int] = []
    var width = 0
    var height = 0
    var seconds = 10.0
    var transport = FrameTransportKind.sharedMemory
    var out: String?
    var x = 0
    var y = 0
    var count = 1
    var from = CGPoint.zero
    var to = CGPoint.zero
    var milliseconds = 800
    var repeatCount = 1
    var serial = "emulator-5554"
    var json = false

    init(_ raw: [String]) {
        var index = 1
        if raw.count > 1, !raw[1].hasPrefix("--") { command = raw[1]; index = 2 }
        func next() -> String { index += 1; return index < raw.count ? raw[index] : "" }
        func point(_ text: String) -> CGPoint {
            let parts = text.split(separator: ",").compactMap { Double($0) }
            return parts.count == 2 ? CGPoint(x: parts[0], y: parts[1]) : .zero
        }
        while index < raw.count {
            switch raw[index] {
            case "--display": displays.append(Int(next()) ?? 0)
            case "--width": width = Int(next()) ?? 0
            case "--height": height = Int(next()) ?? 0
            case "--seconds": seconds = Double(next()) ?? 10
            case "--transport": transport = next() == "grpc" ? .grpc : .sharedMemory
            case "--out": out = next()
            case "--x": x = Int(next()) ?? 0
            case "--y": y = Int(next()) ?? 0
            case "--count": count = Int(next()) ?? 1
            case "--from": from = point(next())
            case "--to": to = point(next())
            case "--ms": milliseconds = Int(next()) ?? 800
            case "--repeat": repeatCount = Int(next()) ?? 1
            case "--serial": serial = next()
            case "--json": json = true
            default: break
            }
            index += 1
        }
        if displays.isEmpty { displays = [0] }
    }
}

func log(_ message: String) {
    FileHandle.standardError.write(Data((message + "\n").utf8))
}

func ms(_ seconds: Double) -> String { String(format: "%.1f", seconds * 1000) }

func savePNG(_ frame: ReceivedFrame, to path: String) {
    let colorSpace = CGColorSpaceCreateDeviceRGB()
    let info = CGBitmapInfo(rawValue: CGImageAlphaInfo.noneSkipLast.rawValue)
    guard let context = CGContext(data: UnsafeMutableRawPointer(mutating: frame.pixels), width: frame.width, height: frame.height,
                                  bitsPerComponent: 8, bytesPerRow: frame.width * 4, space: colorSpace, bitmapInfo: info.rawValue),
          let image = context.makeImage(),
          let destination = CGImageDestinationCreateWithURL(URL(fileURLWithPath: path) as CFURL, UTType.png.identifier as CFString, 1, nil) else {
        log("could not encode PNG"); return
    }
    CGImageDestinationAddImage(destination, image, nil)
    CGImageDestinationFinalize(destination)
    log("saved \(path)")
}

func connect(_ arguments: Arguments) async throws -> EmulatorConnection {
    let t0 = MonotonicClock.now()
    let connection = try await EmulatorConnection.connect(serial: arguments.serial)
    let state = try await connection.ping()
    log("connected to \(connection.instance.avdName) pid \(connection.instance.pid) grpc \(connection.instance.grpcPort) emulator \(connection.instance.emulatorVersion) vm=\(state.state) in \(ms(MonotonicClock.now() - t0)) ms")
    return connection
}

func status(_ arguments: Arguments) async throws {
    let connection = try await connect(arguments)
    defer { connection.close() }
    let configs = try await connection.client.getDisplayConfigurations(.init(), callOptions: connection.callOptions(timeLimit: .timeout(.seconds(5))))
    for display in configs.displays {
        log("display \(display.display): \(display.width)×\(display.height) dpi \(display.dpi) flags \(display.flags)")
    }
    log("userConfigurable=\(configs.userConfigurable) maxDisplays=\(configs.maxDisplays)")
}

func snapshot(_ arguments: Arguments) async throws {
    let connection = try await connect(arguments)
    defer { connection.close() }
    for display in arguments.displays {
        var format = Android_Emulation_Control_ImageFormat()
        format.format = .rgba8888
        format.display = UInt32(display)
        format.width = UInt32(arguments.width)
        format.height = UInt32(arguments.height)
        var samples: [Double] = []
        var last: Android_Emulation_Control_Image?
        for _ in 0..<max(1, arguments.count) {
            let t0 = MonotonicClock.now()
            let image = try await connection.client.getScreenshot(format, callOptions: connection.callOptions(timeLimit: .timeout(.seconds(10))))
            samples.append(MonotonicClock.now() - t0)
            last = image
        }
        guard let image = last else { continue }
        samples.sort()
        log("display \(display): \(image.format.width)×\(image.format.height) format=\(image.format.format) rotation=\(image.format.rotation.rotation) bytes=\(image.image.count) seq=\(image.seq) tsUs=\(image.timestampUs) latency min/median/max = \(ms(samples.first!))/\(ms(samples[samples.count / 2]))/\(ms(samples.last!)) ms")
        if let out = arguments.out {
            let data = image.image
            data.withUnsafeBytes { raw in
                let frame = ReceivedFrame(sequence: image.seq, width: Int(image.format.width), height: Int(image.format.height),
                                          generatedUnixMicroseconds: image.timestampUs, received: 0,
                                          pixels: raw.baseAddress!, byteCount: raw.count, storage: nil)
                let path = arguments.displays.count > 1 ? out.replacingOccurrences(of: ".png", with: "-d\(display).png") : out
                savePNG(frame, to: path)
            }
        }
    }
}

final class StreamStats: @unchecked Sendable {
    let display: Int
    let lock = NSLock()
    var receivedTimes: [Double] = []
    var ages: [Double] = []
    var sequences: [UInt32] = []
    var bytes = 0
    var sizes = Set<String>()
    var first: Double?
    var firstSequence: UInt32?
    let unixOffset = Double(MonotonicClock.unixMicroseconds()) / 1_000_000 - MonotonicClock.now()
    var checksumChanges = 0
    var lastChecksum: UInt64 = 0

    init(display: Int) { self.display = display }

    func record(_ frame: ReceivedFrame) {
        lock.lock(); defer { lock.unlock() }
        if first == nil { first = frame.received; firstSequence = frame.sequence }
        receivedTimes.append(frame.received)
        sequences.append(frame.sequence)
        bytes += frame.byteCount
        sizes.insert("\(frame.width)×\(frame.height)")
        let generated = Double(frame.generatedUnixMicroseconds) / 1_000_000 - unixOffset
        ages.append(frame.received - generated)
        // Cheap content fingerprint over a few rows to detect duplicate frames.
        var sum: UInt64 = 0
        let stride = max(1, frame.byteCount / 4096)
        var offset = 0
        while offset < frame.byteCount {
            sum = sum &* 31 &+ UInt64(frame.pixels.load(fromByteOffset: offset, as: UInt8.self))
            offset += stride
        }
        if sum != lastChecksum { checksumChanges += 1; lastChecksum = sum }
    }

    func report(json: Bool) {
        lock.lock(); defer { lock.unlock() }
        guard receivedTimes.count >= 2, let first else { log("display \(display): no frames"); return }
        let span = receivedTimes.last! - first
        var intervals: [Double] = []
        for index in 1..<receivedTimes.count { intervals.append(receivedTimes[index] - receivedTimes[index - 1]) }
        intervals.sort()
        let sortedAges = ages.sorted()
        let dropped = Int(sequences.last! - firstSequence!) + 1 - sequences.count
        let p = DisplayDiagnostics.percentile
        log("display \(display): frames=\(receivedTimes.count) unique=\(checksumChanges) span=\(String(format: "%.1f", span))s fps=\(String(format: "%.1f", Double(receivedTimes.count - 1) / span)) sizes=\(sizes.sorted()) MB/s=\(String(format: "%.0f", Double(bytes) / span / 1_048_576)) seqDropped=\(dropped)")
        log("  interval ms p50/p95/p99/max = \(ms(p(intervals, 0.5)))/\(ms(p(intervals, 0.95)))/\(ms(p(intervals, 0.99)))/\(ms(intervals.last!)); stalls>100ms=\(intervals.filter { $0 > 0.1 }.count)")
        log("  age at receive ms p50/p95/p99 = \(ms(p(sortedAges, 0.5)))/\(ms(p(sortedAges, 0.95)))/\(ms(p(sortedAges, 0.99)))")
    }
}

func stream(_ arguments: Arguments) async throws {
    let connection = try await connect(arguments)
    defer { connection.close() }
    let source = GRPCFrameSource(connection: connection)
    let stats = arguments.displays.map { StreamStats(display: $0) }
    log("streaming displays \(arguments.displays) for \(arguments.seconds)s via \(arguments.transport.rawValue) at \(arguments.width)×\(arguments.height)")
    await withTaskGroup(of: Void.self) { group in
        for (index, display) in arguments.displays.enumerated() {
            let stat = stats[index]
            group.addTask {
                let request = FrameRequest(display: display, width: arguments.width, height: arguments.height, transport: arguments.transport)
                do {
                    try await withThrowingTaskGroup(of: Void.self) { inner in
                        inner.addTask {
                            try await source.stream(request) { frame in stat.record(frame) }
                        }
                        inner.addTask {
                            try await Task.sleep(nanoseconds: UInt64(arguments.seconds * 1_000_000_000))
                            throw CancellationError()
                        }
                        try await inner.next()
                        inner.cancelAll()
                    }
                } catch is CancellationError {
                } catch {
                    log("display \(display): stream error \(error)")
                }
            }
        }
    }
    stats.forEach { $0.report(json: arguments.json) }
}

/// Sends a touch sequence and returns when delivered.
func touch(_ connection: EmulatorConnection, sink: TouchSink, display: Int, samples: [(TouchPhase, CGPoint)]) async throws {
    var sequence = 0
    for (phase, point) in samples {
        sequence += 1
        let sample = TouchSample(phase: phase, point: point, sequence: sequence, timestamp: MonotonicClock.now())
        try await sink.send(TouchInputRouter.event(for: sample, display: display))
    }
}

func tap(_ arguments: Arguments) async throws {
    let connection = try await connect(arguments)
    defer { connection.close() }
    let sink = GRPCTouchSink(connection: connection)
    let point = CGPoint(x: arguments.x, y: arguments.y)
    for _ in 0..<max(1, arguments.count) {
        let t0 = MonotonicClock.now()
        try await touch(connection, sink: sink, display: arguments.displays[0], samples: [(.began, point), (.ended, point)])
        log("tap display \(arguments.displays[0]) at \(arguments.x),\(arguments.y) sent in \(ms(MonotonicClock.now() - t0)) ms")
        try await Task.sleep(nanoseconds: 400_000_000)
    }
    sink.closeStream()
    try await Task.sleep(nanoseconds: 100_000_000)
}

func drag(_ arguments: Arguments) async throws {
    let connection = try await connect(arguments)
    defer { connection.close() }
    let sink = GRPCTouchSink(connection: connection)
    let display = arguments.displays[0]
    let steps = max(2, arguments.milliseconds / 8)
    for iteration in 0..<max(1, arguments.repeatCount) {
        let forward = iteration % 2 == 0
        let from = forward ? arguments.from : arguments.to
        let to = forward ? arguments.to : arguments.from
        var samples: [(TouchPhase, CGPoint)] = [(.began, from)]
        for step in 1...steps {
            let t = CGFloat(step) / CGFloat(steps)
            samples.append((.moved, CGPoint(x: from.x + (to.x - from.x) * t, y: from.y + (to.y - from.y) * t)))
        }
        samples.append((.ended, to))
        let interval = UInt64(Double(arguments.milliseconds) / Double(steps) * 1_000_000)
        var sequence = 0
        for (phase, point) in samples {
            sequence += 1
            let sample = TouchSample(phase: phase, point: point, sequence: sequence, timestamp: MonotonicClock.now())
            try await sink.send(TouchInputRouter.event(for: sample, display: display))
            if phase == .moved { try await Task.sleep(nanoseconds: interval) }
        }
        try await Task.sleep(nanoseconds: 150_000_000)
    }
    sink.closeStream()
    try await Task.sleep(nanoseconds: 100_000_000)
    log("drag done")
}

/// Input → first changed frame latency: taps `count` times while streaming the display and
/// measures the time from sending the press to receiving the first frame whose content changed.
func latency(_ arguments: Arguments) async throws {
    let connection = try await connect(arguments)
    defer { connection.close() }
    let display = arguments.displays[0]
    let source = GRPCFrameSource(connection: connection)
    let sink = GRPCTouchSink(connection: connection)
    let point = CGPoint(x: arguments.x, y: arguments.y)
    let lock = NSLock()
    var lastChecksum: UInt64 = 0
    var changeTimes: [Double] = []
    let streamTask = Task {
        try await source.stream(FrameRequest(display: display, width: arguments.width, height: arguments.height, transport: arguments.transport)) { frame in
            var sum: UInt64 = 0
            let stride = max(1, frame.byteCount / 8192)
            var offset = 0
            while offset < frame.byteCount {
                sum = sum &* 31 &+ UInt64(frame.pixels.load(fromByteOffset: offset, as: UInt8.self))
                offset += stride
            }
            lock.lock()
            if sum != lastChecksum { lastChecksum = sum; changeTimes.append(frame.received) }
            lock.unlock()
        }
    }
    try await Task.sleep(nanoseconds: 1_500_000_000)
    var results: [Double] = []
    var misses = 0
    for _ in 0..<max(1, arguments.count) {
        // Wait until the screen is quiet.
        try await Task.sleep(nanoseconds: 700_000_000)
        let sent = MonotonicClock.now()
        try await touch(connection, sink: sink, display: display, samples: [(.began, point), (.ended, point)])
        var first: Double?
        let deadline = sent + 1.5
        while MonotonicClock.now() < deadline {
            lock.lock()
            if let change = changeTimes.last(where: { $0 > sent }) { first = changeTimes.first(where: { $0 > sent }) ?? change }
            lock.unlock()
            if first != nil { break }
            try await Task.sleep(nanoseconds: 1_000_000)
        }
        if let first { results.append(first - sent) } else { misses += 1 }
    }
    streamTask.cancel()
    sink.closeStream()
    results.sort()
    let p = DisplayDiagnostics.percentile
    log("latency display \(display) at \(arguments.x),\(arguments.y): n=\(results.count) misses=\(misses) input→changed frame ms p50/p95/p99/max = \(ms(p(results, 0.5)))/\(ms(p(results, 0.95)))/\(ms(p(results, 0.99)))/\(ms(results.last ?? 0))")
}

/// Exercises the real FrameSurfacePool (BGRA + swizzle) and IOSurface path used by the app,
/// then reads the surface back and saves it, plus the source RGBA, so colours can be compared.
func surfaceCheck(_ arguments: Arguments) async throws {
    let connection = try await connect(arguments)
    defer { connection.close() }
    let display = arguments.displays[0]
    let pool = FrameSurfacePool()
    let source = GRPCFrameSource(connection: connection)
    let done = DispatchSemaphore(value: 0)
    let box = NSObject()
    let task = Task {
        try await source.stream(FrameRequest(display: display, width: arguments.width, height: arguments.height, transport: arguments.transport)) { frame in
            objc_sync_enter(box)
            defer { objc_sync_exit(box) }
            // Save the source RGBA frame.
            if let out = arguments.out {
                let src = out.replacingOccurrences(of: ".png", with: "-source.png")
                savePNG(frame, to: src)
            }
            // Fill a real surface (BGRA swizzle) and read it back as BGRA.
            guard let surface = try? pool.acquire(width: frame.width, height: frame.height) else { done.signal(); return }
            surface.fill(from: frame.pixels, sourceBytesPerRow: frame.width * 4, rows: frame.height)
            surface.surface.lock(options: .readOnly, seed: nil)
            let base = surface.surface.baseAddress
            let colorSpace = CGColorSpaceCreateDeviceRGB()
            let info = CGBitmapInfo(rawValue: CGImageAlphaInfo.noneSkipFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue)
            if let ctx = CGContext(data: base, width: surface.width, height: surface.height, bitsPerComponent: 8,
                                   bytesPerRow: surface.bytesPerRow, space: colorSpace, bitmapInfo: info.rawValue),
               let image = ctx.makeImage(), let out = arguments.out,
               let dest = CGImageDestinationCreateWithURL(URL(fileURLWithPath: out.replacingOccurrences(of: ".png", with: "-surface.png")) as CFURL, UTType.png.identifier as CFString, 1, nil) {
                CGImageDestinationAddImage(dest, image, nil)
                CGImageDestinationFinalize(dest)
                log("saved surface readback")
            }
            surface.surface.unlock(options: .readOnly, seed: nil)
            done.signal()
        }
    }
    _ = done.wait(timeout: .now() + 8)
    task.cancel()
}

let arguments = Arguments(CommandLine.arguments)
let semaphore = DispatchSemaphore(value: 0)
var exitCode: Int32 = 0
Task {
    do {
        switch arguments.command {
        case "status": try await status(arguments)
        case "snapshot": try await snapshot(arguments)
        case "stream": try await stream(arguments)
        case "tap": try await tap(arguments)
        case "drag": try await drag(arguments)
        case "latency": try await latency(arguments)
        case "surface": try await surfaceCheck(arguments)
        default: log("unknown command \(arguments.command)"); exitCode = 2
        }
    } catch {
        log("error: \(error)")
        exitCode = 1
    }
    semaphore.signal()
}
semaphore.wait()
exit(exitCode)
