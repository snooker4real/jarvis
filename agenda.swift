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
for e in events.sorted(by: { $0.startDate < $1.startDate }) {
    let end = e.isAllDay ? "journée entière" : fmt.string(from: e.endDate)
    print([e.title ?? "(sans titre)", fmt.string(from: e.startDate), end, e.calendar.title].joined(separator: "\u{1f}"), terminator: "\u{1e}")
}
