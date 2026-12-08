import SwiftUI

enum AppMotion {
    static let selection = Animation.timingCurve(0.22, 1, 0.36, 1, duration: 0.24)
    static let content = Animation.timingCurve(0.25, 1, 0.5, 1, duration: 0.20)
    static let slider = Animation.timingCurve(0.25, 1, 0.5, 1, duration: 0.12)
}
