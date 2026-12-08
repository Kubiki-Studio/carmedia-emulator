import SwiftUI

extension View {
    func settingsDescription(paddingTop: CGFloat = 9) -> some View {
        font(AppFont.regular(13))
            .foregroundStyle(AppPalette.textSecondary)
            .fixedSize(horizontal: false, vertical: true)
            .padding(.top, paddingTop)
            .frame(maxWidth: 620, alignment: .leading)
    }
}
