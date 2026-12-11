/**
 * The `Intl` locale for NUMBERS on the screen being shown (`de-DE`, `en-GB`), for code that
 * formats a number and has no React context to ask (lib/money.ts, called from
 * more than eighty places).
 *
 * Set by `I18nProvider`, in the browser only: on the server a module variable
 * would be shared by every request. Until it is set, nothing is assumed
 * (undefined), and `Intl` uses the browser's own language, as before.
 */
let activeIntlLocale: string | undefined

export function setActiveIntlLocale(locale: string | undefined): void {
  activeIntlLocale = locale
}

export function getActiveIntlLocale(): string | undefined {
  return activeIntlLocale
}
