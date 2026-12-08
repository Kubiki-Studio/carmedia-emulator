import SwiftUI

struct CarMediaMark: View {
    var size: CGFloat = 32
    var tint: Color?

    var body: some View {
        Image(systemName: "car.side.fill")
            .font(.system(size: size * 0.72, weight: .semibold))
            .foregroundStyle(tint ?? AppPalette.brand)
            .frame(width: size, height: size)
            .accessibilityHidden(true)
    }
}
