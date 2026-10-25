// Read-only: prints today's and tomorrow's events, fields separated by 0x1f and records by 0x1e (see icloud.py).
import EventKit
import Foundation

let store = EKEventStore()
let sem = DispatchSemaphore(value: 0)
var granted = false
store.requestFullAccessToEvents { ok, _ in granted = ok; sem.signal() }
if sem.wait(timeout: .now() + 30) == .timedOut || !granted {
    FileHandle.standardError.write("Accès complet au calendrier refusé : Réglages Système → Confidentialité et sécurité → Calendriers.\n".data(using: .utf8)!)
    exit(1)
}
let fmt = DateFormatter()
fmt.locale = Locale(identifier: "fr_FR")
fmt.dateFormat = "EEEE d MMMM yyyy 'à' HH:mm"
let start = Calendar.current.startOfDay(for: Date())
let events = store.events(matching: store.predicateForEvents(withStart: start, end: start.addingTimeInterval(172_800), calendars: nil))
// First and last day an event covers, as yyyy-MM-dd: an event that began before today (a trip, a leave) still belongs to today.
let dayFmt = DateFormatter()
dayFmt.locale = Locale(identifier: "en_US_POSIX")
dayFmt.dateFormat = "yyyy-MM-dd"
for e in events.sorted(by: { $0.startDate < $1.startDate }) {
    let end = e.isAllDay ? "journée entière" : fmt.string(from: e.endDate)
    let first = dayFmt.string(from: e.startDate)
    let last = max(first, dayFmt.string(from: e.endDate.addingTimeInterval(-1)))  // ending exactly at midnight does not touch the next day
    print([e.title ?? "(sans titre)", fmt.string(from: e.startDate), end, e.calendar.title, first, last].joined(separator: "\u{1f}"), terminator: "\u{1e}")
}
