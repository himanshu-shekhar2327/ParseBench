import { useState } from 'react'
import { FileText, UploadCloud, X } from 'lucide-react'

import { formatBytes } from '../lib/format'

const ACCEPT = '.pdf,.docx,.xlsx,.pptx,.png,.jpg,.jpeg,.tif,.tiff,.webp,.bmp'

type FileDropProps = {
  file: File | null
  onSelect: (file: File | undefined) => void
  onClear: () => void
}

export default function FileDrop({ file, onSelect, onClear }: FileDropProps) {
  const [dragging, setDragging] = useState(false)

  return (
    <>
      <label
        onDragOver={(e) => { e.preventDefault(); setDragging(true) }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => { e.preventDefault(); setDragging(false); onSelect(e.dataTransfer.files[0]) }}
        className={`flex min-h-[205px] cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed px-5 py-8 text-center transition ${dragging ? 'border-indigo-500 bg-indigo-50' : 'border-slate-300 bg-slate-50/70 hover:border-indigo-400 hover:bg-indigo-50/40'}`}
      >
        <input
          type="file"
          className="hidden"
          accept={ACCEPT}
          onChange={(e) => { onSelect(e.target.files?.[0]); e.target.value = '' }}
        />
        <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-white text-indigo-600 shadow-sm ring-1 ring-slate-200/80"><UploadCloud size={23} /></div>
        <div className="text-sm font-semibold text-slate-800">{file ? file.name : 'Drop your file here, or browse'}</div>
        <p className="mt-2 text-xs text-slate-500">{file ? `${formatBytes(file.size)} · Ready to parse` : 'PDF, DOCX, XLSX, PPTX, PNG, JPG and more'}</p>
        <span className="mt-4 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700">Browse files</span>
      </label>

      {file && (
        <div className="mt-3 flex items-center gap-3 rounded-xl border border-slate-200 px-3 py-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600"><FileText size={18} /></div>
          <div className="min-w-0 flex-1">
            <div className="truncate text-xs font-semibold text-slate-800">{file.name}</div>
            <div className="mt-1 text-[10px] text-slate-500">{formatBytes(file.size)}</div>
          </div>
          <button aria-label="Remove file" onClick={onClear} className="rounded-lg p-2 text-slate-400 hover:bg-slate-100 hover:text-slate-700"><X size={16} /></button>
        </div>
      )}
    </>
  )
}
