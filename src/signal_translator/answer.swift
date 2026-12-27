// Answers every call that Signal lets ring, by pressing Signal's own buttons, and leaves a group
// call once everyone else has gone. It never turns the camera on.
// Signal itself rejects calls from people and groups that this account has not accepted.
//
// Arguments: the process id of the translator, and a file that the translator creates
// once it is ready. No call is answered before that.
// It stops when the translator stops, so no call is answered without a translator.
import AppKit
import ApplicationServices

let signalID = "org.whispersystems.signal-desktop"
// Class names from Signal's own page. Group and video calls have the second button, which answers
// without video. The one that would turn the camera on, "accept-video", is never pressed.
let acceptClasses: Set = ["IncomingCallBar__button--accept-audio", "IncomingCallBar__button--accept-video-as-audio"]
let countClass = "CallControls__Status--ParticipantCount"
let leaveClass = "CallControls__JoinLeaveButton--hangup"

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

func signalApp() -> NSRunningApplication? {
    NSRunningApplication.runningApplications(withBundleIdentifier: signalID).first
}

/// Signal describes its page only when asked, and only once nobody has asked again for 2 s. Asking
/// more often than that would put it off forever.
struct Asking {
    var last = Date.distantPast

    mutating func isDue(_ now: Date) -> Bool {
        if now.timeIntervalSince(last) < 10 { return false }
        last = now
        return true
    }
}

var asking = Asking()
// The window's own frame has about 13 parts. The page adds over a hundred.
let framePartsAtMost = 40

func windows(_ app: AXUIElement) -> [AXUIElement] {
    if asking.isDue(Date()) {
        AXUIElementSetAttributeValue(app, "AXManualAccessibility" as CFString, kCFBooleanTrue)
    }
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
    var asking = Asking()
    let asked = stride(from: 0.0, to: 30, by: 0.7).filter { asking.isDue(start + $0) }
    precondition(asked.count == 3 && zip(asked, asked.dropFirst()).allSatisfy { $1 - $0 > 2.5 })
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
    var seen = 0
    for _ in 0..<16 {
        seen = search(windows(element), limit: 5000) { _ in false }.1
        if seen > framePartsAtMost { break }
        Thread.sleep(forTimeInterval: 0.5)
    }
    let found = "\(windows(element).count) Signal windows, \(seen) parts"
    say(seen > framePartsAtMost ? "READY: \(found)" : "CANNOT SEE SIGNAL'S PAGE: \(found)")
    exit(seen > framePartsAtMost ? 0 : 5)
}
guard arguments.count == 3, let owner = pid_t(arguments[1]) else { say("BAD ARGUMENTS"); exit(4) }

let activity = ProcessInfo.processInfo.beginActivity(
    options: .userInitiatedAllowingIdleSystemSleep, reason: "Waiting for calls")
var pressed = Date.distantPast, left = Date.distantPast, warned = false
var pageSeen = Date(), blind = false
var company = Company(), shown = 0
say("Answering every call that Signal lets ring.")
while kill(owner, 0) == 0 {
    Thread.sleep(forTimeInterval: 0.7)
    if !FileManager.default.fileExists(atPath: arguments[2]) {
        pageSeen = Date()
        continue
    }
    guard let app = signalApp() else {
        asking = Asking()  // A new Signal must be asked again.
        pageSeen = Date()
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
    let (_, parts) = search(open, limit: 2500) { element in
        let found = classes(element)
        if !acceptClasses.isDisjoint(with: found) { button = element }
        if found.contains(countClass) { counter = element }
        if found.contains(leaveClass) { leave = element }
        return button != nil
    }
    if open.isEmpty || button != nil || parts > framePartsAtMost {
        pageSeen = Date()
        if blind { say("Signal's page is visible again.") }
        blind = false
    } else if !blind && Date().timeIntervalSince(pageSeen) > 20 {
        blind = true
        say("WARNING: Signal's page cannot be read, so calls cannot be answered.")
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
    guard let button else { continue }
    if Date().timeIntervalSince(pressed) < 3 { continue }
    pressed = Date()
    let result = AXUIElementPerformAction(button, kAXPressAction as CFString)
    company = Company(answered: true)
    say(result == .success ? "Answered a call." : "WARNING: Signal's answer button did not work (\(result.rawValue)).")
}
ProcessInfo.processInfo.endActivity(activity)
