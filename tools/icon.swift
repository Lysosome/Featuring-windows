import AppKit

let image = NSImage(size: NSSize(width: 1024, height: 1024), flipped: false) { _ in
    func color(_ hex: UInt32, alpha: CGFloat = 1) -> NSColor {
        NSColor(srgbRed: CGFloat(hex >> 16) / 255,
                green: CGFloat((hex >> 8) & 255) / 255,
                blue: CGFloat(hex & 255) / 255, alpha: alpha)
    }
    let tile = NSBezierPath(roundedRect: NSRect(x: 88, y: 88, width: 848, height: 848),
                            xRadius: 190, yRadius: 190)
    NSGraphicsContext.saveGraphicsState()
    let shadow = NSShadow()
    shadow.shadowColor = color(0x000000, alpha: 0.40)
    shadow.shadowBlurRadius = 25
    shadow.shadowOffset = NSSize(width: 0, height: -15)
    shadow.set()
    color(0x171a20).setFill()
    tile.fill()
    NSGraphicsContext.restoreGraphicsState()
    NSGradient(starting: color(0x303641), ending: color(0x12151b))!.draw(in: tile, angle: -90)
    color(0x5a626c).setStroke()
    tile.lineWidth = 7
    tile.stroke()

    let bezelRect = NSRect(x: 236, y: 236, width: 552, height: 552)
    let bezel = NSBezierPath(ovalIn: bezelRect)
    NSGradient(starting: color(0x0d1015), ending: color(0x343943))!.draw(in: bezel, angle: -90)
    color(0x6b4a34).setStroke()
    bezel.lineWidth = 6
    bezel.stroke()
    let ring = NSBezierPath(ovalIn: bezelRect.insetBy(dx: 24, dy: 24))
    color(0xd38e4a).setStroke()
    ring.lineWidth = 5
    ring.stroke()

    for (index, height) in [58, 125, 198, 276, 198, 125, 58].enumerated() {
        let bar = NSBezierPath(roundedRect: NSRect(x: 347 + index * 49, y: 512 - height / 2,
                                                  width: 36, height: height),
                               xRadius: 18, yRadius: 18)
        NSGradient(starting: color(0xffdd9f), ending: color(0xe68a42))!.draw(in: bar, angle: -90)
    }
    return true
}
let bitmap = NSBitmapImageRep(data: image.tiffRepresentation!)!
let output = URL(fileURLWithPath: CommandLine.arguments[1])
try bitmap.representation(using: .png, properties: [:])!.write(to: output)
