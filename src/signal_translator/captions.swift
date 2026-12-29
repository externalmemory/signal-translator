// Draws what the translator is doing, and sends the picture to OBS's virtual camera, which Signal uses
// as its camera. OBS must be installed, but need not be open.
//
// A picture of a parrot is on the left, the words of the translation as they are spoken are on the right,
// and a row of volume lights is below. While there are no words, a spinner shows that it is translating, and a crossed-out
// microphone that it is muted. Apart from the translation and the number waiting, it shows no text.
//
// It reads one line per change, separated by tabs: "listening", "thinking" or "muted", how many lights
// are lit, how many sentences are waiting, how many words to show, and the words that share the screen.
// It prints "ready", or "FAIL" and a reason. It ends when the translator closes the pipe.
// With --picture FILE and the parts of a line, it saves one picture instead.
import AppKit
import CoreMediaIO

let cameraName = "OBS Virtual Camera"
let rate = 30.0
// The drawing is laid out for a picture 720 high, and scaled to what the camera takes. Signal sends only
// the middle 960 of its width. An upright phone shows all of that between black bars, so the background is
// black too. A phone on its side can fill its screen, and then shows only the middle 430 of the height. A
// square tile shows the middle 720 of the width. So everything stays inside 720 by 430.
let height: CGFloat = 720, letters: CGFloat = 104
let widest: CGFloat = 470  // Room for one word.
let current = NSColor(red: 1, green: 0.84, blue: 0.1, alpha: 1)
let parrot = CGRect(x: -350, y: 285, width: 200, height: 200)  // From the middle of the picture.
let lights = 12, lightsAt: CGFloat = 164, light = CGSize(width: 48, height: 24), lightGap: CGFloat = 11
let words = CGPoint(x: 115, y: 385)  // The middle of the words, the spinner and the microphone.

struct Screen: Equatable {
    var mood = "listening", lit = 0, waiting = 0, count = 0, words: [String] = []

    init() {}
    init(_ line: String) {
        let parts = line.components(separatedBy: "\t")
        guard parts.count >= 4 else { return }
        mood = parts[0]
        lit = Int(parts[1]) ?? 0
        waiting = Int(parts[2]) ?? 0
        words = Array(parts.dropFirst(4))
        count = max(0, min(Int(parts[3]) ?? 0, words.count))
    }
}

/// The picture next to this program, with round corners. Without one, that part stays empty.
let avatar: CGImage? = {
    let file = URL(fileURLWithPath: CommandLine.arguments[0]).deletingLastPathComponent().appendingPathComponent("avatar.jpg")
    guard let source = CGImageSourceCreateWithURL(file as CFURL, nil),
          let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else { return nil }
    let context = bitmap(nil, 600, 600, 0), all = CGRect(x: 0, y: 0, width: 600, height: 600)
    context.interpolationQuality = .high
    context.addPath(CGPath(roundedRect: all, cornerWidth: 90, cornerHeight: 90, transform: nil))
    context.clip()
    context.draw(image, in: all)
    return context.makeImage()
}()

func font(_ size: CGFloat) -> NSFont {
    let plain = NSFont.systemFont(ofSize: size, weight: .heavy)
    return plain.fontDescriptor.withDesign(.rounded).flatMap { NSFont(descriptor: $0, size: size) } ?? plain
}

func styled(_ word: String, _ size: CGFloat, _ color: NSColor) -> NSMutableAttributedString {
    NSMutableAttributedString(string: word, attributes: [.font: font(size), .foregroundColor: color])
}

/// `age` is how long ago the last word appeared. A new word grows a little too large, then settles.
/// `turn` is how far the spinner has turned, from 0 to 1.
func draw(_ screen: Screen, age: Double, turn: Double, in context: CGContext, width: Int, height pixels: Int) {
    let scale = CGFloat(pixels) / height
    context.saveGState()
    context.scaleBy(x: scale, y: scale)
    context.setFillColor(CGColor(gray: 0, alpha: 1))
    context.fill(CGRect(x: 0, y: 0, width: CGFloat(width) / scale, height: height))
    context.translateBy(x: CGFloat(width) / scale / 2, y: 0)
    NSGraphicsContext.current = NSGraphicsContext(cgContext: context, flipped: false)
    if let avatar { context.draw(avatar, in: parrot) }
    drawLights(screen.lit, in: context)
    if screen.waiting > 0 { drawWaiting(screen.waiting) }
    if screen.mood == "muted" {
        drawMicrophone(in: context)
    } else if screen.count > 0 {
        drawWords(screen, age: age, in: context)
    } else if screen.mood == "thinking" {
        drawSpinner(turn, in: context)
    }
    NSGraphicsContext.current = nil
    context.restoreGState()
}

func drawLights(_ lit: Int, in context: CGContext) {
    let step = light.width + lightGap, left = -(CGFloat(lights) * step - lightGap) / 2
    for i in 0..<lights {
        let box = CGRect(origin: CGPoint(x: left + CGFloat(i) * step, y: lightsAt), size: light)
        let shape = CGPath(roundedRect: box, cornerWidth: 6, cornerHeight: 6, transform: nil)
        context.saveGState()
        if i < lit {
            context.setShadow(offset: .zero, blur: 12, color: CGColor(red: 0.2, green: 1, blue: 0.4, alpha: 0.8))
            context.setFillColor(CGColor(red: 0.22, green: 0.9, blue: 0.4, alpha: 1))
        } else {
            context.setFillColor(CGColor(red: 0.25, green: 0.28, blue: 0.33, alpha: 1))
        }
        context.addPath(shape)
        context.fillPath()
        context.restoreGState()
    }
}

func drawWaiting(_ count: Int) {
    let text = styled("+\(count)", 34, .black), size = text.size()
    let box = CGRect(x: parrot.maxX - max(60, size.width + 24) / 2, y: parrot.minY - 14, width: max(60, size.width + 24), height: 60)
    current.setFill()
    NSBezierPath(roundedRect: box, xRadius: 30, yRadius: 30).fill()
    text.draw(at: NSPoint(x: box.midX - size.width / 2, y: box.midY - size.height / 2))
}

func drawMicrophone(in context: CGContext) {
    let look = NSImage.SymbolConfiguration(pointSize: 120, weight: .semibold)
        .applying(.init(paletteColors: [NSColor(red: 1, green: 0.35, blue: 0.32, alpha: 1)]))
    guard let icon = NSImage(systemSymbolName: "mic.slash.fill", accessibilityDescription: nil)?
        .withSymbolConfiguration(look) else { return }
    icon.draw(in: CGRect(x: words.x - icon.size.width / 2, y: words.y - icon.size.height / 2,
                         width: icon.size.width, height: icon.size.height))
}

/// Eight spokes that fade behind the brightest one, like the one in macOS.
func drawSpinner(_ turn: Double, in context: CGContext) {
    let spokes = 8, bright = Int(turn * Double(spokes)) % spokes
    for i in 0..<spokes {
        let behind = (bright - i + spokes) % spokes
        context.saveGState()
        context.translateBy(x: words.x, y: words.y)
        context.rotate(by: -2 * .pi * CGFloat(i) / CGFloat(spokes))
        context.setFillColor(CGColor(gray: 1, alpha: max(0.18, 1 - 0.14 * CGFloat(behind))))
        context.addPath(CGPath(roundedRect: CGRect(x: -7, y: 24, width: 14, height: 34),
                               cornerWidth: 7, cornerHeight: 7, transform: nil))
        context.fillPath()
        context.restoreGState()
    }
}

func drawWords(_ screen: Screen, age: Double, in context: CGContext) {
    let sizes = screen.words.map { min(letters, letters * widest / styled($0, letters, .white).size().width) }
    var y = words.y + sizes.reduce(0, +) * 1.08 / 2
    for (i, word) in screen.words.enumerated() {
        y -= sizes[i] * 1.08
        if i >= screen.count { continue }
        let newest = i + 1 == screen.count
        let grow = !newest || age >= 0.18 ? 1 : age < 0.08 ? 0.7 + 0.42 * age / 0.08 : 1.12 - 0.12 * (age - 0.08) / 0.1
        let text = styled(word, sizes[i] * 0.94, newest ? current : .white), size = text.size()
        let edge = styled(word, sizes[i] * 0.94, .black)
        edge.addAttributes([.strokeColor: NSColor.black, .strokeWidth: 14], range: NSRange(location: 0, length: edge.length))
        context.saveGState()
        context.translateBy(x: words.x, y: y + sizes[i] / 2)
        context.scaleBy(x: grow, y: grow)
        for part in [edge, text] { part.draw(at: NSPoint(x: -size.width / 2, y: -size.height / 2)) }
        context.restoreGState()
    }
}

func bitmap(_ data: UnsafeMutableRawPointer?, _ width: Int, _ height: Int, _ row: Int) -> CGContext {
    CGContext(data: data, width: width, height: height, bitsPerComponent: 8, bytesPerRow: row,
              space: CGColorSpace(name: CGColorSpace.sRGB)!,
              bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue)!
}

func fail(_ reason: String) -> Never {
    print("FAIL \(reason)")
    exit(1)
}

func property<T>(_ object: CMIOObjectID, _ selector: Int, _ empty: T) -> [T] {
    var address = CMIOObjectPropertyAddress(
        mSelector: CMIOObjectPropertySelector(selector),
        mScope: CMIOObjectPropertyScope(kCMIOObjectPropertyScopeGlobal), mElement: 0)
    var size: UInt32 = 0, used: UInt32 = 0
    guard CMIOObjectGetPropertyDataSize(object, &address, 0, nil, &size) == 0, size > 0 else { return [] }
    var values = [T](repeating: empty, count: Int(size) / MemoryLayout<T>.stride)
    let result = values.withUnsafeMutableBytes {
        CMIOObjectGetPropertyData(object, &address, 0, nil, size, &used, $0.baseAddress!)
    }
    return result == 0 ? values : []
}

func findCamera() -> CMIOObjectID? {
    property(CMIOObjectID(kCMIOObjectSystemObject), kCMIOHardwarePropertyDevices, CMIOObjectID(0)).first {
        property($0, kCMIOObjectPropertyName, Unmanaged<CFString>?.none).first??.takeRetainedValue() as String? == cameraName
    }
}

let arguments = CommandLine.arguments
if arguments.count > 6, arguments[1] == "--picture" {
    let context = bitmap(nil, 1920, 1080, 0)
    draw(Screen(arguments.dropFirst(3).joined(separator: "\t")), age: 1, turn: 0.4, in: context, width: 1920, height: 1080)
    try! NSBitmapImageRep(cgImage: context.makeImage()!).representation(using: .png, properties: [:])!
        .write(to: URL(fileURLWithPath: arguments[2]))
    exit(0)
}

setvbuf(stdout, nil, _IOLBF, 0)
guard let camera = findCamera() else { fail("OBS's virtual camera is not installed") }
// A virtual camera has one stream that apps watch, and one that takes pictures in.
guard let stream = property(camera, kCMIODevicePropertyStreams, CMIOObjectID(0))
    .first(where: { property($0, kCMIOStreamPropertyDirection, UInt32(1)).first == 0 }),
    let formats = property(stream, kCMIOStreamPropertyFormatDescriptions, Unmanaged<CFArray>?.none)
        .first??.takeRetainedValue() as? [CMFormatDescription],
    let format = formats.first(where: { CMFormatDescriptionGetMediaSubType($0) == kCVPixelFormatType_32BGRA })
else { fail("OBS's virtual camera does not accept pictures") }
let size = CMVideoFormatDescriptionGetDimensions(format), width = Int(size.width), high = Int(size.height)

var found: Unmanaged<CMSimpleQueue>?
guard CMIOStreamCopyBufferQueue(stream, { _, _, _ in }, nil, &found) == 0, let line = found?.takeRetainedValue(),
      CMIODeviceStartStream(camera, stream) == 0 else { fail("the virtual camera is busy: stop it in OBS") }

var pool: CVPixelBufferPool?
CVPixelBufferPoolCreate(nil, nil, [
    kCVPixelBufferPixelFormatTypeKey: kCVPixelFormatType_32BGRA, kCVPixelBufferWidthKey: width,
    kCVPixelBufferHeightKey: high, kCVPixelBufferIOSurfacePropertiesKey: [:] as CFDictionary,
] as CFDictionary, &pool)

func picture(_ screen: Screen, age: Double, turn: Double) -> CVPixelBuffer? {
    var buffer: CVPixelBuffer?
    CVPixelBufferPoolCreatePixelBuffer(nil, pool!, &buffer)
    guard let buffer else { return nil }
    CVPixelBufferLockBaseAddress(buffer, [])
    draw(screen, age: age, turn: turn, in: bitmap(CVPixelBufferGetBaseAddress(buffer), width, high, CVPixelBufferGetBytesPerRow(buffer)),
         width: width, height: high)
    CVPixelBufferUnlockBaseAddress(buffer, [])
    return buffer
}

func send(_ buffer: CVPixelBuffer) -> Bool {
    if CMSimpleQueueGetCount(line) >= CMSimpleQueueGetCapacity(line) { return false }
    var about: CMFormatDescription?, sample: CMSampleBuffer?
    CMVideoFormatDescriptionCreateForImageBuffer(allocator: nil, imageBuffer: buffer, formatDescriptionOut: &about)
    guard let about else { return false }
    var timing = CMSampleTimingInfo(
        duration: CMTime(value: 1, timescale: Int32(rate)), presentationTimeStamp: CMClockGetTime(CMClockGetHostTimeClock()),
        decodeTimeStamp: .invalid)
    CMSampleBufferCreateReadyWithImageBuffer(
        allocator: nil, imageBuffer: buffer, formatDescription: about, sampleTiming: &timing, sampleBufferOut: &sample)
    guard let sample else { return false }
    let kept = Unmanaged.passRetained(sample)
    if CMSimpleQueueEnqueue(line, element: kept.toOpaque()) != 0 {
        kept.release()
        return false
    }
    return true
}

let lock = NSLock()
var next = Screen()
Thread.detachNewThread {
    while let line = readLine() {
        lock.withLock { next = Screen(line) }
    }
    exit(0)
}
var shown = Screen(), changed = Date.distantPast, last = picture(Screen(), age: 1, turn: 0), refused = Date()
print("ready")
while true {
    autoreleasepool {
        let now = Date(), wanted = lock.withLock { next }
        if wanted.words != shown.words || wanted.count != shown.count { changed = now }
        let age = now.timeIntervalSince(changed)
        if wanted != shown || age < 0.25 || wanted.mood == "thinking" {
            shown = wanted
            last = picture(shown, age: age, turn: now.timeIntervalSinceReferenceDate.truncatingRemainder(dividingBy: 1))
        }
        if let last, send(last) { refused = now }
        if now.timeIntervalSince(refused) > 10 { fail("the virtual camera takes no more pictures") }
    }
    Thread.sleep(forTimeInterval: 1 / rate)
}
