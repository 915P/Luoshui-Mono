#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LuoShui 多字重成品校验：结构自洽 / 度量 / 命名（照 Sarasa 惯例）/ hint 覆盖。"""

import os
import sys

from fontTools.ttLib import TTFont

HERE = os.path.dirname(os.path.abspath(__file__))
# 与 build_luoshui.py 同款开关：LUOSHUI_HINT=0 → unhinted 目录
HINT = os.environ.get("LUOSHUI_HINT", "1") == "1"
DIST = os.path.join(HERE, "dist-luoshui" if HINT else "dist-luoshui-unhinted")

# (文件名, 家族 ID1, ID2, ID4, ID6, ID16, ID17, usWeight, fsSel, macStyle)
EXPECT = [
    ("LuoShuiMono-IDE-XLight.ttf",   "LuoShui Mono XLight",   "Regular",
     "LuoShui Mono XLight",   "LuoShuiMono-ExtraLight", "LuoShui Mono", "ExtraLight", 200, 0x0C0, 0),
    ("LuoShuiMono-IDE-Light.ttf",    "LuoShui Mono Light",    "Regular",
     "LuoShui Mono Light",    "LuoShuiMono-Light",      "LuoShui Mono", "Light",      300, 0x0C0, 0),
    ("LuoShuiMono-IDE.ttf",          "LuoShui Mono",          "Regular",
     "LuoShui Mono",          "LuoShuiMono-Regular",   "LuoShui Mono", "Regular",    400, 0x0C0, 0),
    ("LuoShuiMono-IDE-SemiBold.ttf", "LuoShui Mono SemiBold", "Regular",
     "LuoShui Mono SemiBold", "LuoShuiMono-SemiBold",  "LuoShui Mono", "SemiBold",   600, 0x0C0, 0),
    ("LuoShuiMono-IDE-Bold.ttf",     "LuoShui Mono",          "Bold",
     "LuoShui Mono Bold",     "LuoShuiMono-Bold",      "LuoShui Mono", "Bold",       700, 0x0A0, 1),
    ("LuoShuiMono-Term-XLight.ttf",   "LuoShui Mono Term XLight",   "Regular",
     "LuoShui Mono Term XLight",   "LuoShuiMonoTerm-ExtraLight", "LuoShui Mono Term", "ExtraLight", 200, 0x0C0, 0),
    ("LuoShuiMono-Term-Light.ttf",    "LuoShui Mono Term Light",    "Regular",
     "LuoShui Mono Term Light",    "LuoShuiMonoTerm-Light",      "LuoShui Mono Term", "Light",      300, 0x0C0, 0),
    ("LuoShuiMono-Term.ttf",          "LuoShui Mono Term",          "Regular",
     "LuoShui Mono Term",          "LuoShuiMonoTerm-Regular",    "LuoShui Mono Term", "Regular",    400, 0x0C0, 0),
    ("LuoShuiMono-Term-SemiBold.ttf", "LuoShui Mono Term SemiBold", "Regular",
     "LuoShui Mono Term SemiBold", "LuoShuiMonoTerm-SemiBold",  "LuoShui Mono Term", "SemiBold",   600, 0x0C0, 0),
    ("LuoShuiMono-Term-Bold.ttf",     "LuoShui Mono Term",          "Bold",
     "LuoShui Mono Term Bold",     "LuoShuiMonoTerm-Bold",      "LuoShui Mono Term", "Bold",       700, 0x0A0, 1),
]

ASC, DESC, GAP = 1900, 480, 282


def check(fn, exp, probs):
    (name, id1, id2, id4, id6, id16, id17, wt, fs_sel, mac) = exp
    path = os.path.join(DIST, fn)
    if not os.path.exists(path):
        probs.append(f"{fn}: 缺文件")
        return None
    f = TTFont(path, lazy=True)
    n, o, cm = f["name"], f["OS/2"], f.getBestCmap()
    ng = f["maxp"].numGlyphs

    # --- 表自洽（ttfautohint 追加字形的回归点）---
    # vmtx/vhea：Cascadia 底与 v1.0.0 都没有（西文等宽无垂直度量），不强求存在；
    # 存在时必须自洽（ttfautohint 追加字形曾让主线差 1 项）
    for tag, htag, hn in (("hmtx", "hhea", "numberOfHMetrics"),
                          ("vmtx", "vhea", "numberOfVMetrics")):
        if tag not in f:
            if tag == "hmtx":
                probs.append(f"{fn}: 缺 {tag}")
            continue
        k = getattr(f[htag], hn)
        exp_len = k * 4 + (ng - k) * 2
        if len(f.reader[tag]) != exp_len:
            probs.append(f"{fn}: {tag} 头={k} 数据长度不符")
        else:
            try:
                f[tag].metrics
            except Exception as e:
                probs.append(f"{fn}: {tag} 反汇编失败 {e}")

    # --- 变量表 / DSIG 必须删净 ---
    for t in ("fvar", "gvar", "cvar", "avar", "HVAR", "STAT", "DSIG"):
        if t in f:
            probs.append(f"{fn}: 残留变量/签名表 {t}")

    # --- cmd/FF_MODERN 硬性要求 ---
    if f["post"].isFixedPitch != 1:
        probs.append(f"{fn}: isFixedPitch != 1")
    if f["post"].italicAngle != 0:
        probs.append(f"{fn}: italicAngle != 0")
    if o.panose.bProportion != 9:
        probs.append(f"{fn}: panose.bProportion != 9")
    neg = [g for g in f.getGlyphOrder() if f["hmtx"][g][1] < 0]
    if neg:
        probs.append(f"{fn}: {len(neg)} 个负 lsb")

    # --- 1:2 ---
    lat = f["hmtx"][cm[ord("A")]][0]
    cn = f["hmtx"][cm[0x4E2D]][0]
    if abs(cn / lat - 2.0) >= 0.02:
        probs.append(f"{fn}: 1:2 破线 {cn}/{lat}")

    # --- 行高 ---
    if (o.sTypoAscender, o.sTypoDescender, o.sTypoLineGap) != (ASC, -DESC, GAP):
        probs.append(f"{fn}: typo 行高 "
                     f"{o.sTypoAscender}/{o.sTypoDescender}/{o.sTypoLineGap}")
    hhea = f["hhea"]
    if (hhea.ascent, hhea.descent, hhea.lineGap) != (ASC, -DESC, GAP):
        probs.append(f"{fn}: hhea 行高 {hhea.ascent}/{hhea.descent}/{hhea.lineGap}")

    # --- 字重度量 ---
    if o.usWeightClass != wt:
        probs.append(f"{fn}: usWeightClass {o.usWeightClass} != {wt}")
    if o.fsSelection != fs_sel:
        probs.append(f"{fn}: fsSelection 0x{o.fsSelection:03x} != 0x{fs_sel:03x}")
    if f["head"].macStyle != mac:
        probs.append(f"{fn}: macStyle {f['head'].macStyle} != {mac}")

    # --- 命名（照 Sarasa 惯例）---
    for nid, want in ((1, id1), (2, id2), (4, id4), (6, id6), (16, id16), (17, id17)):
        got = n.getDebugName(nid)
        if got != want:
            probs.append(f"{fn}: ID{nid} {got!r} != {want!r}")
    id0 = n.getDebugName(0) or ""
    if "Microsoft Corporation" not in id0 or "Sarasa Gothic" not in id0:
        probs.append(f"{fn}: ID0 版权行异常: {id0[:70]!r}")
    if "b'\\x00" in id0 or id0.startswith("b'"):
        probs.append(f"{fn}: ID0 是 bytes repr（回归！）")
    id13 = n.getDebugName(13) or ""
    if "Open Font License" not in id13:
        probs.append(f"{fn}: ID13 缺 OFL")
    # ID7 不检查：LuoShui 保留底字体的 "Cascadia Code is a trademark of Microsoft"
    # （真实上游商标声明，LuoShui 名字与 Cascadia 无重叠 → 无冒充风险；
    #  主线雅黑/Segoe 件则必须删——自称微软产品才构成冒充）

    # --- hint 状态：按版本分别要求 ---
    g = f["glyf"]
    hinted = sum(1 for x in f.getGlyphOrder()
                 if getattr(g[x], "program", None) and g[x].program.bytecode)
    ratio = hinted / ng
    if HINT:
        if ratio < 0.95:
            probs.append(f"{fn}: hint 覆盖率过低 {hinted}/{ng} ({ratio:.1%})")
        for t in ("fpgm", "prep", "cvt "):
            if t not in f:
                probs.append(f"{fn}: 缺 hint 表 {t}")
    else:
        if hinted:
            probs.append(f"{fn}: unhinted 版仍有 {hinted} 个带指令字形（混合态！）")
        for t in ("fpgm", "prep", "cvt "):
            if t in f:
                probs.append(f"{fn}: unhinted 版残留 hint 表 {t}")

    return dict(fn=fn, ng=ng, cmap=len(cm), hinted=hinted, ratio=ratio,
                lat=lat, size=os.path.getsize(path) / 1e6)


def main():
    probs = []
    rows = []
    for exp in EXPECT:
        r = check(exp[0], exp, probs)
        if r:
            rows.append(r)

    # --- 跨档一致性：cmap 与 glyph 数应逐档相同 ---
    if rows:
        base = rows[0]
        for r in rows[1:]:
            if r["cmap"] != base["cmap"]:
                probs.append(f"{r['fn']}: cmap {r['cmap']} != 基准 {base['cmap']}")
            if r["ng"] != base["ng"]:
                probs.append(f"{r['fn']}: glyph {r['ng']} != 基准 {base['ng']}")
            if abs(r["lat"] - base["lat"]) > 0:
                probs.append(f"{r['fn']}: 半角 advance {r['lat']} != 基准 {base['lat']}")

    print(f"{'文件':<34}{'glyph':>7}{'cmap':>7}{'hint':>8}{'覆盖率':>8}{'MB':>7}")
    for r in rows:
        print(f"{r['fn']:<34}{r['ng']:>7}{r['cmap']:>7}{r['hinted']:>8}"
              f"{r['ratio']:>8.1%}{r['size']:>7.1f}")
    print()
    if probs:
        print(f"❌ {len(probs)} 项问题:")
        for p in probs:
            print("  -", p)
        return 1
    print(f"✅ 全部通过（{len(rows)}/{len(EXPECT)} 个字体）")
    return 0


if __name__ == "__main__":
    sys.exit(main())