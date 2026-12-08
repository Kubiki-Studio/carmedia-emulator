import SwiftUI

struct TimeValueStepper: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    let title: String
    let value: Int
    let decrease: () -> Void
    let increase: () -> Void

    var body: some View {
        VStack(spacing: 6) {
            Text(title)
                .font(AppFont.regular(11))
                .foregroundStyle(AppPalette.textSecondary)

            HStack(spacing: 0) {
                stepButton(systemName: "minus", action: decrease)

                Text(String(format: "%02d", value))
                    .font(AppFont.bold(16))
                    .foregroundStyle(AppPalette.textMain)
                    .monospacedDigit()
                    .frame(width: 36)
                    .contentTransition(.numericText())
                    .animation(reduceMotion ? nil : AppMotion.slider, value: value)

                stepButton(systemName: "plus", action: increase)
            }
            .frame(height: 44)
            .background(AppPalette.tertiary)
            .clipShape(RoundedRectangle(cornerRadius: 9, style: .continuous))
        }
    }

    private func stepButton(systemName: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: systemName)
                .font(.system(size: 11, weight: .bold))
                .foregroundStyle(AppPalette.textSecondary)
                .frame(width: 32, height: 44)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }
}
