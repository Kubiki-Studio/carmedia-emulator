import SwiftUI

enum AOSPValueSliderStyle {
    case thumb
    case filled
}

struct AOSPValueSlider: View {
    @Binding var value: Double
    let range: ClosedRange<Double>
    let step: Double
    let formattedValue: String
    var style: AOSPValueSliderStyle = .thumb
    var leadingSystemImage: String? = nil
    var trailingSystemImage: String? = nil
    let onCommit: () -> Void

    var body: some View {
        SmoothSlider(
            value: $value,
            range: range,
            step: step,
            formattedValue: formattedValue,
            style: style,
            leadingSystemImage: leadingSystemImage,
            trailingSystemImage: trailingSystemImage,
            onCommit: onCommit
        )
        .frame(maxWidth: 340)
    }
}
