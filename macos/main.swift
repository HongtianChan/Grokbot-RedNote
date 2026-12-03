import Cocoa
import CoreVideo
import Foundation
import QuartzCore
import WebKit

let serviceHost = "127.0.0.1"
let servicePort = 18765
func resolveProjectDir() -> String {
    let fm = FileManager.default
    var candidates: [String] = []
    let bundle = Bundle.main.bundleURL
    candidates.append(bundle.deletingLastPathComponent().path)
    candidates.append(fm.currentDirectoryPath)
    for dir in candidates {
        let script = (dir as NSString).appendingPathComponent("src/grokbot_rednote.py")
        if fm.fileExists(atPath: script) {
            return dir
        }
    }
    return bundle.deletingLastPathComponent().path
}

let projectDir = resolveProjectDir()

/// WKWebView otherwise swallows clicks, so the window cannot be dragged
/// even with isMovableByWindowBackground. CSS -webkit-app-region: no-drag
/// keeps buttons, links, and scroll lists clickable.
final class DraggableWebView: WKWebView {
    override var mouseDownCanMoveWindow: Bool { true }

    // A borderless window otherwise spends the first click only becoming key.
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
}

final class PetWindow: NSWindow {
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { true }
}

final class AppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate {
    var window: NSWindow!
    var webView: WKWebView!
    var service: Process?
    var startedService = false
    var pollTimer: Timer?
    var gazeLink: CVDisplayLink?
    var gazeActivity: NSObjectProtocol?
    var gazeLock = NSLock()
    var gazeQueued = false
    var gazeInFlight = false
    var gazePending = false
    var sentGazeX = CGFloat.nan
    var sentGazeY = CGFloat.nan
    var lastSignature = ""
    var pageReady = false
    var glass: NSVisualEffectView?
    var thoughtOpen = false
    let cardOrigin = NSPoint(x: 218, y: 10)
    let cardSize = NSSize(width: 228, height: 332)
    let closedSize = NSSize(width: 220, height: 250)
    let openSize = NSSize(width: 446, height: 350)

    func applicationDidFinishLaunching(_ notification: Notification) {
        startServiceIfNeeded()
        buildWindow()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        watchClose()
        startPolling()
        startGazeTracking()
    }

    private func watchClose() {
        NSEvent.addLocalMonitorForEvents(matching: [.keyDown, .rightMouseDown]) { [weak self] event in
            guard let self, event.window == self.window else { return event }
            if event.type == .rightMouseDown {
                let menu = NSMenu()
                let close = NSMenuItem(title: "关闭", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "")
                close.target = NSApp
                menu.addItem(close)
                NSMenu.popUpContextMenu(menu, with: event, for: self.window.contentView!)
                return nil
            }
            if event.keyCode == 53 {
                if self.thoughtOpen {
                    self.webView.evaluateJavaScript("window.setThoughtOpen && window.setThoughtOpen(false)", completionHandler: nil)
                    return nil
                }
                NSApp.terminate(nil)
                return nil
            }
            return event
        }
    }

    // The page expands the thought card on the right. The window grows with
    // it, and the glass sits behind that rounded rectangle only.
    func setThoughtOpen(_ open: Bool) {
        if open == thoughtOpen { return }
        thoughtOpen = open
        let target = open ? openSize : closedSize
        var frame = window.frame
        frame.size = target
        let screen = window.screen?.visibleFrame ?? NSScreen.main?.visibleFrame
        if let screen {
            if frame.maxX > screen.maxX { frame.origin.x -= frame.maxX - screen.maxX }
            if frame.minX < screen.minX { frame.origin.x = screen.minX }
        }
        let glassFrame = open
            ? NSRect(origin: cardOrigin, size: cardSize)
            : NSRect(x: cardOrigin.x, y: cardOrigin.y, width: 0, height: cardSize.height)
        NSAnimationContext.runAnimationGroup { context in
            context.duration = 0.42
            context.timingFunction = CAMediaTimingFunction(controlPoints: 0.22, 1, 0.36, 1)
            window.animator().setFrame(frame, display: true)
            glass?.animator().frame = glassFrame
            glass?.animator().alphaValue = open ? 1 : 0
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationWillTerminate(_ notification: Notification) {
        pollTimer?.invalidate()
        if let gazeLink {
            CVDisplayLinkStop(gazeLink)
        }
        if let gazeActivity {
            ProcessInfo.processInfo.endActivity(gazeActivity)
        }
        stopService()
    }

    private func stopService() {
        guard let url = URL(string: "http://\(serviceHost):\(servicePort)/shutdown") else { return }
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.timeoutInterval = 1.5
        let sem = DispatchSemaphore(value: 0)
        URLSession.shared.dataTask(with: request) { _, _, _ in
            sem.signal()
        }.resume()
        _ = sem.wait(timeout: .now() + 2)
        if startedService, let service, service.isRunning {
            service.terminate()
        }
    }

    private func buildWindow() {
        let size = closedSize
        let screen = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1280, height: 800)
        let rect = NSRect(
            x: screen.maxX - size.width - 28,
            y: screen.minY + 28,
            width: size.width,
            height: size.height
        )
        window = PetWindow(
            contentRect: rect,
            styleMask: [.borderless],
            backing: .buffered,
            defer: false
        )
        window.title = "Grokbot-RedNote"
        window.delegate = self
        window.isOpaque = false
        window.backgroundColor = .clear
        window.hasShadow = false
        window.level = .floating
        window.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        window.isMovableByWindowBackground = true
        window.hidesOnDeactivate = false
        window.setFrameAutosaveName("GrokbotRedNotePet")
        var frame = window.frame
        frame.size = size
        // Leave room on the right so opening the card does not slide the character.
        if let screen = window.screen?.visibleFrame ?? NSScreen.main?.visibleFrame {
            let overflow = frame.minX + openSize.width - screen.maxX
            if overflow > 0 { frame.origin.x -= overflow }
            if frame.minX < screen.minX { frame.origin.x = screen.minX }
            if frame.maxY > screen.maxY { frame.origin.y -= frame.maxY - screen.maxY }
            if frame.minY < screen.minY { frame.origin.y = screen.minY }
        }
        window.setFrame(frame, display: false)

        let container = NSView(frame: NSRect(origin: .zero, size: size))
        container.wantsLayer = true
        container.layer?.backgroundColor = NSColor.clear.cgColor
        container.autoresizingMask = [.width, .height]

        let plate = NSVisualEffectView(frame: NSRect(x: cardOrigin.x, y: cardOrigin.y, width: 0, height: cardSize.height))
        plate.material = .hudWindow
        plate.blendingMode = .behindWindow
        plate.state = .active
        plate.wantsLayer = true
        plate.layer?.cornerRadius = 22
        plate.layer?.masksToBounds = true
        plate.alphaValue = 0
        glass = plate
        container.addSubview(plate)

        let content = WKUserContentController()
        content.add(self, name: "pet")
        let config = WKWebViewConfiguration()
        config.userContentController = content
        webView = DraggableWebView(frame: container.bounds, configuration: config)
        webView.autoresizingMask = [.width, .height]
        webView.setValue(false, forKey: "drawsBackground")
        webView.underPageBackgroundColor = .clear
        webView.navigationDelegate = self
        container.addSubview(webView)

        window.contentView = container
        loadScene()
    }

    private func loadScene(attemptsLeft: Int = 40) {
        if isServiceUp(), let url = URL(string: "http://\(serviceHost):\(servicePort)/avatar/scene.html?pet=1") {
            webView.load(URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 8))
            return
        }
        if attemptsLeft <= 0 { return }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) { [weak self] in
            self?.loadScene(attemptsLeft: attemptsLeft - 1)
        }
    }

    // The page only hears the pointer while it is over this window.
    // Sample the screen cursor on the display refresh, including the
    // corners outside this window, and keep doing it when the app is not key.
    private func startGazeTracking() {
        gazeActivity = ProcessInfo.processInfo.beginActivity(
            options: .userInitiatedAllowingIdleSystemSleep,
            reason: "Keep the pet looking at the cursor"
        )
        var link: CVDisplayLink?
        guard CVDisplayLinkCreateWithActiveCGDisplays(&link) == kCVReturnSuccess, let link else { return }
        gazeLink = link
        let callback: CVDisplayLinkOutputCallback = { _, _, _, _, _, context in
            guard let context else { return kCVReturnSuccess }
            let app = Unmanaged<AppDelegate>.fromOpaque(context).takeUnretainedValue()
            app.scheduleGaze()
            return kCVReturnSuccess
        }
        CVDisplayLinkSetOutputCallback(link, callback, Unmanaged.passUnretained(self).toOpaque())
        CVDisplayLinkStart(link)
    }

    private func scheduleGaze() {
        gazeLock.lock()
        let already = gazeQueued
        gazeQueued = true
        gazeLock.unlock()
        if already { return }
        DispatchQueue.main.async { [weak self] in
            guard let self else { return }
            self.gazeLock.lock()
            self.gazeQueued = false
            self.gazeLock.unlock()
            self.pushGaze()
        }
    }

    private func pushGaze() {
        guard pageReady, let window, let webView else { return }
        let mouse = NSEvent.mouseLocation
        let frame = window.frame
        let x = mouse.x - frame.minX
        let y = frame.maxY - mouse.y
        if abs(x - sentGazeX) < 0.35, abs(y - sentGazeY) < 0.35 { return }
        if gazeInFlight {
            gazePending = true
            return
        }
        sentGazeX = x
        sentGazeY = y
        gazeInFlight = true
        let js = String(format: "window.setGazeFromWindow && window.setGazeFromWindow(%.2f, %.2f)", x, y)
        webView.evaluateJavaScript(js) { [weak self] _, _ in
            DispatchQueue.main.async {
                guard let self else { return }
                self.gazeInFlight = false
                if self.gazePending {
                    self.gazePending = false
                    self.pushGaze()
                }
            }
        }
    }

    private func startPolling() {
        pollTimer = Timer.scheduledTimer(withTimeInterval: 0.25, repeats: true) { [weak self] _ in
            self?.pollStatus()
        }
        pollTimer?.tolerance = 0.08
    }

    private func pollStatus() {
        guard pageReady, let url = URL(string: "http://\(serviceHost):\(servicePort)/status") else { return }
        var request = URLRequest(url: url)
        request.timeoutInterval = 0.8
        request.cachePolicy = .reloadIgnoringLocalCacheData
        URLSession.shared.dataTask(with: request) { [weak self] data, response, _ in
            guard let self else { return }
            var payload: [String: Any] = [
                "ok": false,
                "busy": false,
                "searching": false,
                "activity": NSNull(),
                "keyword": "",
            ]
            let code = (response as? HTTPURLResponse)?.statusCode ?? 0
            if code == 200, let data,
               let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
                let searching = obj["searching"] as? Bool ?? false
                let busy = (obj["busy"] as? Bool) ?? searching
                payload["ok"] = obj["ok"] as? Bool ?? true
                payload["busy"] = busy
                payload["searching"] = searching
                if let activity = obj["activity"] as? String, !activity.isEmpty {
                    payload["activity"] = activity
                } else {
                    payload["activity"] = NSNull()
                }
                payload["keyword"] = obj["keyword"] as? String ?? ""
                payload["limit_reached"] = obj["limit_reached"] as? Bool ?? false
                payload["error_state"] = obj["error_state"] as? Bool ?? false
                payload["scene"] = obj["scene"] as? String ?? ""
                payload["status_text"] = obj["status_text"] as? String ?? ""
                payload["error"] = obj["error"] as? String ?? ""
                if let used = obj["searches_used"] { payload["searches_used"] = used }
                if let cap = obj["search_cap"] { payload["search_cap"] = cap }
                if let left = obj["searches_left"] { payload["searches_left"] = left }
                if let tier = obj["tier"] { payload["tier"] = tier }
            }
            DispatchQueue.main.async {
                self.applyStatus(payload)
            }
        }.resume()
    }

    private func applyStatus(_ payload: [String: Any], force: Bool = false) {
        guard pageReady else { return }
        let busy = payload["busy"] as? Bool ?? false
        let activity = payload["activity"] as? String ?? ""
        let keyword = payload["keyword"] as? String ?? ""
        let limitReached = payload["limit_reached"] as? Bool ?? false
        let errorState = payload["error_state"] as? Bool ?? false
        let scene = payload["scene"] as? String ?? ""
        let statusText = payload["status_text"] as? String ?? ""
        let searchesLeft = String(describing: payload["searches_left"] ?? "")
        let searchCap = String(describing: payload["search_cap"] ?? "")
        let signature = "\(busy)|\(activity)|\(keyword)|\(limitReached)|\(errorState)|\(scene)|\(statusText)|\(searchesLeft)|\(searchCap)"
        if !force, signature == lastSignature { return }
        lastSignature = signature
        guard let data = try? JSONSerialization.data(withJSONObject: payload),
              let json = String(data: data, encoding: .utf8) else { return }
        let js = """
        (async () => {
          const started = Date.now();
          while (!window.setScene && !window.setAvatar) {
            if (Date.now() - started > 4000) return;
            await new Promise((r) => setTimeout(r, 40));
          }
          const payload = \(json);
          if (window.setScene) window.setScene(payload);
          else if (window.setAvatar) window.setAvatar({ state: payload.busy ? "loading" : "happy", color: "#E5050F", eyeColor: "#FFFFFF", shape: "blob", reducedMotion: false, maxFrameRate: 60 });
        })()
        """
        webView.evaluateJavaScript(js, completionHandler: nil)
    }

    private func startServiceIfNeeded() {
        if isServiceUp() { return }
        let script = (projectDir as NSString).appendingPathComponent("src/grokbot_rednote.py")
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        proc.arguments = [script, "--service"]
        proc.currentDirectoryURL = URL(fileURLWithPath: projectDir)
        let logPath = "/tmp/grokbot-rednote-service.log"
        if !FileManager.default.fileExists(atPath: logPath) {
            FileManager.default.createFile(atPath: logPath, contents: nil)
        }
        let log = FileHandle(forWritingAtPath: logPath)
        proc.standardOutput = log
        proc.standardError = log
        do {
            try proc.run()
            service = proc
            startedService = true
        } catch {
            presentError("Could not start the local reader service: \(error)")
        }
    }

    private func isServiceUp() -> Bool {
        var request = URLRequest(url: URL(string: "http://\(serviceHost):\(servicePort)/health")!)
        request.timeoutInterval = 0.5
        let config = URLSessionConfiguration.ephemeral
        let queue = OperationQueue()
        let session = URLSession(configuration: config, delegate: nil, delegateQueue: queue)
        let sem = DispatchSemaphore(value: 0)
        var ok = false
        session.dataTask(with: request) { _, response, _ in
            if let http = response as? HTTPURLResponse, http.statusCode == 200 { ok = true }
            sem.signal()
        }.resume()
        _ = sem.wait(timeout: .now() + 0.7)
        session.invalidateAndCancel()
        return ok
    }

    private func isLocalGo(_ url: URL) -> Bool {
        guard let host = url.host?.lowercased() else { return false }
        if host != serviceHost && host != "localhost" { return false }
        if url.port != servicePort { return false }
        let path = url.path.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        return path == "go"
    }

    // Fetch /go in this app. The service then opens the note in the profile
    // that already signed in. The default browser does not have that sign-in.
    private func openSignedInNote(_ url: URL) {
        startServiceIfNeeded()
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self else { return }
            for _ in 0..<40 {
                if self.isServiceUp() { break }
                Thread.sleep(forTimeInterval: 0.25)
            }
            var request = URLRequest(url: url)
            request.timeoutInterval = 30
            URLSession.shared.dataTask(with: request).resume()
        }
    }

    private func presentError(_ message: String) {
        let alert = NSAlert()
        alert.messageText = "Grokbot-RedNote"
        alert.informativeText = message
        alert.alertStyle = .warning
        alert.runModal()
    }
}

extension AppDelegate: WKNavigationDelegate {
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard webView == self.webView else { return }
        pageReady = true
        lastSignature = ""
        applyStatus(["busy": false, "searching": false, "activity": NSNull(), "keyword": ""], force: true)
    }

    func webView(
        _ webView: WKWebView,
        decidePolicyFor navigationAction: WKNavigationAction,
        decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
    ) {
        if navigationAction.navigationType == .linkActivated,
           let url = navigationAction.request.url,
           isLocalGo(url) {
            openSignedInNote(url)
            decisionHandler(.cancel)
            return
        }
        if navigationAction.navigationType == .linkActivated,
           let url = navigationAction.request.url,
           let scheme = url.scheme?.lowercased(),
           scheme == "http" || scheme == "https" {
            NSWorkspace.shared.open(url)
            decisionHandler(.cancel)
            return
        }
        decisionHandler(.allow)
    }
}

extension AppDelegate: WKScriptMessageHandler {
    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.name == "pet", let body = message.body as? String else { return }
        let open = body == "open"
        if Thread.isMainThread {
            setThoughtOpen(open)
        } else {
            DispatchQueue.main.async { self.setThoughtOpen(open) }
        }
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.activate(ignoringOtherApps: true)
app.run()
