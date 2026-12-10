import type { Locale, Messages } from './index'

/**
 * The catalogue of one language, loaded on demand.
 *
 * Only the active language is ever sent to the browser: the root layout loads
 * it on the server and hands it to the provider. Both files are plain JSON, so
 * a translator needs no code. `en.json` is the reference — its keys are the
 * type of every `t('…')` call, and `__tests__/catalog.test.ts` fails when
 * `de.json` lacks one of them.
 */
export async function loadMessages(locale: Locale): Promise<Messages> {
  switch (locale) {
    case 'de':
      return (await import('./messages/de.json')).default
    default:
      return (await import('./messages/en.json')).default
  }
}
