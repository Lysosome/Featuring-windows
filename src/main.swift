import AppKit
import AVFoundation
import WebKit
import UniformTypeIdentifiers

typealias Object = [String: Any]
let fm = FileManager.default
let resources = Bundle.main.resourceURL!
let support = fm.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/Vocal Converter")
let library = support.appendingPathComponent("Voice Models")
let extensions = ["wav","pth","index"]

// Receive file URLs from Finder, keeping all file system access in the native host.
final class Console: WKWebView {
    var drop: (([URL])->Bool)?
    override func draggingEntered(_ sender: NSDraggingInfo) -> NSDragOperation {
        guard sender.draggingPasteboard.canReadObject(forClasses: [NSURL.self], options: [.urlReadingFileURLsOnly:true]) else {return []}
        evaluateJavaScript("document.body.classList.add('drag')")
        return .copy
    }
    override func draggingUpdated(_ sender: NSDraggingInfo) -> NSDragOperation { .copy }
    override func draggingExited(_ sender: NSDraggingInfo?) {
        evaluateJavaScript("document.body.classList.remove('drag')")
    }
    override func prepareForDragOperation(_ sender: NSDraggingInfo) -> Bool { true }
    override func performDragOperation(_ sender: NSDraggingInfo) -> Bool {
        draggingExited(sender)
        let urls = sender.draggingPasteboard.readObjects(forClasses:[NSURL.self], options:[.urlReadingFileURLsOnly:true]) as? [URL] ?? []
        return drop?(urls) ?? false
    }
}

func inspectAudio(_ url: URL) throws -> Object {
    let file = try AVAudioFile(forReading:url)
    let sr = file.processingFormat.sampleRate
    let frames = Int(file.length)
    let count = Int(file.processingFormat.channelCount)
    guard frames > 0, let buffer = AVAudioPCMBuffer(pcmFormat:file.processingFormat, frameCapacity:8192) else {throw CocoaError(.fileReadCorruptFile)}
    var start = 0
    var bins = [Float](repeating:0, count:min(8192, frames))
    while start < frames {
        try file.read(into:buffer)
        let n = Int(buffer.frameLength)
        guard let data = buffer.floatChannelData, n>0 else {throw CocoaError(.fileReadCorruptFile)}
        for c in 0..<count {
            for i in 0..<n {
                let p = min(bins.count-1,(start+i)*bins.count/frames)
                bins[p] = max(bins[p],abs(data[c][i]))
            }
        }
        start += n
    }
    let peak = bins.max() ?? 0
    guard peak.isFinite else {throw CocoaError(.fileReadCorruptFile)}
    return ["name":url.lastPathComponent,"rate":sr,"seconds":Double(frames)/sr,"channels":count,
            "bins":bins, "peak":20*log10(max(peak,1e-12))]
}

final class Studio: NSObject, NSApplicationDelegate, WKScriptMessageHandler, WKNavigationDelegate, NSWindowDelegate {
    var window: NSWindow!
    var ui: Console!
    var files = [String:URL]()
    var voices = [String:URL]()
    var saved = ""
    var player: AVAudioPlayer?
    var position = 0.0
    var slot = "wav"
    var task: Process?
    var settingUp = false, cancelled = false, ready = false
    var output: URL?
    var sourceID = UUID()
    var pending = [URL]()
    var loaded = false

    func applicationDidFinishLaunching(_ notification: Notification) {
        let menu = NSMenu()
        let item = menu.addItem(withTitle:"Featuring",action:nil,keyEquivalent:"")
        item.submenu = NSMenu()
        item.submenu?.addItem(withTitle:"Hide Featuring",action:#selector(NSApplication.hide(_:)),keyEquivalent:"h")
        item.submenu?.addItem(withTitle:"Quit Featuring",action:#selector(NSApplication.terminate(_:)),keyEquivalent:"q")
        let edit = menu.addItem(withTitle:"Edit",action:nil,keyEquivalent:"")
        edit.submenu = NSMenu()
        for (label, key, command) in [("Undo","z","undo:"),("Cut","x","cut:"),("Copy","c","copy:"),("Paste","v","paste:"),("Select All","a","selectAll:")] {
            edit.submenu?.addItem(withTitle:label,action:Selector(command),keyEquivalent:key)
        }
        NSApp.mainMenu = menu
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.userContentController.add(self,name:"host")
        let size = NSRect(x:0,y:0,width:1020,height:674)
        ui = Console(frame:size,configuration:config)
        ui.navigationDelegate = self
        ui.registerForDraggedTypes([.fileURL])
        ui.drop = { [weak self] in self?.accept($0) ?? false }
        window = NSWindow(contentRect:size,styleMask:[.titled,.resizable,.closable,.miniaturizable],backing:.buffered,defer:false)
        window.contentMinSize = NSSize(width:820,height:590)
        window.title = "Featuring"
        window.appearance = NSAppearance(named:.darkAqua)
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.contentView = ui
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps:true)
        do {
            let html = try String(contentsOf:resources.appendingPathComponent("studio.html"),encoding:.utf8)
            ui.loadHTMLString(html,baseURL:nil)
        } catch {NSApp.presentError(error)}
        Timer.scheduledTimer(withTimeInterval:0.05,repeats:true) { [weak self] _ in
            guard let self = self, let p = self.player else {return}
            if p.isPlaying {self.position = p.currentTime}
            else {self.position = 0; self.player = nil}
            self.transport()
        }
    }

    func webView(_ webView:WKWebView, decidePolicyFor action:WKNavigationAction,
                 decisionHandler:@escaping (WKNavigationActionPolicy)->Void) {
        decisionHandler(action.request.url?.absoluteString == "about:blank" ? .allow : .cancel)
    }
    func webView(_ webView:WKWebView,didFinish navigation:WKNavigation!) {
        loaded = true
        emit(["skin":UserDefaults.standard.string(forKey:"surface") ?? "Amber Studio Console"])
        #if UITEST
        testStudio(self)
        #else
        refresh()
        if !pending.isEmpty {_ = accept(pending); pending=[]}
        launch(["ready"])
        #endif
    }
    func application(_ application:NSApplication,open urls:[URL]) {
        if loaded {_ = accept(urls)} else {pending += urls}
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication)->Bool {true}
    func windowShouldClose(_ sender:NSWindow)->Bool {
        if task == nil {return true}
        info(settingUp ? "Wait for setup to finish." : "Cancel the conversion before closing.")
        return false
    }
    func applicationShouldTerminate(_ sender:NSApplication)->NSApplication.TerminateReply {
        windowShouldClose(window) ? .terminateNow : .terminateCancel
    }
    func emit(_ state:Object) {
        ui.callAsyncJavaScript("window.update(data)",arguments:["data":state],in:nil,in:.page,completionHandler:nil)
    }
    func info(_ text:String){emit(["status":text])}
    func problem(_ text:String) {
        info("Check your files and try again.")
        let alert = NSAlert()
        alert.messageText="Featuring"
        alert.informativeText=text
        alert.beginSheetModal(for:window)
    }
    func refresh(){
        voices.removeAll()
        for url in (try? fm.contentsOfDirectory(at:library,includingPropertiesForKeys:nil,options:.skipsHiddenFiles)) ?? [] {
            if fm.fileExists(atPath:url.appendingPathComponent("model.pth").path){voices[url.lastPathComponent]=url}
        }
        emit(["library":voices.keys.sorted{$0.localizedStandardCompare($1) == .orderedAscending}])
        showFiles()
    }
    func showFiles() {
        emit(["voice":saved,"model":files["pth"]?.lastPathComponent ?? "",
              "index":files["index"]?.lastPathComponent ?? "", "source":files["wav"]?.lastPathComponent ?? ""])
    }
    func load(_ name:String) {
        guard let folder=voices[name] else {return}
        let model=folder.appendingPathComponent("model.pth")
        let index=folder.appendingPathComponent("model.index")
        guard fm.fileExists(atPath:model.path) else {refresh(); info("Voice unavailable."); return}
        saved=name
        files["pth"]=model
        files["index"]=fm.fileExists(atPath:index.path) ? index : nil
        showFiles()
        info("Loaded \(name).")
    }
    func save() throws {
        guard let model=files["pth"] else {info("Choose a .pth model first.");return}
        guard saved.isEmpty else {info("This voice is already saved.");return}
        try fm.createDirectory(at:library,withIntermediateDirectories:true)
        let folder=library.appendingPathComponent(".import-"+UUID().uuidString)
        try fm.createDirectory(at:folder,withIntermediateDirectories:false)
        defer {try? fm.removeItem(at:folder)}
        let stem = model.lastPathComponent == "model.pth" ? model.deletingLastPathComponent().lastPathComponent : model.deletingPathExtension().lastPathComponent
        let base = String(stem.trimmingCharacters(in:CharacterSet(charactersIn:". ")).prefix(60))
        let title = base.isEmpty ? "Voice" : base
        var name=title, i=2
        while fm.fileExists(atPath:library.appendingPathComponent(name).path) {name="\(title) (\(i))";i+=1}
        try fm.copyItem(at:model.resolvingSymlinksInPath(),to:folder.appendingPathComponent("model.pth"))
        if let index=files["index"] {try fm.copyItem(at:index.resolvingSymlinksInPath(),to:folder.appendingPathComponent("model.index"))}
        try fm.moveItem(at:folder,to:library.appendingPathComponent(name))
        refresh();load(name)
        info("Saved \(name) in your voice library.")
    }

    func accept(_ urls:[URL])->Bool {
        guard (task == nil || (!ready && !settingUp)), !urls.isEmpty else {return false}
        var batch=[String:URL]()
        for url in urls {
            let ext=url.pathExtension.lowercased()
            guard url.isFileURL,extensions.contains(ext),batch[ext]==nil,
                  fm.isReadableFile(atPath:url.path), (try? url.resourceValues(forKeys:[.isRegularFileKey]).isRegularFile)==true else {
                info("Drop one WAV, one PTH and an optional INDEX file.");return false
            }
            batch[ext]=url
        }
        if let model=batch["pth"], files["pth"] != model {files["index"]=nil}
        if batch["pth"] != nil || batch["index"] != nil {saved=""}
        files.merge(batch){_,new in new}
        if let source=batch["wav"] {
            stop(reset:true);slot="wav"; files["out"]=nil
            sourceID=UUID()
            emit(["reset":true])
            analyze(source,"wav")
        }
        showFiles()
        info(batch["pth"] == nil ? "Files loaded." : "Use Save Voice to keep this model and its index.")
        return true
    }
    func analyze(_ url:URL,_ key:String){
        let id=sourceID
        DispatchQueue.global(qos:.userInitiated).async {
            let data=try? inspectAudio(url)
            DispatchQueue.main.async {
                guard id==self.sourceID,self.files[key]==url else {return}
                if let data = data {self.emit([key:data])} else {self.info("Couldn’t read the WAV preview. Check its format.")}
            }
        }
    }

    func transport(){emit(["position":position,"playing":player?.isPlaying ?? false,"slot":slot])}
    func stop(reset:Bool=false){
        if let p=player {position=p.currentTime;p.stop();player=nil}
        if reset {position=0}
        transport()
    }
    func play(_ key:String) throws {
        guard let url=files[key] else {return}
        stop()
        slot=key
        let p=try AVAudioPlayer(contentsOf:url)
        p.currentTime=position<p.duration ? position : 0
        #if UITEST
        p.volume=0
        #endif
        guard p.play() else {throw CocoaError(.fileReadUnknown)}
        player=p
        transport()
    }

    func choose(_ ext:String) {
        guard extensions.contains(ext) else {return}
        let panel=NSOpenPanel()
        panel.directoryURL=fm.homeDirectoryForCurrentUser.appendingPathComponent("Downloads")
        panel.canChooseDirectories=false
        panel.message="Choose a .\(ext) file"
        panel.beginSheetModal(for:window){ answer in
            guard answer == .OK,let url=panel.url else {return}
            if url.pathExtension.lowercased()==ext {_ = self.accept([url])}
            else {self.info("Please choose a .\(ext) file.")}
        }
    }
    func export(_ data:Object) {
        guard let source=files["wav"],let model=files["pth"],
              let pitch=data["pitch"] as? Int, let mix=data["mix"] as? Int,
              let quality=data["quality"] as? String,let mode=data["mode"] as? String else {
            info("Choose a dry WAV and a voice model first.");return
        }
        let panel=NSSavePanel()
        panel.allowedContentTypes=[.wav]
        panel.nameFieldStringValue=source.deletingPathExtension().lastPathComponent+"-converted.wav"
        panel.beginSheetModal(for:window){ answer in
            guard answer == .OK,let url=panel.url else {return}
            self.stop(reset:true)
            self.output=url
            self.launch(["convert",source.path,model.path,self.files["index"]?.path ?? "",
                         String(pitch),url.path,quality,mode,String(Double(mix)/100)])
        }
    }
    func launch(_ args:[String]) {
        guard task==nil else {return}
        let process=Process(), pipe=Pipe()
        let runtime=resources.appendingPathComponent("runtime")
        process.executableURL=runtime.appendingPathComponent("bin/python3.12")
        process.arguments=[resources.appendingPathComponent("converter.py").path]+args
        var env=ProcessInfo.processInfo.environment
        env.removeValue(forKey:"PYTHONPATH")
        env["PYTHONHOME"]=runtime.path
        env["PYTHONNOUSERSITE"]="1";env["PYTHONDONTWRITEBYTECODE"]="1";env["PYTHONUNBUFFERED"]="1"
        env["PATH"]=resources.appendingPathComponent("bin").path+":/usr/bin:/bin:/usr/sbin:/sbin"
        process.environment=env
        process.standardOutput=pipe;process.standardError=pipe
        do {try process.run()} catch {problem(error.localizedDescription);return}
        task=process;settingUp=args[0]=="setup";cancelled=false
        emit(["busy":args[0],"status":args[0]=="convert" ? "Starting conversion…" : "Checking engine…"])
        DispatchQueue.global(qos:.userInitiated).async {
            var final=Object(),tail=""
            while true {
                let chunk=pipe.fileHandleForReading.availableData
                if chunk.isEmpty {break}
                tail+=String(decoding:chunk,as:UTF8.self)
                while let end=tail.firstIndex(of:"\n"){
                    let line=String(tail[..<end]);tail.removeSubrange(...end)
                    if line.hasPrefix("VC "),let obj=try? JSONSerialization.jsonObject(with:Data(line.dropFirst(3).utf8)) as? Object {
                        if let text=obj["status"] as? String {DispatchQueue.main.async{ self.info(text) }}
                        else {final=obj}
                    } else if !line.isEmpty {final=["error":String(line.suffix(500))]}
                }
            }
            process.waitUntilExit()
            let result=final
            DispatchQueue.main.async {self.finished(result)}
        }
    }
    func finished(_ data:Object) {
        task=nil;settingUp=false
        emit(["busy":""])
        if let ok=data["ready"] as? Bool {
            ready=ok
            let prompt=files.isEmpty ? "Drop a WAV, PTH or INDEX file anywhere on the console." : "Files loaded."
            emit(["ready":ok,"status":ok ? prompt : "Set up the engine to start converting."])
        } else if let result=data["result"] as? Object,let url=output {
            stop(reset:true);files["out"]=url;slot="out"
            analyze(url,"out")
            emit(["result":result,"output":url.lastPathComponent,"slot":slot])
        } else if cancelled {info("Conversion cancelled.")}
        else {problem(data["error"] as? String ?? "Engine stopped unexpectedly.")}
    }
    func userContentController(_ controller:WKUserContentController,didReceive message:WKScriptMessage) {
        guard message.frameInfo.isMainFrame,let data=message.body as? Object,let action=data["action"] as? String else {return}
        let value=data["value"] as? String ?? ""
        do {
            if action=="skin" {UserDefaults.standard.set(value,forKey:"surface");return}
            if action=="cancel",!settingUp,let task=task,task.isRunning {cancelled=true;task.terminate();info("Cancelling…");return}
            guard task==nil else {return}
            switch action {
            case "pick": choose(value)
            case "load":load(value)
            case "save":try save()
            case "clear":files["index"]=nil;saved="";showFiles();info("Index cleared.")
            case "convert": if ready {export(data)} else {launch(["setup"])}
            case "reveal":if let url=files["out"] {NSWorkspace.shared.activateFileViewerSelecting([url])}
            case "listen":if value=="wav" || value=="out" {try play(value)}
            case "toggle":if player != nil {stop()} else {try play(slot)}
            case "stop":stop(reset:true)
            case "seek": if let time=data["value"] as? Double {position=max(0,time);player?.currentTime=position;transport()}
            default:break
            }
        } catch {problem(error.localizedDescription)}
    }
}
let app=NSApplication.shared
let studio=Studio()
app.delegate=studio
app.setActivationPolicy(.regular)
app.run()
