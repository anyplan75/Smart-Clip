import Capacitor
import UniformTypeIdentifiers
import UIKit

/// 아이폰·아이패드에서 주소 글자 파일을 고릅니다.
@objc(FilePickPlugin)
public class FilePickPlugin: CAPPlugin, CAPBridgedPlugin, UIDocumentPickerDelegate {
    public let identifier = "FilePickPlugin"
    public let jsName = "FilePick"
    public let pluginMethods: [CAPPluginMethod] = [
        CAPPluginMethod(name: "pickText", returnType: CAPPluginReturnPromise)
    ]

    private var pendingCall: CAPPluginCall?

    @objc func pickText(_ call: CAPPluginCall) {
        pendingCall = call
        DispatchQueue.main.async {
            let types: [UTType] = [.plainText, .utf8PlainText, .commaSeparatedText, .text]
            let picker = UIDocumentPickerViewController(forOpeningContentTypes: types, asCopy: true)
            picker.delegate = self
            picker.allowsMultipleSelection = true
            self.bridge?.viewController?.present(picker, animated: true)
        }
    }

    public func documentPicker(_ controller: UIDocumentPickerViewController, didPickDocumentsAt urls: [URL]) {
        var chunks: [String] = []
        for url in urls {
            let accessed = url.startAccessingSecurityScopedResource()
            defer {
                if accessed { url.stopAccessingSecurityScopedResource() }
            }
            if let text = try? String(contentsOf: url, encoding: .utf8) {
                chunks.append(text)
            } else if let data = try? Data(contentsOf: url), let text = String(data: data, encoding: .utf8) {
                chunks.append(text)
            }
        }
        pendingCall?.resolve(["text": chunks.joined(separator: "\n")])
        pendingCall = nil
    }

    public func documentPickerWasCancelled(_ controller: UIDocumentPickerViewController) {
        pendingCall?.resolve(["text": ""])
        pendingCall = nil
    }
}
