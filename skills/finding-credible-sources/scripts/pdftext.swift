// Extract a PDF's text with PDFKit, one form feed (\f) between pages, so page numbers survive.
// Usage: swift pdftext.swift in.pdf out.txt
import Foundation
import PDFKit

let args = CommandLine.arguments
guard args.count == 3, let doc = PDFDocument(url: URL(fileURLWithPath: args[1])) else {
    FileHandle.standardError.write("usage: swift pdftext.swift in.pdf out.txt (or unreadable PDF)\n".data(using: .utf8)!)
    exit(1)
}
if doc.isLocked {
    FileHandle.standardError.write("PDF is locked/encrypted: no text extracted\n".data(using: .utf8)!)
    try "".write(toFile: args[2], atomically: true, encoding: .utf8)
    exit(0)
}
var pages: [String] = []
for i in 0..<doc.pageCount {
    pages.append(doc.page(at: i)?.string ?? "")
}
try pages.joined(separator: "\n\u{0C}\n").write(toFile: args[2], atomically: true, encoding: .utf8)
