import SwiftUI

struct AOSPSwitch: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Binding var isOn: Bool
    let onChange: () -> Void

    var body: some View {
        Button {
            withAnimation(reduceMotion ? nil : AppMotion.selection) {
                isOn.toggle()
                onChange()
            }
        } label: {
            RoundedRectangle(cornerRadius: 10, style: .continuous)
                .fill(isOn ? AppPalette.selectorSelected : AppPalette.buttonSecondary)
                .frame(width: 86, height: 50)
                .overlay(alignment: isOn ? .trailing : .leading) {
                    Capsule()
                        .fill(isOn ? Color.white : AppPalette.textSecondary)
                        .frame(width: 6, height: 30)
                        .padding(.horizontal, 15)
                }
                .animation(reduceMotion ? nil : AppMotion.selection, value: isOn)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(isOn ? "Включено" : "Выключено")
    }
}
