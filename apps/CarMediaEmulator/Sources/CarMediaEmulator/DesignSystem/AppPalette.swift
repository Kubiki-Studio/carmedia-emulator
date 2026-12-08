import AppKit
import SwiftUI

enum AppPalette {
    // Точные темы CarMedia_MobileApp/src/theme/light.ts и dark.ts.
    static let primary = adaptive(light: 0xD0D8E3, dark: 0x101010)
    static let secondary = adaptive(light: 0xE6EBF2, dark: 0x1B1C1E)
    static let tertiary = adaptive(light: 0xEBEFF4, dark: 0x222326)
    static let textMain = adaptive(light: 0x353A44, dark: 0xE9E9E9)
    static let textSecondary = adaptive(light: 0x676D79, dark: 0x878787)
    static let textTertiary = adaptive(light: 0xEBEFF4, dark: 0x101010)
    static let buttonSecondary = adaptive(light: 0xC4CDDA, dark: 0x222326)
    static let buttonAction = adaptive(light: 0x353A44, dark: 0xE9E9E9)
    static let buttonActionText = adaptive(light: 0xEBEFF4, dark: 0x353A44)
    static let buttonActive = adaptive(light: 0x676D79, dark: 0x222326)
    static let buttonActiveText = adaptive(light: 0xEBEFF4, dark: 0xE9E9E9)
    static let selectorSelected = Color(red: 22 / 255, green: 119 / 255, blue: 1)
    static let selectorSelectedText = Color.white
    static let controlAccent = adaptive(light: 0x676D79, dark: 0xE9E9E9)
    static let sliderTrack = adaptive(light: 0xC4CDDA, dark: 0x222326)
    static let sliderFill = adaptive(light: 0x8C96A4, dark: 0x555A64)
    static let sliderValueSurface = adaptive(light: 0x676D79, dark: 0x656A74)
    static let sliderValueText = adaptive(light: 0xF3F5F8, dark: 0xF0F0F0)
    static let cardBorder = adaptive(light: 0xAEB8C5, dark: 0x303136)
    static let developerMark = Color(red: 233 / 255, green: 233 / 255, blue: 233 / 255)
    static let brand = Color(red: 183 / 255, green: 62 / 255, blue: 47 / 255)
    static let green = Color(red: 0.071, green: 0.596, blue: 0.298)
    static let red = Color(red: 0.831, green: 0.153, blue: 0.153)

    // Совместимые имена для окон дисплеев и системных состояний.
    static let background = primary
    static let surface = tertiary
    static let surfaceMuted = secondary
    static let border = buttonSecondary
    static let text = textMain
    static let secondaryText = textSecondary
    static let orange = brand

    private static func adaptive(light: UInt32, dark: UInt32) -> Color {
        Color(nsColor: NSColor(name: nil) { appearance in
            let value = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua ? dark : light
            return NSColor(
                red: CGFloat((value >> 16) & 0xff) / 255,
                green: CGFloat((value >> 8) & 0xff) / 255,
                blue: CGFloat(value & 0xff) / 255,
                alpha: 1
            )
        })
    }
}
