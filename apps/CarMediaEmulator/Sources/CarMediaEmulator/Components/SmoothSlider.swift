import SwiftUI

struct SmoothSlider: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Binding var value: Double
    let range: ClosedRange<Double>
    let step: Double
    let formattedValue: String
    let style: AOSPValueSliderStyle
    let leadingSystemImage: String?
    let trailingSystemImage: String?
    let onCommit: () -> Void

    @State private var isDragging = false

    private let thumbWidth: CGFloat = 104
    private let thumbHeight: CGFloat = 52
    private let trackHeight: CGFloat = 64
    private let filledValueWidth: CGFloat = 72
    private let filledValueInset: CGFloat = 20

    var body: some View {
        GeometryReader { proxy in
            let width = max(thumbWidth, proxy.size.width)
            let thumbTravelWidth = max(1, width - thumbWidth)
            let thumbOffset = thumbTravelWidth * progress
            let fillWidth = width * progress
            let maximumFilledValueOffset = max(
                filledValueInset,
                width - filledValueWidth - filledValueInset
            )
            let filledValueOffset = min(
                maximumFilledValueOffset,
                max(filledValueInset, fillWidth - filledValueWidth - filledValueInset)
            )

            ZStack(alignment: .leading) {
                RoundedRectangle(cornerRadius: 14, style: .continuous)
                    .fill(AppPalette.sliderTrack)
                    .frame(width: width, height: trackHeight)

                if style == .filled {
                    Rectangle()
                        .fill(AppPalette.sliderFill)
                        .frame(width: fillWidth, height: trackHeight)

                    filledValueLabel
                        .foregroundStyle(progress > 0.16 ? AppPalette.sliderValueText : AppPalette.textMain)
                        .offset(x: filledValueOffset)
                } else {
                    HStack(spacing: 0) {
                        SliderEndpointIcon(systemName: leadingSystemImage)
                        Spacer(minLength: 0)
                        SliderEndpointIcon(systemName: trailingSystemImage)
                    }
                    .frame(width: width, height: trackHeight)

                    RoundedRectangle(cornerRadius: 11, style: .continuous)
                        .fill(AppPalette.sliderValueSurface)
                        .frame(width: thumbWidth, height: thumbHeight)
                        .overlay {
                            valueLabel()
                                .foregroundStyle(AppPalette.sliderValueText)
                        }
                        .offset(x: thumbOffset)
                }
            }
            .frame(maxHeight: .infinity)
            .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
            .overlay {
                RoundedRectangle(cornerRadius: 14, style: .continuous)
                    .stroke(AppPalette.cardBorder, lineWidth: 0.5)
            }
            .animation(reduceMotion || isDragging ? nil : AppMotion.slider, value: progress)
            .contentShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
            .gesture(
                DragGesture(minimumDistance: 0)
                    .onChanged { drag in
                        isDragging = true
                        updateValue(at: drag.location.x, width: width)
                    }
                    .onEnded { drag in
                        updateValue(at: drag.location.x, width: width)
                        isDragging = false
                        onCommit()
                    }
            )
        }
        .frame(height: trackHeight)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Значение")
        .accessibilityValue(formattedValue)
        .accessibilityAdjustableAction { direction in
            switch direction {
            case .increment:
                adjust(by: step)
            case .decrement:
                adjust(by: -step)
            @unknown default:
                return
            }
            onCommit()
        }
    }

    private var progress: CGFloat {
        let distance = range.upperBound - range.lowerBound
        guard distance > 0 else { return 0 }
        return CGFloat(min(max((value - range.lowerBound) / distance, 0), 1))
    }

    private func valueLabel(alignment: Alignment = .center) -> some View {
        Text(formattedValue)
            .font(AppFont.bold(15))
            .monospacedDigit()
            .lineLimit(1)
            .minimumScaleFactor(0.8)
            .padding(.horizontal, 8)
            .frame(width: thumbWidth, height: thumbHeight, alignment: alignment)
            .contentTransition(.numericText())
    }

    private var filledValueLabel: some View {
        Text(formattedValue)
            .font(AppFont.bold(15))
            .monospacedDigit()
            .lineLimit(1)
            .minimumScaleFactor(0.8)
            .frame(width: filledValueWidth, height: thumbHeight)
            .contentTransition(.numericText())
    }

    private func updateValue(at location: CGFloat, width: CGFloat) {
        let relative: CGFloat
        switch style {
        case .thumb:
            let travelWidth = max(1, width - thumbWidth)
            relative = min(max((location - thumbWidth / 2) / travelWidth, 0), 1)
        case .filled:
            relative = min(max(location / width, 0), 1)
        }
        let rawValue = range.lowerBound + Double(relative) * (range.upperBound - range.lowerBound)
        let steppedValue = range.lowerBound + ((rawValue - range.lowerBound) / step).rounded() * step
        value = min(max(steppedValue, range.lowerBound), range.upperBound)
    }

    private func adjust(by offset: Double) {
        value = min(max(value + offset, range.lowerBound), range.upperBound)
    }
}
