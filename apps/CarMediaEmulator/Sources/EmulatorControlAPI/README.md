# EmulatorControlAPI

Swift bindings for the Android Emulator gRPC control service
(`android.emulation.control.EmulatorController`).

`emulator_controller.pb.swift` and `emulator_controller.grpc.swift` are generated from
`Proto/emulator_controller.proto`, which is a verbatim copy of
`$ANDROID_SDK_ROOT/emulator/lib/emulator_controller.proto` (emulator 35.6.11).

Regenerate from the repository root after updating the SDK:

```bash
./apps/CarMediaEmulator/scripts/generate-emulator-api.sh
```

The generated files are committed so that the app and packaging script build without `protoc`.
