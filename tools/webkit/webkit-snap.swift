// Safari's engine (WebKit, via WKWebView) check for README designs.
// Usage: tools/webkit-snap <file.html|file.svg> <width> <height> <out-prefix> [seconds-between=1.0] [shots=3] [dark|light]
// Writes <out-prefix>-0.png, -1.png ... and prints whether consecutive shots differ (i.e. something animates).
import Cocoa
import WebKit
let a = CommandLine.arguments
guard a.count >= 5 else { print("usage: webkit-snap <file> <w> <h> <out-prefix> [gap] [shots] [dark|light]"); exit(2) }
let file = URL(fileURLWithPath: a[1]).standardizedFileURL
let W = Double(a[2])!, H = Double(a[3])!, out = a[4]
let gap = a.count > 5 ? Double(a[5])! : 1.0
let count = a.count > 6 ? Int(a[6])! : 3
let theme = a.count > 7 ? a[7] : "light"
class D: NSObject, WKNavigationDelegate {
  let wv = WKWebView(frame: NSRect(x: 0, y: 0, width: W, height: H))
  var shots: [Data] = []
  func start() {
    wv.appearance = NSAppearance(named: theme == "dark" ? .darkAqua : .aqua)
    wv.navigationDelegate = self
    wv.loadFileURL(file, allowingReadAccessTo: URL(fileURLWithPath: "/"))
  }
  func webView(_ w: WKWebView, didFinish n: WKNavigation!) { DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) { self.snap() } }
  func snap() {
    wv.takeSnapshot(with: nil) { img, _ in
      guard let i = img, let t = i.tiffRepresentation, let rep = NSBitmapImageRep(data: t), let png = rep.representation(using: .png, properties: [:]) else { print("snapshot failed"); exit(1) }
      try? png.write(to: URL(fileURLWithPath: "\(out)-\(self.shots.count).png"))
      self.shots.append(png)
      if self.shots.count < count { DispatchQueue.main.asyncAfter(deadline: .now() + gap) { self.snap() } }
      else {
        let moving = zip(self.shots, self.shots.dropFirst()).contains { $0 != $1 }
        print("webkit: \(count) shots, \(gap)s apart, animates: \(moving)"); exit(0)
      }
    }
  }
}
let app = NSApplication.shared
let win = NSWindow(contentRect: NSRect(x: 0, y: 0, width: W, height: H), styleMask: [.titled], backing: .buffered, defer: false)
let d = D(); win.contentView = d.wv; win.orderFront(nil); d.start()
DispatchQueue.main.asyncAfter(deadline: .now() + 60) { print("timeout"); exit(1) }
app.run()
