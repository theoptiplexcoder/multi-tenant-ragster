import { useEffect, useState } from 'react'
import { FileText, LoaderCircle } from 'lucide-react'
import { Document as PdfDocument, Page as PdfPage, pdfjs } from 'react-pdf'

pdfjs.GlobalWorkerOptions.workerSrc = new URL('pdfjs-dist/build/pdf.worker.min.mjs', import.meta.url).toString()

export default function PdfViewer({ file }: { file: string }) {
  const [pages, setPages] = useState(0)
  const [page, setPage] = useState(1)
  const [scale, setScale] = useState(1)
  const [error, setError] = useState(false)
  useEffect(() => { setPage(1); setError(false) }, [file])
  return <div className="pdf-viewer">
    <div className="pdf-controls"><button title="Previous page" disabled={page <= 1} onClick={() => setPage(v => v - 1)}>‹</button><span>{page}<small> / {pages || '—'}</small></span><button title="Next page" disabled={page >= pages} onClick={() => setPage(v => v + 1)}>›</button><i /><button title="Zoom out" onClick={() => setScale(v => Math.max(.55, v - .15))}>−</button><span className="zoom-label">{Math.round(scale * 100)}%</span><button title="Zoom in" onClick={() => setScale(v => Math.min(1.8, v + .15))}>+</button></div>
    {error ? <div className="viewer-empty"><FileText size={24} /><p>This PDF could not be rendered.</p></div> : <div className="pdf-scroll"><PdfDocument file={file} onLoadSuccess={({ numPages }) => setPages(numPages)} onLoadError={() => setError(true)} loading={<div className="pdf-loading"><LoaderCircle className="spin" />Opening PDF</div>} error={<div className="pdf-loading">This PDF could not be opened.</div>}><PdfPage pageNumber={page} scale={scale} renderTextLayer renderAnnotationLayer /></PdfDocument></div>}
  </div>
}
