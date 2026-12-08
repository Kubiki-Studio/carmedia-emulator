import AppKit
import SwiftUI

/// Сплошной фон окна. Материал «стекла» убран: он делал окно прозрачным
/// и показывал рабочий стол сквозь интерфейс.
struct AppWindowBackground: View {
    var body: some View {
        AppPalette.background
            .ignoresSafeArea()
            .background(OpaqueWindow())
    }
}

private struct OpaqueWindow: NSViewRepresentable {
    func makeNSView(context: Context) -> NSView {
        let view = NSView()
        apply(to: view)
        return view
    }

    func updateNSView(_ view: NSView, context: Context) {
        apply(to: view)
    }

    private func apply(to view: NSView) {
        DispatchQueue.main.async {
            guard let window = view.window else { return }
            window.isOpaque = true
            window.backgroundColor = NSColor(name: nil) { appearance in
                let dark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
                if dark {
                    return NSColor(srgbRed: 16 / 255, green: 16 / 255, blue: 16 / 255, alpha: 1)
                }
                return NSColor(srgbRed: 208 / 255, green: 216 / 255, blue: 227 / 255, alpha: 1)
            }
        }
    }
}
