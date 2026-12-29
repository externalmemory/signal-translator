// Draws the words of a translation as they are spoken, and sends the picture to OBS's virtual camera,
// which Signal uses as its camera. OBS must be installed, but need not be open.
//
// It reads one line per change: how many words to show, then the words that share the screen, separated
// by tabs. "0" clears the screen. It prints "ready", or "FAIL" and a reason. It ends when the translator
// closes the pipe. With --picture FILE COUNT WORD... it saves one picture instead.
import AppKit
import CoreMediaIO

let cameraName = "OBS Virtual Camera"
let rate = 30.0
// The drawing is laid out for a picture 720 high, and scaled to what the camera takes.
let height: CGFloat = 720, letters: CGFloat = 78
let widest: CGFloat = 330  // What an upright phone still shows if it crops the picture to fill the screen.
let current = NSColor(red: 1, green: 0.84, blue: 0.1, alpha: 1)

struct Screen: Equatable {
    var count = 0, words: [String] = []

    init() {}
    init(_ line: String) {
        let parts = line.components(separatedBy: "\t")
        words = Array(parts.dropFirst())
        count = max(0, min(Int(parts[0]) ?? 0, words.count))
    }
}

func font(_ size: CGFloat) -> NSFont {
    let plain = NSFont.systemFont(ofSize: size, weight: .heavy)
    return plain.fontDescriptor.withDesign(.rounded).flatMap { NSFont(descriptor: $0, size: size) } ?? plain
}

func styled(_ word: String, _ size: CGFloat, _ color: NSColor) -> NSMutableAttributedString {
    NSMutableAttributedString(string: word, attributes: [.font: font(size), .foregroundColor: color])
}

/// `age` is how long ago the last word appeared. A new word grows a little too large, then settles.
func draw(_ screen: Screen, age: Double, in context: CGContext, width: Int, height pixels: Int) {
    let scale = CGFloat(pixels) / height
    context.saveGState()
    context.scaleBy(x: scale, y: scale)
    context.setFillColor(CGColor(red: 0.07, green: 0.09, blue: 0.13, alpha: 1))
    let whole = CGRect(x: 0, y: 0, width: CGFloat(width) / scale, height: height)
    context.fill(whole)
    NSGraphicsContext.current = NSGraphicsContext(cgContext: context, flipped: false)
    let sizes = screen.words.map { min(letters, letters * widest / styled($0, letters, .white).size().width) }
    var y = height / 2 + sizes.reduce(0, +) * 1.08 / 2
    for (i, word) in screen.words.enumerated() {
        y -= sizes[i] * 1.08
        if i >= screen.count { continue }
        let newest = i + 1 == screen.count
        let grow = !newest || age >= 0.18 ? 1 : age < 0.08 ? 0.7 + 0.42 * age / 0.08 : 1.12 - 0.12 * (age - 0.08) / 0.1
        let text = styled(word, sizes[i] * 0.94, newest ? current : .white), size = text.size()
        let edge = styled(word, sizes[i] * 0.94, .black)
        edge.addAttributes([.strokeColor: NSColor.black, .strokeWidth: 14], range: NSRange(location: 0, length: edge.length))
        context.saveGState()
        context.translateBy(x: whole.midX, y: y + sizes[i] / 2)
        context.scaleBy(x: grow, y: grow)
        for part in [edge, text] { part.draw(at: NSPoint(x: -size.width / 2, y: -size.height / 2)) }
        context.restoreGState()
    }
    NSGraphicsContext.current = nil
    context.restoreGState()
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
if arguments.count > 3, arguments[1] == "--picture" {
    let context = bitmap(nil, 1920, 1080, 0)
    draw(Screen(arguments.dropFirst(3).joined(separator: "\t")), age: 1, in: context, width: 1920, height: 1080)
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

func picture(_ screen: Screen, age: Double) -> CVPixelBuffer? {
    var buffer: CVPixelBuffer?
    CVPixelBufferPoolCreatePixelBuffer(nil, pool!, &buffer)
    guard let buffer else { return nil }
    CVPixelBufferLockBaseAddress(buffer, [])
    draw(screen, age: age, in: bitmap(CVPixelBufferGetBaseAddress(buffer), width, high, CVPixelBufferGetBytesPerRow(buffer)),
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
var shown = Screen(), changed = Date.distantPast, last = picture(Screen(), age: 1), refused = Date()
print("ready")
while true {
    autoreleasepool {
        let now = Date(), wanted = lock.withLock { next }
        if wanted != shown { (shown, changed) = (wanted, now) }
        let age = now.timeIntervalSince(changed)
        if age < 0.25 { last = picture(shown, age: age) }
        if let last, send(last) { refused = now }
        if now.timeIntervalSince(refused) > 10 { fail("the virtual camera takes no more pictures") }
    }
    Thread.sleep(forTimeInterval: 1 / rate)
}
