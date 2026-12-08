# DisplayPipeline

UI-independent library behind the display windows of CarMedia Emulator. It talks to the
Android Emulator gRPC control API (`EmulatorControlAPI`) and hands the app ready-to-show
frames and an ordered input channel. Everything here is testable without a window.

## Components

| File | Responsibility |
|---|---|
| `EmulatorDiscovery.swift` | Finds the running emulator behind an ADB serial through its discovery file (`~/Library/Caches/TemporaryItems/avd/running/pid_<pid>.ini`): gRPC port, jwks directory, pid liveness. |
| `EmulatorCredentials.swift` | Ephemeral P-256 key per process; publishes the public JWK set into the emulator's jwks directory, waits for `active.jwk` to list it, signs short-lived ES256 JWTs (`iss=android-studio`, no `typ` header). Unregisters on close. |
| `EmulatorConnection.swift` | One persistent plaintext gRPC channel to `127.0.0.1:<grpc.port>` shared by all displays, bearer token per call, 64 MB receive limit. |
| `FrameSource.swift` | `FrameSource`/`TouchSink` protocols; `GRPCFrameSource` (`streamScreenshot`, RGBA8888, gRPC or MMAP transport); `GRPCTouchSink` (ordered `streamInputEvent` with unary fallback, display-scoped Back via `AndroidEvent`). |
| `SharedFrameRegion.swift` | Client-owned POSIX shared memory for the MMAP transport; unlinked on teardown. Needs the C shim for `shm_open`. |
| `DisplayFrameSession.swift` | One display's subscription: copies each frame into a pooled `IOSurface`, skips byte-identical frames, keeps only the newest pending frame, restarts on resize, retries its own stream with backoff. |
| `FrameSurfacePool.swift` | Small pool of BGRA `IOSurface`s (RGBA→BGRA swizzle during the copy) so a frame being composited is never overwritten. |
| `FrameMailbox.swift` | `LatestValueMailbox`: at most one pending item, newest wins. |
| `DisplayGeometry.swift` | View ↔ Android pixel mapping with bezel and letterboxing; transport frame size from backing scale. |
| `TouchGesture.swift` | Pure gesture state machine (`began`/`moved`/`ended`/`cancelled`) and coalescing queue. |
| `TouchInputRouter.swift` | Async, ordered delivery of gesture samples to a `TouchSink`; only one `moved` ever waits. |
| `DisplayDiagnostics.swift` | Monotonic timestamps per frame and percentile summaries (fps, intervals, frame age). |

## Emulator facts the code relies on

- The emulator (35.6.11) requires a JWT signed by a key from its jwks directory; the
  static `grpc.token` from the discovery file is accepted but the call then never returns.
- `streamScreenshot` scales every display into the **main display's aspect ratio**, HUD
  included, so the presenter stretches frames into the display's native-aspect rect.
- The source always sends explicit frame dimensions for MMAP compatibility.
- The emulator keeps re-sending the last frame of a static display while another display
  animates; the session's content hash drops those duplicates before any copy.
- `sendTouch`/`streamInputEvent` honour `display`; `KeyboardEvent` does not, which is why
  Back is sent as an `AndroidEvent` (EV_KEY 158) with the display id.

## Tools

- `displayprobe` (executable target): `status`, `snapshot`, `stream`, `tap`, `drag`,
  `latency`, `surface` — measurements against a live emulator.
- App harness (Debug or `-Xswiftc -DHARNESS`): `CARMEDIA_DISPLAY_HARNESS=1` opens real
  display windows without opening the launcher; `CARMEDIA_DISPLAY_DIAGNOSTICS=1` logs aggregate
  timing only; `CARMEDIA_DISPLAY_NO_PAUSE=1` ignores occlusion for headless runs;
  `CARMEDIA_HARNESS_CYCLES=N` cycles the driver window.

Regenerate the gRPC bindings after an SDK update with `apps/CarMediaEmulator/scripts/generate-emulator-api.sh`.
