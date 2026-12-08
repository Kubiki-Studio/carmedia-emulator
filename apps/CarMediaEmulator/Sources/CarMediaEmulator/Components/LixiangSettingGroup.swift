import SwiftUI

struct LixiangSettingGroup<Content: View>: View {
    let title: String
    let description: String?
    let content: Content

    init(
        title: String,
        description: String? = nil,
        @ViewBuilder content: () -> Content
    ) {
        self.title = title
        self.description = description
        self.content = content()
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(title)
                .font(AppFont.medium(17))
                .foregroundStyle(AppPalette.textMain)

            content
                .padding(.top, 13)

            if let description, !description.isEmpty {
                Text(description)
                    .settingsDescription()
            }
        }
    }
}
