// Answers Signal calls that involve a listed person, by pressing Signal's own buttons, and leaves
// a group call once everyone else has gone. It never turns the camera on.
//
// Arguments: the process id of the translator, the file listing callers, and a file that the
// translator creates once it is ready. No call is answered before that.
// It stops when the translator stops, so no call is answered without a translator.
// It reads names only from the bar of a ringing call, and never prints them.
// A group call's bar shows the group, the caller and up to two others: one listed name is enough.
import AppKit
import ApplicationServices

let signalID = "org.whispersystems.signal-desktop"
// Class names from Signal's own page. Group and video calls have the second button, which answers
// without video. The one that would turn the camera on, "accept-video", is never pressed.
let acceptClasses: Set = ["IncomingCallBar__button--accept-audio", "IncomingCallBar__button--accept-video-as-audio"]
let countClass = "CallControls__Status--ParticipantCount"
let leaveClass = "CallControls__JoinLeaveButton--hangup"
let barButton = "IncomingCallBar__button"

/// Decides when to leave a group call. `count` is the number of people in it, this Mac included.
struct Company {
    var met = false, answered = false
    var aloneSince: Date?

    mutating func shouldLeave(count: Int?, now: Date) -> Bool {
        guard let count, count < 2 else {
            if count != nil { met = true }
            aloneSince = nil
            return false
        }
        if aloneSince == nil { aloneSince = now }
        let alone = now.timeIntervalSince(aloneSince!)
        // A short wait covers a lost connection. If the others gave up before this Mac joined,
        // wait longer, and only if the helper answered: a person may be waiting for company.
        return met ? alone >= 10 : answered && alone >= 60
    }
}

func firstNumber(_ text: String) -> Int? {
    text.split { !$0.isNumber }.first.flatMap { digits in
        digits.reduce(0 as Int?) { sum, digit in
            guard let sum, let value = digit.wholeNumberValue else { return nil }
            return sum * 10 + value
        }
    }
}

func say(_ text: String) {
    print(text)
    fflush(stdout)
}

func value(_ element: AXUIElement, _ name: String) -> CFTypeRef? {
    var found: CFTypeRef?
    return AXUIElementCopyAttributeValue(element, name as CFString, &found) == .success ? found : nil
}

func children(_ element: AXUIElement) -> [AXUIElement] {
    value(element, kAXChildrenAttribute) as? [AXUIElement] ?? []
}

func classes(_ element: AXUIElement) -> [String] {
    value(element, "AXDOMClassList") as? [String] ?? []
}

func role(_ element: AXUIElement) -> String { value(element, kAXRoleAttribute) as? String ?? "" }

/// Breadth first, because the call bar is near the top of the page and messages are deep in it.
func search(_ roots: [AXUIElement], limit: Int, _ test: (AXUIElement) -> Bool) -> (AXUIElement?, Int) {
    var waiting = roots, next = 0
    while next < waiting.count && next < limit {
        let element = waiting[next]
        next += 1
        if test(element) { return (element, next) }
        waiting += children(element)
    }
    return (nil, next)
}

func texts(_ root: AXUIElement) -> [String] {
    var found: [String] = []
    _ = search([root], limit: 100) { element in
        if role(element) == kAXStaticTextRole, let text = value(element, kAXValueAttribute) as? String {
            found.append(text)
        }
        return false
    }
    return found
}

/// A button may describe itself instead of showing the text inside it.
func labels(_ element: AXUIElement) -> [String] {
    [kAXTitleAttribute, kAXDescriptionAttribute, kAXValueAttribute].compactMap { value(element, $0) as? String }
        + texts(element)
}

func clean(_ name: String) -> String {
    // Signal wraps names in invisible marks that set the text direction.
    let marks = CharacterSet(charactersIn: "\u{2066}\u{2067}\u{2068}\u{2069}\u{200E}\u{200F}\u{202A}\u{202B}\u{202C}")
    let kept = String(String.UnicodeScalarView(name.unicodeScalars.filter { !marks.contains($0) }))
    return kept.replacingOccurrences(of: "\u{00A0}", with: " ")
        .trimmingCharacters(in: .whitespacesAndNewlines).precomposedStringWithCanonicalMapping
}

func callers(_ path: String) -> Set<String> {
    let text = (try? String(contentsOfFile: path, encoding: .utf8)) ?? ""
    return Set(text.components(separatedBy: .newlines).map(clean).filter { !$0.isEmpty && !$0.hasPrefix("#") })
}

/// What the call bar says: the caller's name, and what kind of call it is. Nil if the bar cannot be
/// told apart from the rest of the window, where chats would show other people's names.
func barTexts(_ button: AXUIElement) -> [String]? {
    var element = button
    for _ in 0..<8 {
        guard let above = value(element, kAXParentAttribute) else { return nil }
        element = above as! AXUIElement
        if role(element) == "AXWebArea" { return nil }
        let (other, _) = search([element], limit: 200) {
            role($0) == kAXButtonRole && !classes($0).contains { $0.hasPrefix(barButton) }
        }
        if other != nil { return nil }
        let found = texts(element)
        if found.count > 14 { return nil }
        if !found.isEmpty { return found }
    }
    return nil
}

func signalApp() -> NSRunningApplication? {
    NSRunningApplication.runningApplications(withBundleIdentifier: signalID).first
}

func windows(_ app: AXUIElement) -> [AXUIElement] {
    // Chromium describes its page only when asked.
    AXUIElementSetAttributeValue(app, "AXManualAccessibility" as CFString, kCFBooleanTrue)
    return value(app, kAXWindowsAttribute) as? [AXUIElement] ?? []
}

let arguments = CommandLine.arguments
if arguments.contains("--self-test") {
    let start = Date()
    func run(_ company: Company, _ counts: [(Double, Int?)]) -> Double? {
        var company = company
        return counts.first { company.shouldLeave(count: $0.1, now: start + $0.0) }?.0
    }
    precondition(run(Company(), [(0, 1), (5, 3), (9, 2), (10, 1), (19, 1), (20, 1)]) == 20)
    precondition(run(Company(), [(0, 2), (5, 1), (9, 2), (12, 1), (21, 1)]) == nil)
    precondition(run(Company(), [(0, 2), (5, 1), (9, nil), (16, 1)]) == nil)
    precondition(run(Company(), [(0, 1), (500, 1)]) == nil)
    precondition(run(Company(answered: true), [(0, 1), (59, 1), (60, 1)]) == 60)
    precondition(firstNumber("1 person") == 1 && firstNumber("12 people") == 12 && firstNumber("Group call") == nil)
    say("OK")
    exit(0)
}
let ask = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: arguments.contains("--ask")]
guard AXIsProcessTrustedWithOptions(ask as CFDictionary) else {
    say("NO PERMISSION")
    exit(2)
}
if arguments.contains("--ask") || arguments.contains("--check") {
    guard let app = signalApp() else { say("SIGNAL NOT RUNNING"); exit(3) }
    let element = AXUIElementCreateApplication(app.processIdentifier)
    _ = windows(element)
    Thread.sleep(forTimeInterval: 2)
    let start = Date()
    var named = 0
    let (_, seen) = search(windows(element), limit: 5000) { if !classes($0).isEmpty { named += 1 }; return false }
    say("READY: \(windows(element).count) Signal windows, \(seen) parts, \(named) with class names, "
        + "\(Int(Date().timeIntervalSince(start) * 1000)) ms")
    exit(0)
}
guard arguments.count == 4, let owner = pid_t(arguments[1]) else { say("BAD ARGUMENTS"); exit(4) }

let activity = ProcessInfo.processInfo.beginActivity(
    options: .userInitiatedAllowingIdleSystemSleep, reason: "Waiting for calls")
var pressed = Date.distantPast, left = Date.distantPast, refused = false, warned = false
var company = Company(), shown = 0
say("Answering calls from \(callers(arguments[2]).count) listed callers.")
while kill(owner, 0) == 0 {
    Thread.sleep(forTimeInterval: 0.7)
    if !FileManager.default.fileExists(atPath: arguments[3]) { continue }
    guard let app = signalApp() else {
        if !warned { say("WARNING: Signal is not running, so calls cannot be answered.") }
        warned = true
        continue
    }
    let open = windows(AXUIElementCreateApplication(app.processIdentifier))
    if open.isEmpty != warned {
        warned = open.isEmpty
        say(warned ? "WARNING: Signal's window is closed, so calls cannot be answered." : "Signal's window is open.")
    }
    var button: AXUIElement?, counter: AXUIElement?, leave: AXUIElement?
    _ = search(open, limit: 2500) { element in
        let found = classes(element)
        if !acceptClasses.isDisjoint(with: found) { button = element }
        if found.contains(countClass) { counter = element }
        if found.contains(leaveClass) { leave = element }
        return button != nil
    }
    if let leave {
        let count = counter.flatMap { labels($0).lazy.compactMap(firstNumber).first }
        if let count, count != shown {
            shown = count
            say("People in the call, this Mac included: \(count)")
        } else if counter != nil && count == nil && shown != -1 {
            shown = -1
            say("WARNING: could not read how many people are in the call, so it will not leave by itself.")
        }
        if company.shouldLeave(count: count, now: Date()), Date().timeIntervalSince(left) > 3 {
            left = Date()
            let result = AXUIElementPerformAction(leave, kAXPressAction as CFString)
            say(result == .success ? "Left the call: everyone else has gone."
                : "WARNING: Signal's leave button did not work (\(result.rawValue)).")
        }
    } else if button == nil && Date().timeIntervalSince(pressed) > 10 {
        company = Company()  // No call.
        shown = 0
    }
    guard let button else { refused = false; continue }
    if Date().timeIntervalSince(pressed) < 3 { continue }
    let bar = barTexts(button)
    if callers(arguments[2]).isDisjoint(with: (bar ?? []).map(clean)) {
        if !refused {
            say(bar == nil ? "WARNING: Not answered: could not read the caller's name."
                : "Not answered: the caller is not on the list.")
        }
        refused = true
        continue
    }
    pressed = Date()
    let result = AXUIElementPerformAction(button, kAXPressAction as CFString)
    company = Company(answered: true)
    say(result == .success ? "Answered a call." : "WARNING: Signal's answer button did not work (\(result.rawValue)).")
}
ProcessInfo.processInfo.endActivity(activity)
