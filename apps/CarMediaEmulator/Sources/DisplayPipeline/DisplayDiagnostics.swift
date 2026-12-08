import Foundation

/// Monotonic clock in seconds, shared by all pipeline timestamps.
public enum MonotonicClock {
    public static func now() -> TimeInterval {
        var info = mach_timebase_info_data_t()
        mach_timebase_info(&info)
        let ticks = mach_absolute_time()
        return TimeInterval(ticks) * TimeInterval(info.numer) / TimeInterval(info.denom) / 1_000_000_000
    }

    /// Wall-clock microseconds, used only to compare against the emulator's `timestampUs`.
    public static func unixMicroseconds() -> UInt64 {
        var tv = timeval()
        gettimeofday(&tv, nil)
        return UInt64(tv.tv_sec) * 1_000_000 + UInt64(tv.tv_usec)
    }
}

/// Timestamps of one frame's journey. All values are `MonotonicClock` seconds unless noted.
public struct FrameTrace: Equatable, Sendable {
    /// Sequence number reported by the emulator.
    public var sequence: UInt32
    /// Emulator-side generation time (unix µs) as reported in the stream.
    public var generatedUnixMicroseconds: UInt64
    /// Time the message arrived from the transport.
    public var received: TimeInterval
    /// Time the pixels were copied into a presentable surface.
    public var prepared: TimeInterval
    /// Time the surface was handed to Core Animation (main thread).
    public var presented: TimeInterval = 0

    public init(sequence: UInt32, generatedUnixMicroseconds: UInt64, received: TimeInterval, prepared: TimeInterval, presented: TimeInterval = 0) {
        self.sequence = sequence
        self.generatedUnixMicroseconds = generatedUnixMicroseconds
        self.received = received
        self.prepared = prepared
        self.presented = presented
    }
}

/// Summary statistics over a sliding window of traces.
public struct DisplayStatistics: Equatable, Sendable {
    public var framesPresented = 0
    public var framesDropped = 0
    public var framesReplacedInMailbox = 0
    public var uniqueFramesPerSecond = 0.0
    public var presentIntervalP50 = 0.0
    public var presentIntervalP95 = 0.0
    public var presentIntervalMax = 0.0
    public var frameAgeP50 = 0.0
    public var frameAgeP95 = 0.0
    public var receiveToPresentP95 = 0.0
    public var windowSeconds = 0.0

    public init() {}
}

/// Lock-protected ring of recent frame traces with percentile summaries.
public final class DisplayDiagnostics: @unchecked Sendable {
    private let lock = NSLock()
    private var traces: [FrameTrace] = []
    private let capacity: Int
    private var dropped = 0
    private var replaced = 0
    private var presentedTotal = 0
    private var lastSequence: UInt32?
    private var unixMinusMonotonic: Double?

    public init(capacity: Int = 1200) {
        self.capacity = capacity
    }

    public func recordReplaced() {
        lock.lock(); replaced += 1; lock.unlock()
    }

    public func record(_ trace: FrameTrace) {
        lock.lock()
        defer { lock.unlock() }
        if let last = lastSequence, trace.sequence > last &+ 1 {
            dropped += Int(trace.sequence - last - 1)
        }
        lastSequence = trace.sequence
        if trace.presented > 0 { presentedTotal += 1 }
        if unixMinusMonotonic == nil {
            unixMinusMonotonic = Double(MonotonicClock.unixMicroseconds()) / 1_000_000 - MonotonicClock.now()
        }
        traces.append(trace)
        if traces.count > capacity { traces.removeFirst(traces.count - capacity) }
    }

    public func reset() {
        lock.lock()
        traces.removeAll()
        dropped = 0
        replaced = 0
        presentedTotal = 0
        lastSequence = nil
        lock.unlock()
    }

    public func statistics(window: TimeInterval = 10) -> DisplayStatistics {
        lock.lock()
        defer { lock.unlock() }
        var stats = DisplayStatistics()
        stats.framesDropped = dropped
        stats.framesReplacedInMailbox = replaced
        let presented = traces.filter { $0.presented > 0 }
        stats.framesPresented = presentedTotal
        guard let last = presented.last else { return stats }
        let recent = presented.filter { $0.presented >= last.presented - window }
        guard recent.count >= 2 else { return stats }
        let span = recent.last!.presented - recent.first!.presented
        stats.windowSeconds = span
        stats.uniqueFramesPerSecond = span > 0 ? Double(recent.count - 1) / span : 0
        var intervals: [Double] = []
        intervals.reserveCapacity(recent.count)
        for index in 1..<recent.count {
            intervals.append(recent[index].presented - recent[index - 1].presented)
        }
        intervals.sort()
        stats.presentIntervalP50 = Self.percentile(intervals, 0.5)
        stats.presentIntervalP95 = Self.percentile(intervals, 0.95)
        stats.presentIntervalMax = intervals.last ?? 0
        if let offset = unixMinusMonotonic {
            let ages = recent.map { trace -> Double in
                let generatedMonotonic = Double(trace.generatedUnixMicroseconds) / 1_000_000 - offset
                return trace.presented - generatedMonotonic
            }.sorted()
            stats.frameAgeP50 = Self.percentile(ages, 0.5)
            stats.frameAgeP95 = Self.percentile(ages, 0.95)
        }
        let pipeline = recent.map { $0.presented - $0.received }.sorted()
        stats.receiveToPresentP95 = Self.percentile(pipeline, 0.95)
        return stats
    }

    public static func percentile(_ sorted: [Double], _ fraction: Double) -> Double {
        guard !sorted.isEmpty else { return 0 }
        let position = fraction * Double(sorted.count - 1)
        let lower = Int(position.rounded(.down))
        let upper = min(lower + 1, sorted.count - 1)
        let weight = position - Double(lower)
        return sorted[lower] * (1 - weight) + sorted[upper] * weight
    }
}
