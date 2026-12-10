import '@testing-library/jest-dom/vitest'
import { beforeEach } from 'vitest'
import en from '@/lib/i18n/messages/en.json'
import { registerFallbackMessages } from '@/lib/i18n/fallback'

// Production always mounts the i18n provider in the root layout. A component
// test renders without it, so the English catalogue is the default here: the
// words a test asserts on are the real words.
registerFallbackMessages('en', en)

// UI-3 part 5: pages keep their place in the address (`lib/use-url-state`).
// jsdom keeps one `window` per test file, so a tab one test clicked would
// still be in the address for the next. Every test starts at a clean URL;
// a test that wants a query string sets it itself.
beforeEach(() => {
  window.history.replaceState(null, '', '/')
})
