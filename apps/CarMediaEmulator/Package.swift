// swift-tools-version: 5.9

import PackageDescription

let package = Package(
    name: "CarMediaEmulator",
    platforms: [.macOS(.v13)],
    products: [
        .executable(name: "CarMediaEmulator", targets: ["CarMediaEmulator"]),
        .executable(name: "displayprobe", targets: ["displayprobe"]),
        .library(name: "DisplayPipeline", targets: ["DisplayPipeline"]),
    ],
    dependencies: [
        .package(url: "https://github.com/grpc/grpc-swift.git", from: "1.23.0"),
        .package(url: "https://github.com/apple/swift-protobuf.git", from: "1.28.0"),
        // Already in the graph through grpc-swift; declared directly so the MCP server
        // can import the HTTP/1.1 codec without pulling in anything new.
        .package(url: "https://github.com/apple/swift-nio.git", from: "2.102.0"),
    ],
    targets: [
        // Swift bindings for the Android Emulator gRPC control API
        // (generated from the SDK's emulator_controller.proto, see Sources/EmulatorControlAPI/README.md).
        .target(
            name: "EmulatorControlAPI",
            dependencies: [
                .product(name: "GRPC", package: "grpc-swift"),
                .product(name: "SwiftProtobuf", package: "swift-protobuf"),
            ]
        ),
        // Emulator connection, per-display frame sessions, native surfaces,
        // touch routing and diagnostics. UI-independent and testable.
        .target(name: "DisplayPipelineShim"),
        .target(
            name: "DisplayPipeline",
            dependencies: [
                "EmulatorControlAPI",
                "DisplayPipelineShim",
                .product(name: "GRPC", package: "grpc-swift"),
            ],
            linkerSettings: [
                .linkedFramework("IOSurface"),
                .linkedFramework("CryptoKit"),
            ]
        ),
        // Local MCP server for AI agents: JSON-RPC/MCP over HTTP on loopback, a curated
        // tool set (screenshots, input, install, logcat, vehicle signals) and the security
        // layer (bearer token, Host/Origin checks, bounded inputs). UI-independent and testable;
        // the app supplies the side effects through `MCPHost`.
        .target(
            name: "EmulatorMCP",
            dependencies: [
                .product(name: "NIOCore", package: "swift-nio"),
                .product(name: "NIOPosix", package: "swift-nio"),
                .product(name: "NIOHTTP1", package: "swift-nio"),
            ],
            linkerSettings: [
                .linkedFramework("ImageIO"),
                .linkedFramework("CoreGraphics"),
                .linkedFramework("Security"),
            ]
        ),
        .executableTarget(
            name: "CarMediaEmulator",
            dependencies: ["DisplayPipeline", "EmulatorMCP"],
            linkerSettings: [
                .linkedFramework("AppKit"),
                .linkedFramework("ImageIO"),
            ]
        ),
        // Command-line diagnostics: measures the frame and input path against a live emulator.
        .executableTarget(
            name: "displayprobe",
            dependencies: ["DisplayPipeline"]
        ),
        .testTarget(
            name: "DisplayPipelineTests",
            dependencies: ["DisplayPipeline"]
        ),
        .testTarget(
            name: "EmulatorMCPTests",
            dependencies: ["EmulatorMCP"]
        ),
    ]
)
