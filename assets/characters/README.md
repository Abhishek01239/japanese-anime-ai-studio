# Character reference images (optional)

Put a drawing of a character here and the pipeline uses it instead of
generating one. The file name must be the character's slug: the name in
lower case with spaces turned into hyphens.

    assets/characters/kaito.png          (or .webp / .jpg)
    assets/characters/yuna/front.png     (folder form also works)

- A full-body front view on a plain white background works best.
- A whole character sheet is fine too: the tallest figure (the standing
  full-body view) is picked automatically and the rest is ignored.
- The drawing is cut out from its background (isnet-anime). With ComfyUI
  running (the default in the Actions workflow), its face is also repainted
  into expressions, a blink and an open mouth for lip-sync.
- Only use art you own or are licensed to use.
