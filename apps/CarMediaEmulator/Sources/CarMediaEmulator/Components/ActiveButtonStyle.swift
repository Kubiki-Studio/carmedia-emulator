import SwiftUI

struct ActiveButtonStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(AppFont.bold(15))
            .foregroundStyle(AppPalette.buttonActiveText)
            .padding(.horizontal, 18)
            .frame(height: 46)
            .background(AppPalette.buttonActive.opacity(configuration.isPressed ? 0.72 : 1))
            .clipShape(RoundedRectangle(cornerRadius: 12))
    }
}
