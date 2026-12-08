import Foundation
import SwiftUI

struct AOSPDateTimePicker: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Binding var selection: Date
    @State private var displayedMonth: Date

    init(selection: Binding<Date>) {
        _selection = selection
        _displayedMonth = State(initialValue: selection.wrappedValue)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            monthHeader
            weekdayHeader
            calendarGrid
            timeControls
        }
        .padding(18)
        .frame(width: 420)
        .cardSurface(fill: AppPalette.secondary.opacity(0.78), cornerRadius: 16)
        .onChange(of: selection) { newValue in
            guard !calendar.isDate(newValue, equalTo: displayedMonth, toGranularity: .month) else { return }
            displayedMonth = newValue
        }
    }

    private var monthHeader: some View {
        HStack(spacing: 12) {
            Text(monthTitle)
                .font(AppFont.bold(18))
                .foregroundStyle(AppPalette.textMain)
                .textCase(nil)

            Spacer()

            monthButton(systemName: "chevron.left", offset: -1)
            monthButton(systemName: "chevron.right", offset: 1)
        }
    }

    private var weekdayHeader: some View {
        LazyVGrid(columns: columns, spacing: 0) {
            ForEach(["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"], id: \.self) { weekday in
                Text(weekday)
                    .font(AppFont.medium(12))
                    .foregroundStyle(AppPalette.textSecondary)
                    .frame(maxWidth: .infinity)
            }
        }
    }

    private var calendarGrid: some View {
        LazyVGrid(columns: columns, spacing: 6) {
            ForEach(Array(monthDates.enumerated()), id: \.offset) { _, date in
                if let date {
                    CalendarDayButton(
                        day: calendar.component(.day, from: date),
                        isSelected: calendar.isDate(date, inSameDayAs: selection),
                        isToday: calendar.isDateInToday(date)
                    ) {
                        withAnimation(reduceMotion ? nil : AppMotion.selection) {
                            selectDay(date)
                        }
                    }
                } else {
                    Color.clear.frame(height: 38)
                }
            }
        }
    }

    private var timeControls: some View {
        HStack(alignment: .bottom, spacing: 12) {
            Text("Время")
                .font(AppFont.medium(16))
                .foregroundStyle(AppPalette.textMain)
                .padding(.bottom, 13)

            Spacer(minLength: 12)

            TimeValueStepper(
                title: "Часы",
                value: calendar.component(.hour, from: selection),
                decrease: { adjustTime(.hour, by: -1) },
                increase: { adjustTime(.hour, by: 1) }
            )

            Text(":")
                .font(AppFont.bold(18))
                .foregroundStyle(AppPalette.textSecondary)
                .padding(.bottom, 13)

            TimeValueStepper(
                title: "Минуты",
                value: calendar.component(.minute, from: selection),
                decrease: { adjustTime(.minute, by: -1) },
                increase: { adjustTime(.minute, by: 1) }
            )
        }
    }

    private func monthButton(systemName: String, offset: Int) -> some View {
        Button {
            withAnimation(reduceMotion ? nil : AppMotion.content) {
                displayedMonth = calendar.date(byAdding: .month, value: offset, to: displayedMonth) ?? displayedMonth
            }
        } label: {
            Image(systemName: systemName)
                .font(.system(size: 12, weight: .bold))
                .foregroundStyle(AppPalette.textMain)
                .frame(width: 34, height: 34)
                .background(AppPalette.tertiary)
                .clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
                .contentShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
        }
        .buttonStyle(.plain)
    }

    private var columns: [GridItem] {
        Array(repeating: GridItem(.flexible(), spacing: 6), count: 7)
    }

    private var monthDates: [Date?] {
        guard let interval = calendar.dateInterval(of: .month, for: displayedMonth),
              let days = calendar.range(of: .day, in: .month, for: displayedMonth) else {
            return []
        }

        let firstWeekday = calendar.component(.weekday, from: interval.start)
        let leadingEmptyDays = (firstWeekday - calendar.firstWeekday + 7) % 7
        let dates = days.compactMap { day in
            calendar.date(byAdding: .day, value: day - 1, to: interval.start)
        }
        return Array(repeating: nil, count: leadingEmptyDays) + dates.map(Optional.some)
    }

    private var monthTitle: String {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "ru_RU")
        formatter.dateFormat = "LLLL yyyy"
        return formatter.string(from: displayedMonth).capitalized(with: formatter.locale)
    }

    private var calendar: Calendar {
        var value = Calendar(identifier: .gregorian)
        value.locale = Locale(identifier: "ru_RU")
        value.firstWeekday = 2
        return value
    }

    private func selectDay(_ date: Date) {
        let dateComponents = calendar.dateComponents([.year, .month, .day], from: date)
        let timeComponents = calendar.dateComponents([.hour, .minute, .second], from: selection)
        var merged = DateComponents()
        merged.year = dateComponents.year
        merged.month = dateComponents.month
        merged.day = dateComponents.day
        merged.hour = timeComponents.hour
        merged.minute = timeComponents.minute
        merged.second = timeComponents.second
        selection = calendar.date(from: merged) ?? date
    }

    private func adjustTime(_ component: Calendar.Component, by amount: Int) {
        withAnimation(reduceMotion ? nil : AppMotion.slider) {
            selection = calendar.date(byAdding: component, value: amount, to: selection) ?? selection
        }
    }
}
