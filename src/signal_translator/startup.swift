// Starts the translator at login, outside any terminal. macOS gives microphone access to an app, so
// the translator needs one of its own. It passes on a request to quit, and ends with the translator.
import AppKit
import AVFoundation

let info = Bundle.main.infoDictionary ?? [:]
guard let program = info["TranslatorProgram"] as? String, let log = info["TranslatorLog"] as? String,
      FileManager.default.createFile(atPath: log, contents: nil),
      let output = FileHandle(forWritingAtPath: log) else { exit(4) }

func say(_ text: String) { output.write(Data((text + "\n").utf8)) }

let answered = DispatchSemaphore(value: 0)
var allowed = false
AVCaptureDevice.requestAccess(for: .audio) { allowed = $0; answered.signal() }
answered.wait()
guard allowed else {
    say("NO MICROPHONE ACCESS: allow Signal Translator in System Settings > Privacy & Security > Microphone.")
    exit(2)
}

// Calls ring only while Signal is open.
let opener = Process()
opener.executableURL = URL(fileURLWithPath: "/usr/bin/open")
opener.arguments = ["-g", "-b", "org.whispersystems.signal-desktop"]
try? opener.run()
opener.waitUntilExit()

let translator = Process()
translator.executableURL = URL(fileURLWithPath: program)
translator.arguments = ["live", "--answer"]
translator.environment = ProcessInfo.processInfo.environment.merging([
    "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin", "PYTHONUNBUFFERED": "1",
]) { $1 }
translator.standardOutput = output
translator.standardError = output
do { try translator.run() } catch {
    say("COULD NOT START: \(error.localizedDescription)")
    exit(3)
}
let sources = [SIGTERM, SIGINT, SIGHUP].map { number in
    signal(number, SIG_IGN)
    let source = DispatchSource.makeSignalSource(signal: number, queue: .global())
    source.setEventHandler { translator.interrupt() }
    source.resume()
    return source
}
translator.waitUntilExit()
withExtendedLifetime(sources) {}
exit(translator.terminationStatus)
