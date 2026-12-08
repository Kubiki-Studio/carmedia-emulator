import SwiftUI

struct CalendarDayButton: View {
    let day: Int
    let isSelected: Bool
    let isToday: Bool
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Text(String(day))
                .font(isSelected ? AppFont.bold(14) : AppFont.medium(14))
                .foregroundStyle(isSelected ? AppPalette.selectorSelectedText : AppPalette.textMain)
                .frame(maxWidth: .infinity)
                .frame(height: 38)
                .background {
                    if isSelected {
                        RoundedRectangle(cornerRadius: 8, style: .continuous)
                            .fill(AppPalette.selectorSelected)
                    } else if isToday {
                        RoundedRectangle(cornerRadius: 8, style: .continuous)
                            .fill(AppPalette.tertiary)
                    }
                }
                .overlay {
                    if isToday && !isSelected {
                        RoundedRectangle(cornerRadius: 8, style: .continuous)
                            .stroke(AppPalette.cardBorder, lineWidth: 0.5)
                    }
                }
                .contentShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
        }
        .buttonStyle(.plain)
        .accessibilityLabel("\(day)")
        .accessibilityAddTraits(isSelected ? .isSelected : [])
    }
}
