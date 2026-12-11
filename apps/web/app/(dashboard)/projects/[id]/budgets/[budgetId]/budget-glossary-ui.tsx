'use client'

import * as React from 'react'
import { HelpCircle } from 'lucide-react'
import { formatAmount } from '@/lib/money'
import { glossary, varianceWords, workedExample, type GlossaryId } from '@/lib/budget-glossary'
import { useT } from '@/components/shared/i18n-provider'

/**
 * UI-3 part 3 (D200): hover information instead of ⓘ icons.
 *
 * A budget term opens its explanation after the pointer has rested on it
 * for `HOVER_DELAY_MS`, and **at once** when it gets keyboard focus. The
 * tooltip closes on Escape and when the pointer leaves the term or the
 * tooltip; it stays open while the pointer is on it (WCAG 1.4.13: hoverable,
 * dismissible, persistent). The explanation is the glossary's one sentence,
 * nothing composed here.
 *
 * Beside "How to read this", the **info line** always shows the explanation
 * of the term the pointer or the focus is on — immediately, without the
 * delay — so nobody has to wait to read it.
 */

/**
 * How long the pointer rests on a term before its explanation opens.
 * Mathias asked for 3 seconds; 1 second was chosen (D200): three seconds
 * reads as "nothing happens", and a long delay hides the text from the
 * people who need it most. Keyboard focus opens it at once whatever this is.
 * Change it here and nowhere else.
 */
export const HOVER_DELAY_MS = 1000

/** The term the pointer or the focus is on, for the info line. */
const ActiveTermContext = React.createContext<{
  active: GlossaryId | null
  setActive: (id: GlossaryId | null) => void
}>({ active: null, setActive: () => undefined })

export function GlossaryFocusProvider({ children }: { children: React.ReactNode }) {
  const [active, setActive] = React.useState<GlossaryId | null>(null)
  const value = React.useMemo(() => ({ active, setActive }), [active])
  return <ActiveTermContext.Provider value={value}>{children}</ActiveTermContext.Provider>
}

/**
 * Wraps the thing a term is printed on (a label, a phase button) with the
 * delayed tooltip. Focus inside the wrapper opens it at once — focus is
 * captured, so a button inside counts — and so does hovering for the delay.
 */
export function HoverInfo({ id, children, className }: { id: GlossaryId; children: React.ReactNode; className?: string }) {
  const t = useT()
  const entry = glossary(id, t)
  const { setActive } = React.useContext(ActiveTermContext)
  const [open, setOpen] = React.useState(false)
  const timer = React.useRef<ReturnType<typeof setTimeout> | null>(null)
  const tipId = React.useId()

  const clear = () => {
    if (timer.current) clearTimeout(timer.current)
    timer.current = null
  }
  React.useEffect(() => clear, [])
  // Dismissible without moving the pointer or the focus (WCAG 1.4.13).
  React.useEffect(() => {
    if (!open) return
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open])

  return (
    <span
      data-glossary={id}
      className={`relative inline-flex ${className ?? ''}`}
      aria-describedby={open ? tipId : undefined}
      onMouseEnter={() => {
        setActive(id)
        clear()
        timer.current = setTimeout(() => setOpen(true), HOVER_DELAY_MS)
      }}
      onMouseLeave={() => {
        clear()
        setOpen(false)
        setActive(null)
      }}
      onFocusCapture={() => {
        clear()
        setActive(id)
        setOpen(true)
      }}
      onBlurCapture={() => {
        clear()
        setOpen(false)
        setActive(null)
      }}
    >
      {children}
      {open && (
        <span
          id={tipId}
          role="tooltip"
          data-testid={`term-${id}-tooltip`}
          className="absolute left-0 top-full z-30 mt-1 w-64 rounded-md border border-border bg-bg-primary p-2 text-left text-xs font-normal normal-case text-text-secondary shadow-lg"
        >
          {entry.explanation}
        </span>
      )}
    </span>
  )
}

/** "finished" beside a line, in every phase (B1.1). The words are the
 *  glossary's; whether a line is finished is the API's `finished` flag. */
export function FinishedMarker() {
  const t = useT()
  return (
    <span
      data-testid="line-finished"
      title={glossary('finished', t).explanation}
      className="ml-1.5 shrink-0 rounded bg-status-success/10 px-1 text-[10px] font-medium text-status-success"
    >
      {t('gl.finishedMarker')}
    </span>
  )
}

/** A term's label. Focusable, so the keyboard reaches its explanation;
 *  dotted underline, so the pointer knows there is one. No icon (D200). */
export function Term({ id, suffix }: { id: GlossaryId; suffix?: string }) {
  const t = useT()
  return (
    <HoverInfo id={id}>
      <span
        tabIndex={0}
        data-testid={`term-${id}`}
        className="inline-flex cursor-help items-center whitespace-nowrap underline decoration-dotted decoration-text-tertiary underline-offset-2 focus:outline-none focus-visible:ring-1 focus-visible:ring-accent"
      >
        {glossary(id, t).label}
        {suffix ?? ''}
      </span>
    </HoverInfo>
  )
}

/** The default sentence of the info line, when no term is pointed at. */
export const INFO_LINE_DEFAULT = 'Point at a term, or move to it with Tab, to read what it means here.'

/** Beside "How to read this": the explanation of the term the pointer or
 *  the focus is on, at once. */
export function InfoLine() {
  const t = useT()
  const { active } = React.useContext(ActiveTermContext)
  const entry = active ? glossary(active, t) : null
  return (
    <p data-testid="info-line" aria-live="polite" className="min-w-0 flex-1 text-xs text-text-tertiary">
      {entry ? (
        <>
          <span className="font-medium text-text-secondary">{entry.label}:</span> {entry.explanation}
        </>
      ) : (
        t('gl.info')
      )}
    </p>
  )
}

/** "How to read this": one worked example, every figure from the JSON the
 *  API's test checks against the real tracking module. */
export function HowToRead() {
  const t = useT()
  const example = workedExample(t)
  const [open, setOpen] = React.useState(false)
  return (
    <div className="mt-3">
      <div className="flex items-baseline gap-3">
        <button
          type="button"
          data-testid="how-to-read"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
          className="inline-flex shrink-0 items-center gap-1 text-xs text-text-secondary hover:text-text-primary"
        >
          <HelpCircle className="h-3.5 w-3.5" aria-hidden="true" /> {t('gl.how')}
        </button>
        <InfoLine />
      </div>
      {open && (
        <div data-testid="how-to-read-panel" className="mt-2 max-w-xl rounded-md border border-border p-3 text-xs text-text-secondary">
          <p>{t('gl.columns', { intro: example.intro })}</p>
          <table className="mt-2 w-full">
            <tbody>
              {example.rows.map(([id, value, why]) => (
                <tr key={id} data-testid="how-to-read-row" data-term={id} className="border-b border-border/60">
                  <td className="py-1 pr-2 font-medium text-text-primary">{glossary(id, t).label}</td>
                  <td className="py-1 pr-2 text-right tabular-nums text-text-primary">
                    {id === 'variance' ? varianceWords(value, t) : formatAmount(value)}
                  </td>
                  <td className="py-1">{why}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-2">{example.finished}</p>
        </div>
      )}
    </div>
  )
}
