'use client'

import * as React from 'react'
import { Bold, Heading1, Heading2, Heading3, ImageIcon, Italic, Link2, List, ListOrdered, Pilcrow, Underline } from 'lucide-react'
import { cn, resolveApiMediaUrl } from '@/lib/utils'
import type { AssetResponse } from './design-api'

/**
 * The free-text block's editor, limited to the sanitiser's allow-list.
 *
 * The SERVER's sanitiser (`billing/documents/sanitize.py`) is the authority:
 * everything typed here is cleaned again on every preview and save. This one
 * exists so that what a person sees while typing is what will survive —
 * a pasted table, a remote image or a `<script>` disappears on paste rather
 * than looking fine until the preview drops it.
 */

const ALLOWED = new Set(['P', 'BR', 'STRONG', 'EM', 'U', 'UL', 'OL', 'LI', 'H1', 'H2', 'H3', 'A', 'IMG'])
const RENAME: Record<string, string> = { B: 'strong', I: 'em', DIV: 'p' }
const DROP_WITH_CONTENT = new Set(['SCRIPT', 'STYLE', 'TEMPLATE', 'NOSCRIPT', 'TITLE', 'TEXTAREA', 'IFRAME', 'OBJECT', 'SVG', 'MATH', 'HEAD'])
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/
const SIZES = ['s', 'm', 'l']

function safeHref(href: string | null): string | null {
  if (!href) return null
  const trimmed = href.trim()
  return /^(https?:|mailto:)/i.test(trimmed) ? trimmed : null
}

/** Clean a fragment in place: only allowed tags and attributes remain. */
function cleanNode(node: Node, doc: Document): void {
  for (const child of Array.from(node.childNodes)) {
    if (child.nodeType === 8) {
      child.remove()
      continue
    }
    if (child.nodeType !== 1) continue
    const el = child as Element
    const tag = el.tagName.toUpperCase()
    if (DROP_WITH_CONTENT.has(tag)) {
      el.remove()
      continue
    }
    let current: Element = el
    if (RENAME[tag]) {
      const replacement = doc.createElement(RENAME[tag])
      while (el.firstChild) replacement.appendChild(el.firstChild)
      el.replaceWith(replacement)
      current = replacement
    } else if (!ALLOWED.has(tag)) {
      cleanNode(el, doc)
      el.replaceWith(...Array.from(el.childNodes))
      continue
    }
    const name = current.tagName.toUpperCase()
    if (name === 'IMG') {
      const id = (current.getAttribute('data-asset-id') ?? '').toLowerCase()
      if (!UUID.test(id)) {
        current.remove()
        continue
      }
      const size = current.getAttribute('data-size')
      const src = current.getAttribute('src')
      for (const attr of Array.from(current.attributes)) current.removeAttribute(attr.name)
      current.setAttribute('data-asset-id', id)
      if (size && SIZES.includes(size)) current.setAttribute('data-size', size)
      // Kept only while editing (the editor shows the picture); `serialise`
      // takes it off again. Only our own proxy URL is ever put here.
      if (src && src.includes('/files/object/')) current.setAttribute('src', src)
      continue
    }
    const href = name === 'A' ? safeHref(current.getAttribute('href')) : null
    for (const attr of Array.from(current.attributes)) current.removeAttribute(attr.name)
    if (href) current.setAttribute('href', href)
    cleanNode(current, doc)
  }
}

/** Client-side allow-list over an HTML string (paste, load). */
export function cleanRichText(html: string): string {
  const doc = new DOMParser().parseFromString(`<body>${html}</body>`, 'text/html')
  cleanNode(doc.body, doc)
  return doc.body.innerHTML
}

/** What is stored: the cleaned HTML with no `src` on our images. */
export function serialiseRichText(html: string): string {
  const doc = new DOMParser().parseFromString(`<body>${html}</body>`, 'text/html')
  cleanNode(doc.body, doc)
  doc.body.querySelectorAll('img').forEach((img) => img.removeAttribute('src'))
  return doc.body.innerHTML
}

/** For the editor's view: each image gets its thumbnail URL back. */
function withThumbnails(html: string, assets: AssetResponse[]): string {
  const doc = new DOMParser().parseFromString(`<body>${cleanRichText(html)}</body>`, 'text/html')
  doc.body.querySelectorAll('img[data-asset-id]').forEach((img) => {
    const asset = assets.find((a) => a.id === img.getAttribute('data-asset-id'))
    const url = resolveApiMediaUrl(asset?.url)
    if (url) img.setAttribute('src', url)
    img.setAttribute('alt', asset?.alt_text ?? '')
  })
  return doc.body.innerHTML
}

export function RichTextEditor({
  value,
  onChange,
  assets,
  onPickImage,
  disabled,
  label,
}: {
  value: string
  onChange: (html: string) => void
  assets: AssetResponse[]
  /** Opens the image library; resolves with the chosen image, or null. */
  onPickImage: () => Promise<AssetResponse | null>
  disabled?: boolean
  label: string
}) {
  const ref = React.useRef<HTMLDivElement>(null)
  const last = React.useRef<string>('')
  const [linkOpen, setLinkOpen] = React.useState(false)
  const [linkText, setLinkText] = React.useState('https://')
  const [linkError, setLinkError] = React.useState<string | null>(null)
  const savedRange = React.useRef<Range | null>(null)

  // Write into the DOM only when the value changed from OUTSIDE — writing
  // on every keystroke would move the caret to the start.
  React.useEffect(() => {
    if (!ref.current) return
    if (value === last.current) return
    ref.current.innerHTML = withThumbnails(value, assets)
    last.current = value
  }, [value, assets])

  const emit = () => {
    if (!ref.current) return
    const out = serialiseRichText(ref.current.innerHTML)
    last.current = out
    onChange(out)
  }

  const exec = (command: string, arg?: string) => {
    if (disabled) return
    ref.current?.focus()
    if (typeof document.execCommand === 'function') document.execCommand(command, false, arg)
    emit()
  }

  const keepSelection = () => {
    const sel = window.getSelection()
    savedRange.current = sel && sel.rangeCount > 0 ? sel.getRangeAt(0).cloneRange() : null
  }
  const restoreSelection = () => {
    const sel = window.getSelection()
    if (savedRange.current && sel) {
      sel.removeAllRanges()
      sel.addRange(savedRange.current)
    }
  }

  const insertHtml = (html: string) => {
    if (!ref.current) return
    ref.current.focus()
    restoreSelection()
    if (typeof document.execCommand === 'function' && document.queryCommandSupported?.('insertHTML')) {
      document.execCommand('insertHTML', false, html)
    } else {
      ref.current.insertAdjacentHTML('beforeend', html)
    }
    emit()
  }

  const addImage = async () => {
    keepSelection()
    const asset = await onPickImage()
    if (!asset) return
    if (!UUID.test(asset.id)) return
    const url = (resolveApiMediaUrl(asset.url) ?? '').replace(/&/g, '&amp;').replace(/["<>]/g, '')
    insertHtml(`<img data-asset-id="${asset.id}" data-size="m" src="${url}" alt="">`)
  }

  const tools: { label: string; icon: React.ElementType; run: () => void }[] = [
    { label: 'Bold', icon: Bold, run: () => exec('bold') },
    { label: 'Italic', icon: Italic, run: () => exec('italic') },
    { label: 'Underline', icon: Underline, run: () => exec('underline') },
    { label: 'Bulleted list', icon: List, run: () => exec('insertUnorderedList') },
    { label: 'Numbered list', icon: ListOrdered, run: () => exec('insertOrderedList') },
    { label: 'Heading 1', icon: Heading1, run: () => exec('formatBlock', 'H1') },
    { label: 'Heading 2', icon: Heading2, run: () => exec('formatBlock', 'H2') },
    { label: 'Heading 3', icon: Heading3, run: () => exec('formatBlock', 'H3') },
    { label: 'Paragraph', icon: Pilcrow, run: () => exec('formatBlock', 'P') },
  ]

  return (
    <div className="space-y-1">
      <div className="flex flex-wrap gap-0.5" role="toolbar" aria-label={`${label} formatting`}>
        {tools.map((tool) => (
          <button
            key={tool.label}
            type="button"
            title={tool.label}
            aria-label={tool.label}
            disabled={disabled}
            onMouseDown={(e) => e.preventDefault()}
            onClick={tool.run}
            className="rounded p-1 text-text-secondary hover:bg-bg-hover disabled:opacity-50"
          >
            <tool.icon className="h-3.5 w-3.5" />
          </button>
        ))}
        <button
          type="button"
          title="Link"
          aria-label="Link"
          disabled={disabled}
          onMouseDown={(e) => {
            e.preventDefault()
            keepSelection()
          }}
          onClick={() => {
            setLinkOpen((o) => !o)
            setLinkError(null)
          }}
          className="rounded p-1 text-text-secondary hover:bg-bg-hover disabled:opacity-50"
        >
          <Link2 className="h-3.5 w-3.5" />
        </button>
        <button
          type="button"
          title="Image from the library"
          aria-label="Image from the library"
          disabled={disabled}
          onMouseDown={(e) => e.preventDefault()}
          onClick={addImage}
          className="rounded p-1 text-text-secondary hover:bg-bg-hover disabled:opacity-50"
        >
          <ImageIcon className="h-3.5 w-3.5" />
        </button>
      </div>
      {linkOpen && (
        <div className="flex items-center gap-1">
          <input
            aria-label="Link address"
            value={linkText}
            onChange={(e) => setLinkText(e.target.value)}
            className="h-7 flex-1 rounded border border-border bg-bg-primary px-2 text-xs"
          />
          <button
            type="button"
            className="rounded bg-bg-tertiary px-2 py-1 text-xs"
            onClick={() => {
              const href = safeHref(linkText)
              if (!href) {
                setLinkError('A link must start with http://, https:// or mailto:.')
                return
              }
              ref.current?.focus()
              restoreSelection()
              exec('createLink', href)
              setLinkOpen(false)
            }}
          >
            Add link
          </button>
          {linkError && <span role="alert" className="text-[11px] text-status-error">{linkError}</span>}
        </div>
      )}
      <div
        ref={ref}
        role="textbox"
        aria-multiline="true"
        aria-label={label}
        contentEditable={!disabled}
        suppressContentEditableWarning
        onInput={emit}
        onBlur={emit}
        onPaste={(e) => {
          if (disabled) return
          e.preventDefault()
          const html = e.clipboardData.getData('text/html')
          const text = e.clipboardData.getData('text/plain')
          const clean = html
            ? cleanRichText(html)
            : text
                .split(/\n{2,}/)
                .map((p) => `<p>${p.replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' })[c]!).replace(/\n/g, '<br>')}</p>`)
                .join('')
          keepSelection()
          insertHtml(clean)
        }}
        className={cn(
          'min-h-[8rem] rounded border border-border bg-bg-primary p-2 text-sm text-text-primary',
          '[&_h1]:text-lg [&_h1]:font-semibold [&_h2]:text-base [&_h2]:font-semibold [&_h3]:font-semibold',
          '[&_ul]:list-disc [&_ul]:pl-5 [&_ol]:list-decimal [&_ol]:pl-5 [&_a]:text-accent [&_a]:underline',
          '[&_img]:inline-block [&_img]:max-h-24 [&_img]:align-middle',
          disabled && 'opacity-70',
        )}
      />
      <p className="text-[11px] text-text-tertiary">
        Bold, italic, underline, lists, H1–H3, links and small images from the library. Anything else is removed when the sheet is saved.
      </p>
    </div>
  )
}
