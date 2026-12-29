// The translator's menu bar item, with a shortcut that works in every app: Control-Option-Command-M.
// It reads one status per line: a symbol name, a short title and details, separated by tabs.
// It prints "mute", "captions", "chat" or "stop" when chosen, and ends when the translator closes the pipe.
// It needs no Accessibility access, because macOS offers registered shortcuts to any app.
import AppKit
import Carbon.HIToolbox

func tell(_ text: String) {
    print(text)
    fflush(stdout)
}

final class Panel: NSObject, NSApplicationDelegate {
    let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)

    func applicationDidFinishLaunching(_: Notification) {
        show(["hourglass", "Starting"])
        var kind = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
        InstallEventHandler(GetApplicationEventTarget(), { _, _, _ in tell("mute"); return noErr }, 1, &kind, nil, nil)
        var key: EventHotKeyRef?
        let result = RegisterEventHotKey(
            UInt32(kVK_ANSI_M), UInt32(controlKey | optionKey | cmdKey),
            EventHotKeyID(signature: 0x5349_474E, id: 1), GetApplicationEventTarget(), 0, &key)
        tell(result == noErr ? "ready" : "ready, but another app uses the mute shortcut")
        Thread.detachNewThread {
            while let line = readLine() {
                DispatchQueue.main.async { self.show(line.components(separatedBy: "\t")) }
            }
            exit(0)
        }
    }

    func show(_ parts: [String]) {
        guard parts.count >= 2, let button = item.button else { return }
        button.image = NSImage(systemSymbolName: parts[0], accessibilityDescription: parts[1])
        button.imagePosition = .imageLeading
        button.title = " " + parts[1]
        let menu = NSMenu()
        let captions = parts.dropFirst(2).first { $0.hasPrefix("Captions: ") }
        for line in parts.dropFirst(2) {
            menu.addItem(withTitle: line, action: nil, keyEquivalent: "")
        }
        menu.addItem(.separator())
        let mute = menu.addItem(
            withTitle: parts[1] == "Muted" ? "Unmute" : "Mute", action: #selector(mute), keyEquivalent: "m")
        mute.keyEquivalentModifierMask = [.control, .option, .command]
        mute.target = self
        if let captions {
            menu.addItem(
                withTitle: captions == "Captions: off" ? "Turn captions on" : "Turn captions off",
                action: #selector(switchCaptions), keyEquivalent: "").target = self
        }
        if let chat = parts.dropFirst(2).first(where: { $0.hasPrefix("Chat: ") }) {
            menu.addItem(
                withTitle: chat == "Chat: off" ? "Turn chat on" : "Turn chat off",
                action: #selector(switchChat), keyEquivalent: "").target = self
        }
        menu.addItem(withTitle: "Stop translator", action: #selector(stop), keyEquivalent: "").target = self
        item.menu = menu
    }

    @objc func mute() { tell("mute") }
    @objc func switchCaptions() { tell("captions") }
    @objc func switchChat() { tell("chat") }
    @objc func stop() { tell("stop") }
}

let app = NSApplication.shared
let panel = Panel()
app.delegate = panel
app.setActivationPolicy(.accessory)
app.run()
