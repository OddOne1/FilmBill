import type en from './messages/en.json'

type Catalogue = typeof en
type CatalogueKey = keyof Catalogue

/** `thing_one` / `thing_other` are one message, `thing`. */
type PluralBase<K extends string> = K extends `${infer B}_${'zero' | 'one' | 'two' | 'few' | 'many' | 'other'}`
  ? B
  : K

/** Every key the code may ask for. A typo is a type error. */
export type MessageKey = PluralBase<CatalogueKey & string>
