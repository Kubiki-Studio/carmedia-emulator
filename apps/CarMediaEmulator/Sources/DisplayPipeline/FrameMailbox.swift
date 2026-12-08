import Foundation

/// Holds at most one pending item, replacing older pending items with newer ones.
///
/// Used between the frame receiver and the presenter so that a slow consumer sees the
/// newest frame instead of a growing backlog of stale ones.
public final class LatestValueMailbox<Value>: @unchecked Sendable {
    private let lock = NSLock()
    private var pending: Value?
    private(set) public var replacedCount = 0
    private(set) public var acceptedCount = 0

    public init() {}

    /// Stores `value`; returns `true` when the mailbox was empty before this call.
    @discardableResult
    public func post(_ value: Value) -> Bool {
        lock.lock()
        defer { lock.unlock() }
        let wasEmpty = pending == nil
        if !wasEmpty { replacedCount += 1 }
        acceptedCount += 1
        pending = value
        return wasEmpty
    }

    public func take() -> Value? {
        lock.lock()
        defer { lock.unlock() }
        let value = pending
        pending = nil
        return value
    }

    public var isEmpty: Bool {
        lock.lock()
        defer { lock.unlock() }
        return pending == nil
    }

    public func removeAll() {
        lock.lock()
        pending = nil
        lock.unlock()
    }
}
