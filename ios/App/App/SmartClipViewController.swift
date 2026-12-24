import Capacitor

class SmartClipViewController: CAPBridgeViewController {
    override open func capacitorDidLoad() {
        bridge?.registerPluginInstance(FilePickPlugin())
    }
}
