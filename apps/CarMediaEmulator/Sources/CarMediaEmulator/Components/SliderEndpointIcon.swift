import SwiftUI

struct SliderEndpointIcon: View {
    let systemName: String?

    var body: some View {
        Group {
            if let systemName {
                Image(systemName: systemName)
                    .font(.system(size: 18, weight: .medium))
                    .foregroundStyle(AppPalette.sliderValueText)
            }
        }
        .frame(width: 56, height: 64)
        .accessibilityHidden(true)
    }
}
