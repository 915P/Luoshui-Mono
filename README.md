# LuoShui Mono

**LuoShui Mono** and **LuoShui Mono Term** — monospace fonts that put Cascadia's
Latin on an exact **1:2 grid** with full CJK coverage grafted from Sarasa Gothic.

> 洛水等宽：Cascadia 拉丁 + Sarasa 汉字，严格 1:2 等宽，编辑器 / 终端两件套。

## Variants

| Font | Base | Ligatures | For |
|---|---|---|---|
| `LuoShui Mono` | Cascadia Mono | no | editors / IDEs |
| `LuoShui Mono Term` | Cascadia Code | yes (`calt`) | terminals |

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
- **Static Regular** — variable tables (`fvar`/`gvar`/`avar`/`cvar`/`HVAR`)
  stripped; exactly one face per family, `fc-query` clean.
- **OFL-clean build** — no Microsoft glyph data anywhere in the pipeline;
  upstream copyright notices plus the OFL license are embedded in the fonts'
  `name` table (IDs 0 / 13 / 14).

## Build

```bash
pip install fonttools
# 1. edit source paths in build_luoshui.py → VARIANTS (Cascadia Mono/Code)
#    and SRC_TTC in build.py (Sarasa-SuperTTC)
# 2. run
python3 build_luoshui.py
# → dist-luoshui/LuoShuiMono-IDE.ttf
# → dist-luoshui/LuoShuiMono-Term.ttf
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