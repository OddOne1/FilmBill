/**
 * The client's copy of the rich-text allow-list (D1). The server's
 * sanitiser is the authority and has its own hostile-input tests; these say
 * that what a person pastes looks, while editing, like what will survive.
 */
import { describe, expect, it } from 'vitest'
import { cleanRichText, serialiseRichText } from '../rich-text'

const ASSET = '3f2504e0-4f89-41d3-9a0c-0305e82c3301'

describe('pasted content is cleaned', () => {
  it.each([
    ['a remote image', '<p>a<img src="http://169.254.169.254/">b</p>', '<p>ab</p>'],
    ['an image of an internal service', '<img src="http://filmbill-v2-api:8000/">', ''],
    ['a script, with its content', '<p>x</p><script>alert(1)</script>', '<p>x</p>'],
    ['a style element and an @import', '<style>@import url(http://x/a.css)</style><p>y</p>', '<p>y</p>'],
    ['a style attribute', '<p style="background:url(http://x/)">z</p>', '<p>z</p>'],
    ['an event handler', '<p onclick="steal()">w</p>', '<p>w</p>'],
    ['a javascript: link (the text stays)', '<a href="javascript:alert(1)">go</a>', '<a>go</a>'],
    ['a data: image that is not ours', '<img src="data:image/png;base64,AAAA">', ''],
    ['an SVG with an outside reference', '<svg><image href="http://x/"/></svg><p>k</p>', '<p>k</p>'],
    ['a link element', '<link rel="stylesheet" href="http://x/a.css"><p>m</p>', '<p>m</p>'],
  ])('%s', (_what, input, expected) => {
    expect(serialiseRichText(input)).toBe(expected)
  })

  it('keeps the allowed formatting, renaming b and i', () => {
    expect(cleanRichText('<h2>T</h2><p><b>b</b> <i>i</i> <u>u</u></p><ul><li>one</li></ul><a href="https://x.at">l</a>')).toBe(
      '<h2>T</h2><p><strong>b</strong> <em>i</em> <u>u</u></p><ul><li>one</li></ul><a href="https://x.at">l</a>',
    )
  })

  it('keeps our own image reference and stores it without its thumbnail address', () => {
    const editing = `<p><img data-asset-id="${ASSET}" data-size="s" src="/files/object/a.png?token=t" onerror="x()"></p>`
    expect(serialiseRichText(editing)).toBe(`<p><img data-asset-id="${ASSET}" data-size="s"></p>`)
  })
})
