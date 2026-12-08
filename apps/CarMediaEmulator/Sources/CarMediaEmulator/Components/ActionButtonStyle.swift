import SwiftUI

struct ActionButtonStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(AppFont.bold(15))
            .foregroundStyle(AppPalette.buttonActionText)
            .padding(.horizontal, 18)
            .frame(height: 46)
            .background(AppPalette.buttonAction.opacity(configuration.isPressed ? 0.72 : 1))
            .clipShape(RoundedRectangle(cornerRadius: 12))
    }
}
