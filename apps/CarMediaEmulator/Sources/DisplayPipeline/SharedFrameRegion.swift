import Darwin
import DisplayPipelineShim
import Foundation

/// A POSIX shared-memory region the emulator writes frames into (`ImageTransport.MMAP`).
///
/// The client owns the region: it is created here, handed to the emulator by name and
/// unlinked when the session ends, so a crashed session never leaks a named object.
public final class SharedFrameRegion: @unchecked Sendable {
    public let name: String
    public let size: Int
    public let base: UnsafeMutableRawPointer
    private var descriptor: Int32
    private let lock = NSLock()
    private var unlinked = false

    public enum Error: Swift.Error, LocalizedError {
        case create(String, Int32)
        case map(String, Int32)

        public var errorDescription: String? {
            switch self {
            case let .create(name, code): return "shm_open(\(name)) failed: \(String(cString: strerror(code)))"
            case let .map(name, code): return "mmap(\(name)) failed: \(String(cString: strerror(code)))"
            }
        }
    }

    /// - Parameter size: byte size; rounded up to the page size.
    public init(display: Int, size: Int) throws {
        // macOS limits POSIX shm names to 31 characters including the leading slash.
        let suffix = String(UInt32.random(in: 0...UInt32.max), radix: 36)
        name = "/cme\(display)-\(getpid())-\(suffix)"
        let page = Int(getpagesize())
        self.size = (size + page - 1) / page * page
        shm_unlink(name)
        descriptor = cme_shm_open(name, O_CREAT | O_EXCL | O_RDWR, 0o600)
        guard descriptor >= 0 else { throw Error.create(name, errno) }
        guard ftruncate(descriptor, off_t(self.size)) == 0 else {
            let code = errno
            close(descriptor)
            shm_unlink(name)
            throw Error.create(name, code)
        }
        guard let pointer = mmap(nil, self.size, PROT_READ | PROT_WRITE, MAP_SHARED, descriptor, 0),
              pointer != MAP_FAILED else {
            let code = errno
            close(descriptor)
            shm_unlink(name)
            throw Error.map(name, code)
        }
        base = pointer
        memset(base, 0, self.size)
    }

    deinit {
        munmap(base, size)
        if descriptor >= 0 { close(descriptor) }
        unlink()
    }

    /// Removes the name so no other process can open the region again. The mapping stays valid.
    public func unlink() {
        lock.lock()
        defer { lock.unlock() }
        guard !unlinked else { return }
        unlinked = true
        shm_unlink(name)
    }
}
