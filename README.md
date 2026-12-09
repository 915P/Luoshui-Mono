# LuoShui Mono

**LuoShui Mono** and **LuoShui Mono Term** — monospace fonts that put Cascadia's
Latin on an exact **1:2 grid** with full CJK coverage grafted from Sarasa Gothic.

> 洛水等宽：Cascadia 拉丁 + Sarasa 汉字，严格 1:2 等宽，编辑器 / 终端两件套。

## Variants

| Font | Base | Ligatures | Weights | For |
|---|---|---|---|---|
| `LuoShui Mono` | Cascadia Mono | no | XLight → Bold | editors / IDEs |
| `LuoShui Mono Term` | Cascadia Code | yes (`calt`) | XLight → Bold | terminals |

Each variant ships **five weights** — XLight (200), Light (300), Regular (400),
SemiBold (600), Bold (700), matched one-to-one with Sarasa Gothic's own
weight ladder — for **10 fonts** in total.

Download from the [Releases](../../releases) page.

## Highlights

- **Exact 1:2 grid** — Latin advance 1200 / CJK advance 2400 @ 2048 upem,
  enforced by build-time assertions (ratio must be 2.000 ± 0.02).
- **31,040 CJK glyphs** grafted from Sarasa Gothic (Source Han Sans based),
  with an optical re-centering pass (em-box-centered scaling) so CJK and Latin
  share one visual midline.
- **Windows console friendly** — `post.isFixedPitch = 1`, PANOSE
  proportion = monospace, non-italic, every glyph `lsb ≥ 0`, code-page bits =
  union of upstream coverage.
- **Tuned line metrics** — line height 1.30 em, baseline at 71.4 % of the
  line box; CJK fits the ascender without crowding the line above.
- **Hinted for Windows** — every glyph carries TrueType instructions generated
  by `ttfautohint -c` (ClearType mode), including all 31,040 CJK glyphs. Earlier
  builds shipped CJK unhinted, which rendered with uneven stem weights and
  visible stair-stepping under GDI/ClearType (Linux grayscale AA hid it).
- **Static, five weights** — variable tables (`fvar`/`gvar`/`avar`/`cvar`/
  `HVAR`/`STAT`) stripped; one face per weight per variant, `fc-query` clean.
  Weight naming follows Sarasa Gothic's convention: the base name carries
  Regular and Bold, while XLight / Light / SemiBold get their own family names
  and all five group under one typographic family (IDs 16/17).
- **OFL-clean build** — no Microsoft glyph data anywhere in the pipeline;
  upstream copyright notices plus the OFL license are embedded in the fonts'
  `name` table (IDs 0 / 13 / 14).

## Build

```bash
pip install fonttools
# 1. put the official Cascadia release's static TTFs under deps/cascadia/static/
#    (Cascadia{Mono,Code}-{ExtraLight,Light,Regular,SemiBold,Bold}.ttf)
#    and point SRC_TTC in build.py at Sarasa-SuperTTC.ttc
# 2. run
python3 build_luoshui.py            # all 10 fonts
python3 build_luoshui.py Bold       # …or just one weight (Regular/Bold/…)
# → dist-luoshui/LuoShuiMono-IDE{,-XLight,-Light,-SemiBold,-Bold}.ttf
# → dist-luoshui/LuoShuiMono-Term{,-XLight,-Light,-SemiBold,-Bold}.ttf
```

`build.py` is the shared glyph-grafting library used by this build. Its
`MS_GLYPH_FALLBACK` switch must stay `False` here: it copies glyphs from
upstream Microsoft fonts when enabled, and this pipeline never uses it.

## License

Font software: [SIL Open Font License 1.1](LICENSE)

- Derived from Cascadia Mono / Cascadia Code — © Microsoft Corporation
  (included to acknowledge the upstream contribution; this project is not
  endorsed by Microsoft).
- CJK glyphs derived from Sarasa Gothic — © Renzhi Li (Belleve Invis) and
  Sarasa Gothic contributors, with portions © The Inter Project Authors,
  Adobe Systems Incorporated, and Google Inc.