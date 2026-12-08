import SwiftUI

struct SidebarButton: View {
    let title: String
    let isSelected: Bool
    let selectionNamespace: Namespace.ID
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Text(title)
                .font(isSelected ? AppFont.bold(18) : AppFont.medium(18))
                .foregroundStyle(isSelected ? AppPalette.textMain : AppPalette.textSecondary)
                .multilineTextAlignment(.leading)
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, 18)
                .frame(height: 62)
                .background {
                    if isSelected {
                        RoundedRectangle(cornerRadius: 14, style: .continuous)
                            .fill(AppPalette.tertiary)
                            .overlay {
                                RoundedRectangle(cornerRadius: 14, style: .continuous)
                                    .stroke(AppPalette.cardBorder, lineWidth: 0.5)
                            }
                            .matchedGeometryEffect(id: "launcher-sidebar-selection", in: selectionNamespace)
                    }
                }
                .contentShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
        }
        .buttonStyle(.plain)
    }
}
