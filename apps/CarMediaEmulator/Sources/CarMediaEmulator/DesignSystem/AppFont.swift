import SwiftUI

enum AppFont {
    static func regular(_ size: CGFloat) -> Font { .system(size: size) }
    static func medium(_ size: CGFloat) -> Font { .system(size: size, weight: .medium) }
    static func bold(_ size: CGFloat) -> Font { .system(size: size, weight: .bold) }
}
