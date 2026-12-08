import SwiftUI

struct SettingsToggleControl: View {
    let title: String
    @Binding var isOn: Bool
    let onChange: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(title)
                .font(AppFont.medium(16))
                .foregroundStyle(AppPalette.textMain)

            AOSPSwitch(isOn: $isOn, onChange: onChange)
        }
    }
}
