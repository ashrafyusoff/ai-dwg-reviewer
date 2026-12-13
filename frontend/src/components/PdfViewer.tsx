import { useEffect, useRef, useState } from 'react'
import {
  ChevronLeft,
  ChevronRight,
  Download,
  Maximize2,
  ScanSearch,
  ZoomIn,
  ZoomOut,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import type { ReviewFindingStatus } from '@/types/api'

export interface PdfAnnotation {
  id: number
  seq: number
  page: number
  bbox: number[] // normalized [x0, y0, x1, y1]
  status: ReviewFindingStatus
  label: string
}

interface PdfViewerProps {
  pageCount: number
  pageUrl: (page: number, dpi: number) => string
  downloadUrl?: string
  fileName?: string
  annotations?: PdfAnnotation[]
  selectedAnnotationId?: number | null
  onSelectAnnotation?: (id: number) => void
  page?: number
  onPageChange?: (page: number) => void
  className?: string
  defaultDpi?: number
}

const BOX_COLORS: Record<ReviewFindingStatus, string> = {
  PASS: 'border-emerald-600 bg-emerald-500/15 hover:bg-emerald-500/25',
  FAIL: 'border-red-600 bg-red-500/20 hover:bg-red-500/30',
  DOUBLE_CHECK: 'border-amber-500 bg-amber-400/20 hover:bg-amber-400/30',
  NOT_CHECKED: 'border-slate-500 bg-slate-400/15 hover:bg-slate-400/25',
}

export function PdfViewer({
  pageCount,
  pageUrl,
  downloadUrl,
  fileName,
  annotations = [],
  selectedAnnotationId,
  onSelectAnnotation,
  page: controlledPage,
  onPageChange,
  className,
  defaultDpi = 160,
}: PdfViewerProps) {
  const [internalPage, setInternalPage] = useState(1)
  const currentPage = controlledPage ?? internalPage
  const setPage = (p: number) => {
    const clamped = Math.max(1, Math.min(pageCount || 1, p))
    setInternalPage(clamped)
    onPageChange?.(clamped)
  }

  const [zoom, setZoom] = useState(1)
  const [hires, setHires] = useState(false)
  const [pan, setPan] = useState({ x: 0, y: 0 })
  const [dragging, setDragging] = useState(false)
  const dragStart = useRef({ x: 0, y: 0, panX: 0, panY: 0 })
  const [imgLoading, setImgLoading] = useState(true)
  const [imgError, setImgError] = useState(false)

  const dpi = hires ? 300 : defaultDpi
  const src = pageUrl(currentPage, dpi)

  useEffect(() => {
    setImgLoading(true)
    setImgError(false)
  }, [src])

  // When an annotation is selected from the right panel, jump to its page and reset pan to inspect clearly
  useEffect(() => {
    if (!selectedAnnotationId) return
    const target = annotations.find((a) => a.id === selectedAnnotationId)
    if (target && target.page !== currentPage) {
      setPage(target.page)
    }
  }, [selectedAnnotationId])

  const pageAnnotations = annotations.filter((a) => a.page === currentPage && a.bbox?.length === 4)

  const handleWheel = (e: React.WheelEvent) => {
    if (e.ctrlKey || e.metaKey) {
      e.preventDefault()
      const delta = e.deltaY < 0 ? 0.15 : -0.15
      setZoom((z) => Math.max(0.4, Math.min(4, Number((z + delta).toFixed(2)))))
    }
  }

  const startDrag = (e: React.MouseEvent) => {
    if ((e.target as HTMLElement).dataset.annotation) return
    setDragging(true)
    dragStart.current = { x: e.clientX, y: e.clientY, panX: pan.x, panY: pan.y }
  }

  const onDrag = (e: React.MouseEvent) => {
    if (!dragging) return
    setPan({
      x: dragStart.current.panX + (e.clientX - dragStart.current.x),
      y: dragStart.current.panY + (e.clientY - dragStart.current.y),
    })
  }

  const endDrag = () => setDragging(false)

  const resetView = () => {
    setZoom(1)
    setPan({ x: 0, y: 0 })
  }

  return (
    <div className={cn('flex flex-col border rounded-md bg-slate-100 dark:bg-slate-950 overflow-hidden', className)}>
      {/* Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 border-b bg-card text-xs">
        <div className="flex items-center gap-1.5">
          <Button
            variant="outline"
            size="icon"
            className="h-7 w-7"
            disabled={currentPage <= 1}
            onClick={() => setPage(currentPage - 1)}
            title="Previous page"
          >
            <ChevronLeft className="h-4 w-4" />
          </Button>
          <span className="px-1.5 font-medium tabular-nums">
            Page {currentPage} / {pageCount || 1}
          </span>
          <Button
            variant="outline"
            size="icon"
            className="h-7 w-7"
            disabled={currentPage >= pageCount}
            onClick={() => setPage(currentPage + 1)}
            title="Next page"
          >
            <ChevronRight className="h-4 w-4" />
          </Button>
          {pageAnnotations.length > 0 && (
            <span className="ml-2 text-muted-foreground">
              {pageAnnotations.length} highlighted region{pageAnnotations.length === 1 ? '' : 's'}
            </span>
          )}
        </div>

        <div className="flex items-center gap-1">
          <Button
            variant="outline"
            size="icon"
            className="h-7 w-7"
            onClick={() => setZoom((z) => Math.max(0.4, Number((z - 0.25).toFixed(2))))}
            title="Zoom out"
          >
            <ZoomOut className="h-3.5 w-3.5" />
          </Button>
          <span className="w-12 text-center font-mono tabular-nums">{Math.round(zoom * 100)}%</span>
          <Button
            variant="outline"
            size="icon"
            className="h-7 w-7"
            onClick={() => setZoom((z) => Math.min(4, Number((z + 0.25).toFixed(2))))}
            title="Zoom in"
          >
            <ZoomIn className="h-3.5 w-3.5" />
          </Button>
          <Button variant="outline" size="sm" className="h-7 px-2 text-xs" onClick={resetView} title="Reset zoom and pan">
            <Maximize2 className="h-3.5 w-3.5 mr-1" />
            Fit
          </Button>
          <Button
            variant={hires ? 'default' : 'outline'}
            size="sm"
            className="h-7 px-2 text-xs"
            onClick={() => setHires((v) => !v)}
            title="Toggle 300 DPI high-resolution rendering for small dimensions"
          >
            <ScanSearch className="h-3.5 w-3.5 mr-1" />
            {hires ? '300 DPI' : 'HD'}
          </Button>
          {downloadUrl && (
            <a href={downloadUrl} target="_blank" rel="noreferrer" download={fileName}>
              <Button variant="outline" size="sm" className="h-7 px-2 text-xs">
                <Download className="h-3.5 w-3.5 mr-1" />
                PDF
              </Button>
            </a>
          )}
        </div>
      </div>

      {/* Interactive Canvas */}
      <div
        className={cn(
          'relative flex-1 min-h-[380px] overflow-auto flex items-center justify-center select-none p-4',
          dragging ? 'cursor-grabbing' : 'cursor-grab',
        )}
        onWheel={handleWheel}
        onMouseDown={startDrag}
        onMouseMove={onDrag}
        onMouseUp={endDrag}
        onMouseLeave={endDrag}
      >
        {imgError ? (
          <div className="text-sm text-destructive bg-card border rounded p-4">
            Unable to render page {currentPage}. Ensure the original PDF exists in local storage.
          </div>
        ) : (
          <div
            className="relative inline-block shadow-md bg-white origin-center transition-transform duration-75"
            style={{ transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})` }}
          >
            <img
              src={src}
              alt={`Drawing page ${currentPage}`}
              draggable={false}
              onLoad={() => setImgLoading(false)}
              onError={() => {
                setImgLoading(false)
                setImgError(true)
              }}
              className="block max-w-full max-h-[72vh] object-contain"
            />
            {imgLoading && (
              <div className="absolute inset-0 flex items-center justify-center bg-white/70 text-xs text-slate-600">
                Rendering page {currentPage} ({dpi} DPI)...
              </div>
            )}

            {/* Highlighted finding regions */}
            {!imgLoading &&
              pageAnnotations.map((ann) => {
                const [x0, y0, x1, y1] = ann.bbox
                const isSelected = ann.id === selectedAnnotationId
                return (
                  <button
                    key={ann.id}
                    type="button"
                    data-annotation="true"
                    onClick={(e) => {
                      e.stopPropagation()
                      onSelectAnnotation?.(ann.id)
                    }}
                    title={`#${ann.seq} [${ann.status}] ${ann.label}`}
                    style={{
                      left: `${Math.max(0, x0 * 100 - 0.4)}%`,
                      top: `${Math.max(0, y0 * 100 - 0.5)}%`,
                      width: `${Math.max(2, (x1 - x0) * 100 + 0.8)}%`,
                      height: `${Math.max(1.8, (y1 - y0) * 100 + 1.0)}%`,
                    }}
                    className={cn(
                      'absolute border-2 rounded-xs transition-all cursor-pointer',
                      BOX_COLORS[ann.status] ?? BOX_COLORS.NOT_CHECKED,
                      isSelected && 'ring-2 ring-blue-600 ring-offset-1 z-20 scale-[1.03]',
                    )}
                  >
                    <span
                      className={cn(
                        'absolute -top-4 -left-0.5 px-1 rounded-xs text-[9px] font-bold leading-tight text-white shadow-xs',
                        ann.status === 'FAIL'
                          ? 'bg-red-600'
                          : ann.status === 'DOUBLE_CHECK'
                            ? 'bg-amber-600'
                            : ann.status === 'PASS'
                              ? 'bg-emerald-600'
                              : 'bg-slate-600',
                      )}
                    >
                      #{ann.seq}
                    </span>
                  </button>
                )
              })}
          </div>
        )}
      </div>
      <div className="px-3 py-1 border-t bg-card text-[11px] text-muted-foreground flex justify-between">
        <span>Drag to pan • Ctrl + Scroll to zoom • Click numbered boxes to inspect findings</span>
        {fileName && <span className="truncate max-w-[40%]">{fileName}</span>}
      </div>
    </div>
  )
}
