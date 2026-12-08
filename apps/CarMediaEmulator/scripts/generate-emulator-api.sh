#!/bin/bash
# Regenerates Sources/EmulatorControlAPI from Proto/emulator_controller.proto.
# Requires protoc (brew install protobuf) and a resolved SwiftPM checkout (swift package resolve).
set -euo pipefail

PACKAGE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SDK="${ANDROID_SDK_ROOT:-$HOME/Library/Android/sdk}"
PROTO_INCLUDE="${PROTOBUF_INCLUDE:-/opt/homebrew/include}"

if [ "${1:-}" = "--sync-sdk" ]; then
    cp "$SDK/emulator/lib/emulator_controller.proto" "$PACKAGE/Proto/emulator_controller.proto"
fi

cd "$PACKAGE"
swift package resolve
SWIFT_PLUGIN=".build/checkouts/swift-protobuf/.build/release/protoc-gen-swift"
GRPC_PLUGIN=".build/checkouts/grpc-swift/.build/release/protoc-gen-grpc-swift"
[ -x "$SWIFT_PLUGIN" ] || swift build -c release --product protoc-gen-swift --package-path .build/checkouts/swift-protobuf
[ -x "$GRPC_PLUGIN" ] || swift build -c release --product protoc-gen-grpc-swift --package-path .build/checkouts/grpc-swift

protoc \
    --plugin=protoc-gen-swift="$SWIFT_PLUGIN" \
    --plugin=protoc-gen-grpc-swift="$GRPC_PLUGIN" \
    --proto_path=Proto \
    --proto_path="$PROTO_INCLUDE" \
    --swift_out=Sources/EmulatorControlAPI \
    --swift_opt=Visibility=Public \
    --grpc-swift_out=Sources/EmulatorControlAPI \
    --grpc-swift_opt=Visibility=Public,Server=false,Client=true \
    emulator_controller.proto
echo "Generated Sources/EmulatorControlAPI"
