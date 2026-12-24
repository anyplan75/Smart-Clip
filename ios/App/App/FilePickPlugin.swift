import Capacitor
import UniformTypeIdentifiers
import UIKit

/// 아이폰·아이패드에서 주소 글자 파일이나 사진·영상을 고릅니다.
@objc(FilePickPlugin)
public class FilePickPlugin: CAPPlugin, CAPBridgedPlugin, UIDocumentPickerDelegate {
    public let identifier = "FilePickPlugin"
    public let jsName = "FilePick"
    public let pluginMethods: [CAPPluginMethod] = [
        CAPPluginMethod(name: "pickText", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "pickMedia", returnType: CAPPluginReturnPromise)
    ]

    private var pendingCall: CAPPluginCall?
    private var mediaMode = false

    @objc func pickText(_ call: CAPPluginCall) {
        pendingCall = call
        mediaMode = false
        DispatchQueue.main.async {
            let types: [UTType] = [.plainText, .utf8PlainText, .commaSeparatedText, .text]
            let picker = UIDocumentPickerViewController(forOpeningContentTypes: types, asCopy: true)
            picker.delegate = self
            picker.allowsMultipleSelection = true
            self.bridge?.viewController?.present(picker, animated: true)
        }
    }

    @objc func pickMedia(_ call: CAPPluginCall) {
        pendingCall = call
        mediaMode = true
        DispatchQueue.main.async {
            let types: [UTType] = [.movie, .mpeg4Movie, .quickTimeMovie, .image, .jpeg, .png, .heic]
            let picker = UIDocumentPickerViewController(forOpeningContentTypes: types, asCopy: true)
            picker.delegate = self
            picker.allowsMultipleSelection = true
            self.bridge?.viewController?.present(picker, animated: true)
        }
    }

    public func documentPicker(_ controller: UIDocumentPickerViewController, didPickDocumentsAt urls: [URL]) {
        if mediaMode {
            var files: [[String: String]] = []
            for url in urls {
                let accessed = url.startAccessingSecurityScopedResource()
                defer {
                    if accessed { url.stopAccessingSecurityScopedResource() }
                }
                if let data = try? Data(contentsOf: url) {
                    files.append([
                        "name": url.lastPathComponent,
                        "mime": mimeType(for: url),
                        "data": data.base64EncodedString()
                    ])
                }
            }
            pendingCall?.resolve(["files": files])
            pendingCall = nil
            mediaMode = false
            return
        }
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
        if mediaMode {
            pendingCall?.resolve(["files": []])
        } else {
            pendingCall?.resolve(["text": ""])
        }
        pendingCall = nil
        mediaMode = false
    }

    private func mimeType(for url: URL) -> String {
        switch url.pathExtension.lowercased() {
        case "mp4": return "video/mp4"
        case "mov": return "video/quicktime"
        case "png": return "image/png"
        case "heic": return "image/heic"
        default: return "image/jpeg"
        }
    }
}
