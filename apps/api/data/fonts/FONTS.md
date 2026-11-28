# Document fonts (bundled, D169)

The fonts a document theme can choose from. The renderer
(`apps/api/billing/documents/`) embeds the families a theme uses into the
page as `@font-face` data URIs; nothing is fetched from a CDN or any network,
and the same bytes reach the preview and the PDF.

All three are **variable fonts**: one file covers every weight a text style
can ask for. All three are under the **SIL Open Font License 1.1**, which
allows embedding in documents (PDFs included); each licence text sits next
to its font.

| Family | Use | File | Weights | Source (google/fonts) | Blob |
|---|---|---|---|---|---|
| DM Sans | sans (the default, also the web app's UI font) | `dm-sans/DMSans-Variable.woff2` | 100–1000 | `ofl/dmsans/DMSans[opsz,wght].ttf` | `c672f98060af9b2c85fca704ebd5ad9a8717c1df` |
| Lora | serif | `lora/Lora-Variable.woff2` | 400–700 | `ofl/lora/Lora[wght].ttf` | `ee1914c3746140523de2940d267ec2215bd85d5b` |
| JetBrains Mono | mono | `jetbrains-mono/JetBrainsMono-Variable.woff2` | 100–800 | `ofl/jetbrainsmono/JetBrainsMono[wght].ttf` | `aa310be8b717fe3774f9444dd89d5f4101cc6d10` |

Licences: `dm-sans/OFL.txt` (blob `4430b85ac62998e2edb914360f9ebdfe43f4deaa`),
`lora/OFL.txt` (`d0ce7fe062e60eaa92c4af3ee1bebe81c5141b4e`),
`jetbrains-mono/OFL.txt` (`821a3dac22aff15a1f1c9689a1d79c45bb58ca39`).

DM Sans is a copy of `apps/web/fonts/dm-sans/` (the API image does not
contain the web app). Lora and JetBrains Mono were converted from the TTFs
above to WOFF2 with fontTools 4.55.3 (+ brotli 1.1.0) on 2026-11-28 — format
conversion only, no subsetting, no glyph or name changes. SHA-256:

```
7cca8ee342b61b172e90ad5ef8a3d3cae76180399b825e9cd8fbba06ec4cb686  dm-sans/DMSans-Variable.woff2
ab84a1e0a237fae8766a4d5a6030fe6e094fc11835e65073ca68f31cdabfddff  lora/Lora-Variable.woff2
ec371d7434f24e7743c4870337a1e1fea709d163bc0019e0483d2d6062499307  jetbrains-mono/JetBrainsMono-Variable.woff2
```

Why these three and no more: one sans, one serif, one mono covers a call
sheet, a letter and a technical list; each extra family is more bytes in every
page that uses it. Source Serif 4 was the first serif tried and was dropped
at 428 KB as WOFF2 (Lora: 85 KB).

**Custom font upload is later** (D169): a font licence may forbid embedding
in a PDF, and the person uploading would carry that.
