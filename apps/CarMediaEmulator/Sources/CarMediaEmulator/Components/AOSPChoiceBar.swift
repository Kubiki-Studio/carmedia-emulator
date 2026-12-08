import SwiftUI

struct AOSPChoiceBar<Option: Hashable>: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    let options: [Option]
    @Binding var selection: Option
    let title: (Option) -> String
    let onSelect: (Option) -> Void
    @Namespace private var selectionIndicator

    var body: some View {
        HStack(spacing: 4) {
            ForEach(options, id: \.self) { option in
                Button {
                    withAnimation(reduceMotion ? nil : AppMotion.selection) {
                        selection = option
                        onSelect(option)
                    }
                } label: {
                    Text(title(option))
                        .font(AppFont.medium(16))
                        .foregroundStyle(selection == option ? AppPalette.selectorSelectedText : AppPalette.textSecondary)
                        .frame(maxWidth: .infinity)
                        .frame(height: 50)
                        .background {
                            if selection == option {
                                RoundedRectangle(cornerRadius: 8, style: .continuous)
                                    .fill(AppPalette.selectorSelected)
                                    .matchedGeometryEffect(id: "aosp-choice-selection", in: selectionIndicator)
                            }
                        }
                        .contentShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
                }
                .buttonStyle(.plain)
            }
        }
        .padding(4)
        .background(AppPalette.secondary)
        .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
        .frame(maxWidth: 680)
    }
}
