import SwiftUI

private struct CardSurfaceModifier: ViewModifier {
    let fill: Color
    let cornerRadius: CGFloat

    func body(content: Content) -> some View {
        content
            .background(fill)
            .clipShape(RoundedRectangle(cornerRadius: cornerRadius, style: .continuous))
            .overlay {
                RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                    .stroke(AppPalette.cardBorder, lineWidth: 0.5)
            }
    }
}

extension View {
    func cardSurface(
        fill: Color = AppPalette.secondary,
        cornerRadius: CGFloat = 18
    ) -> some View {
        modifier(CardSurfaceModifier(fill: fill, cornerRadius: cornerRadius))
    }
}
