import AppKit
import WebKit

// Exercise the actual WebKit console without loading audio or reading model files.
func testStudio(_ studio: Studio) {
    let output = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
    let skins = ["Amber Studio Console", "Green Phosphor", "Blue Analyzer Glass", "Steel Rack", "Silver Faceplate"]
    let names = ["amber", "green", "blue", "steel", "silver"]
    let demo = """
    (() => {
      // Display data only. No audio is synthesized or played.
      const bins = Array.from({length: 4050}, (_, i) => {
        const t=i/4050, phrase = (t*4.2)%1, beat = (t*31.8 + 0.4*Math.sin(t*20))%1;
        const body = Math.min(1, phrase*25)*Math.min(1, Math.max(0, .92-phrase)*13);
        const note = Math.pow(Math.sin(Math.PI*beat), .6);
        return .007 + body*(.05 + .74*note)*(.65 + .26*Math.cos(42*t) + .09*Math.sin(120*t))*(.3+Math.random()*.7);
      });
      const file = {seconds: 18.6, rate: 48000, channels: 1, peak: -4.75, bins};
      update({ready:true, busy:'', voice:'Studio Alto', library:['Studio Alto'],
        source:'Lead Take.wav', model:'Studio Alto.pth', index:'Studio Alto.index',
        wav:{...file,name:'Lead Take.wav'}, out:{...file,name:'Lead Take - Alto.wav'},
        output:'Lead Take - Alto.wav', slot:'out',
        result:{input:-4.75,output:-4.75,unit:'dBFS peak',subtype:'PCM_24'}});
      update({position:7.2});
      return Array.from(document.getElementById('skin').options, o=>o.value)
    })()
    """
    func capture(_ i: Int) {
        if i == skins.count { exit(0) }
        studio.emit(["skin":skins[i]])
        DispatchQueue.main.asyncAfter(deadline:.now()+0.45) {
            studio.ui.evaluateJavaScript("""
            document.body.dataset.skin === '\(i)' && document.querySelector('h1').textContent === 'Featuring'
            && document.querySelectorAll('canvas').length === 3 && document.body.scrollHeight <= innerHeight
            && document.getElementById('print').textContent === 'Convert to WAV'
            """) { ok, error in
                guard error == nil, ok as? Bool == true else { exit(3) }
                studio.ui.takeSnapshot(with:nil) { image,error in
                    guard let bytes=image?.tiffRepresentation, let rep=NSBitmapImageRep(data:bytes),
                          let data=rep.representation(using:.jpeg,properties:[.compressionFactor:0.92]) else { exit(4) }
                    do { try data.write(to:output.appendingPathComponent(names[i]+".jpg")) }
                    catch { print(error); exit(5) }
                    print(skins[i], rep.pixelsWide, rep.pixelsHigh)
                    capture(i+1)
                }
            }
        }
    }
    studio.ui.evaluateJavaScript(demo) { value,error in
        guard error == nil, value as? [String] == skins else { print(error as Any); exit(2) }
        capture(0)
    }
}
