# DD11: editor tidy-up (smaller "used for", logo popup, preview spacing)

Asked (2027-01-02):

1. "can the layout type selector and the language selector buttons be smaller?"
2. "the space in between the preview and the actual layout is way to big. The sliders for cutting in the company logo should be part of the upload popup. So the button should read \"change logo\" the popup then shows the image and the cropping windows can be moved directly on the image plus a zoom slider underneath. This way there should also be more space for the preview."
3. "can you look at my changes i requested and make sure they work well, a quick preview for the empty space on different width levels should help"

**Built:**

- `use-for.tsx`: the document type dropdown, the language buttons and the two buttons of the section are one step smaller (28 px).
- `editor-split.tsx`, `narrow`: the letter editor's left half is at most 640 px wide (its canvas), the preview starts 16 px after it and takes the rest. The call sheet editor is unchanged. The letter preview may be enlarged up to 140 % to fill a wide column (`maxScale`).
- `logo-dialog.tsx`: **Change logo** opens a popup with the picture, a window dragged and resized on it (react-image-crop), a zoom slider, the kept part in the 60 × 25 mm box, Scale to fit / Stretch, another picture, and Apply / Cancel. The four crop sliders are gone.
- The stored form is unchanged (`logo_crop_*`, whole percent per side). A side may now be cut up to 90 %, two opposite sides 90 % together (was 45 % per side), so the window can be anywhere on the picture.
- `GET /documents/assets/company-logo`: the logo the letterhead prints when a layout names none, so the popup shows that very file.

**Tool choice** (rated for this job): react-image-crop 9/10 (ISC, no dependencies, window moved and resized on the picture, percent values, keyboard; no zoom of its own), Cropper.js 7, react-easy-crop 6 (the picture moves under a fixed-shape window), own build 6, react-advanced-cropper 5.

**Checked:** in WebKit (not Safari) in German: drag a corner, move, zoom, apply, save, reopen; preview and a PDF printed with Chromium (not Gotenberg) show the same cut. Widths 1180, 1440, 1728 and 2296 px.
