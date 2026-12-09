#!/usr/bin/env python3
"""LuoShui Mono (Term) —— Cascadia Code(拉丁/连字) + Sarasa Mono SC(CJK) 合并等宽。

用户命名：LuoShui Mono (Term)；成品只落 dist-luoshui/，不装任何系统目录。

设计与约束：
- 严格 1:2：CJK 全角 advance = 2 × Cascadia 半角 advance（列对齐）。
- 两步缩放：先把 Sarasa 字形按 k = 2*casc_adv / src_adv 整体等比放大
  （含复合字形组件偏移与 hmtx），再移植进 Cascadia（upem 2048 不变）。
- cmd 硬性要求（MS 文档 247815 + 实测清单）：
  * 等宽标记：post.isFixedPitch=1 + PANODE bProportion=9（FF_MODERN）
  * 非斜体（Regular）
  * 无负 side bearing：全字形 lsb<0 时整体右移归零
  * 亚洲字符集：OS/2 代码页位做 Sarasa|Cascadia 并集（GBK 等由 Sarasa 带入）
  * 家族名=注册名：LuoShui Mono (Term)；PS 名只用安全字符 LuoShuiMono-Term
- OFL：保留 Cascadia 版权与 OFL 条款（名 ID0/13/14），ID0 追加 Sarasa 出处。
"""
import os
import sys
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build as B  # 复用 graft_cmap / graft_all_glyphs / 抓取工具
from fontTools.ttLib import TTFont, newTable

SUPER = B.SRC_TTC
# 双版本发行（照 Sarasa 惯例：hinted 用主目录名，unhinted 加 -Unhinted 后缀，
# 两版家族名相同 → 用户二选一安装）。
#   LUOSHUI_HINT=1（默认）→ dist-luoshui/          hinted
#   LUOSHUI_HINT=0         → dist-luoshui-unhinted/ unhinted
HINT = os.environ.get("LUOSHUI_HINT", "1") == "1"
OUT = os.path.join(HERE, "dist-luoshui" if HINT else "dist-luoshui-unhinted")
# 底字体目录：deps/cascadia/（官方 release 解压出的 static 各字重）
CASC_DIR = os.path.join(HERE, "deps", "cascadia")
# 两件套：(底字体名, 家族名, PS名, 文件名)
#   IDE 版 = Cascadia Mono 底，无连字（编辑器里 != 字字分明）
#   Term 版 = Cascadia Code 底，带连字（终端看 -> => 舒服）
VARIANTS = [
    ("Mono", "LuoShui Mono", "LuoShuiMono", "LuoShuiMono-IDE"),
    ("Code", "LuoShui Mono Term", "LuoShuiMonoTerm", "LuoShuiMono-Term"),
]

# 字重档位 —— 与 Sarasa Mono SC 逐档对齐（用户：see what Sarasa does and keep same）。
# 每项: (档名, Sarasa ID2, usWeightClass, fsSelection, ID1 后缀, ID2 文本,
#        ID17 文本, PS 名后缀, Cascadia static 风格名, macStyle)
#   照抄 Sarasa 惯例：400/700 走纯家族名(ID1=家族)，其余 ID1 带档名后缀、
#   ID16/17 归入统一 typographic family；XLight 档 ID1/ID17 用 XLight/ExtraLight
#   混排（Sarasa: ID1='…XLight' ID6='…-ExtraLight' ID17='ExtraLight'）。
WEIGHTS = [
    # 档名    Sarasa-ID2  wt   fsSel   ID1后缀      ID2      ID17         PS后缀
    ("XLight",   "Regular", 200, 0x0C0, " XLight",    "Regular", "ExtraLight", "ExtraLight", "ExtraLight", 0),
    ("Light",    "Regular", 300, 0x0C0, " Light",     "Regular", "Light",      "Light",      "Light",      0),
    ("",         "Regular", 400, 0x0C0, "",           "Regular", "Regular",    "Regular",    "Regular",    0),
    ("SemiBold", "Regular", 600, 0x0C0, " SemiBold",  "Regular", "SemiBold",   "SemiBold",   "SemiBold",   0),
    ("",         "Bold",    700, 0x0A0, "",           "Bold",    "Bold",       "Bold",       "Bold",       1),
]

# CJK-ish 码位段（Sarasa 有、Cascadia 大多没有的全角/汉字/注音/标点）
CJK_RANGES = (
    (0x2E80, 0x2FFF), (0x3000, 0x303F), (0x3105, 0x312F), (0x31A0, 0x31BF),
    (0x31C0, 0x31EF), (0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xF900, 0xFAFF),
    (0xFE30, 0xFE4F), (0xFF00, 0xFFEF), (0x20000, 0x2A6DF), (0x2A700, 0x2EBEF),
)


def in_cjk(cp):
    return any(a <= cp <= b for a, b in CJK_RANGES)


def find_sarasa_mono_sc(w):
    """按档位找 Sarasa Mono SC face：w = WEIGHTS 项。"""
    from fontTools.ttLib import TTCollection
    _, id2, *_ = w
    want_id1 = ("Sarasa Mono SC" + w[4]).strip()
    coll = TTCollection(SUPER, lazy=True)
    for i, f in enumerate(coll.fonts):
        n1 = f["name"].getDebugName(1) or ""
        n2 = f["name"].getDebugName(2) or ""
        if n1 == want_id1 and n2 == id2:
            return i
        # 中文发行版 ID1 可能是「等距更纱黑体 SC」系
        if n1.startswith("等距更纱黑体 SC") and n1[len("等距更纱黑体 SC"):] == w[4].strip() \
                and n2 == id2:
            return i
    raise SystemExit(f"找不到 Sarasa Mono SC face: ID1={want_id1!r} ID2={id2!r}")


def find_cascadia(kind, style):
    """官方 release 解压目录里找 static 底字体（kind=Mono/Code, style=ExtraLight…Bold）。"""
    import glob
    pats = [os.path.join(CASC_DIR, "**", f"Cascadia{kind}-{style}.ttf"),
            os.path.join(CASC_DIR, f"Cascadia{kind}-{style}.ttf")]
    if style == "Regular":   # 兼容无后缀的 Regular 文件名
        pats += [os.path.join(CASC_DIR, "**", f"Cascadia{kind}.ttf"),
                 os.path.join(CASC_DIR, f"Cascadia{kind}.ttf")]
    for p in pats:
        hits = sorted(glob.glob(p, recursive=True))
        if hits:
            return hits[0]
    raise SystemExit(f"缺 Cascadia{kind}-{style} 底字体（在 {CASC_DIR} 下找过 {pats}）")


def scale_glyphs(font, k, only=None):
    """等比缩放：simple=坐标；composite=组件偏移；同步 hmtx。only=字形名集合。"""
    glyf, hmtx = font["glyf"], font["hmtx"]
    for g in (font.getGlyphOrder() if only is None else only):
        gl = glyf[g]
        if gl.numberOfContours == 0:
            continue  # 空字形不动
        if gl.isComposite():
            for c in gl.components:
                c.x = round(c.x * k)
                c.y = round(c.y * k)
        else:
            gl.coordinates = type(gl.coordinates)(
                [(round(x * k), round(y * k)) for x, y in gl.coordinates])
            if hasattr(gl, "xMin"):
                gl.recalcBounds(glyf)
        adv, lsb = hmtx[g]
        hmtx[g] = (round(adv * k), round(lsb * k))


def shift_glyphs_y(font, dy, only=None):
    """整体下移 dy。只动 simple：composite 的墨迹=组件字形+偏移，
    组件都在 only 集内会随动，再动偏移会双移（平移不叠加，缩放才叠加）。"""
    glyf = font["glyf"]
    for g in (font.getGlyphOrder() if only is None else only):
        gl = glyf[g]
        if gl.numberOfContours <= 0:
            continue  # 空字形跳过；composite(-1) 靠组件随动
        gl.coordinates = type(gl.coordinates)(
            [(x, y - dy) for x, y in gl.coordinates])
        gl.recalcBounds(glyf)


def build_one(kind, FAMILY, PSNAME, OUT_BASE, w):
    """w = WEIGHTS 项（档名, Sarasa-ID2, usWeight, fsSel, ID1后缀, ID2文本,
    ID17文本, PS后缀, Cascadia风格名, macStyle）。"""
    _, id2_txt, wt, fs_sel, id1_suf, id2_text, id17, ps_suf, casc_style, macstyle = w
    CASC = find_cascadia(kind, casc_style)
    os.makedirs(OUT, exist_ok=True)
    if not os.path.exists(CASC):
        raise SystemExit(f"缺底字体: {CASC}")
    # 档名（文件名/日志）：ID1 后缀优先；Bold 档 ID1 无后缀（靠 ID2=Bold 识别），
    # 若只用 id1_suf 会把 Bold 算成 Regular → 文件名冲突覆盖掉 Regular 档（实测踩过）
    style = id1_suf.strip() or ("Bold" if id2_text == "Bold" else "Regular")
    out_name = OUT_BASE + ("" if style == "Regular" else f"-{style}") + ".ttf"
    print(f"--- {FAMILY} {style} ← {os.path.basename(CASC)}")

    casc = TTFont(CASC, lazy=False)
    upem = casc["head"].unitsPerEm
    casc_adv = casc["hmtx"]["A"][0]
    target_cjk_adv = 2 * casc_adv
    print(f"Cascadia: upem={upem} adv(A)={casc_adv} → CJK 目标 adv={target_cjk_adv}")

    idx = find_sarasa_mono_sc(w)
    src = TTFont(SUPER, fontNumber=idx, lazy=False)
    src_upem = src["head"].unitsPerEm
    src_adv = src["hmtx"][src.getBestCmap()[0x4E00]][0]  # 汉字“一”实际全角宽
    # graft_glyph 内部按 dst_upem/src_upem 缩放（2048/1000=2.048），
    # 预缩放会叠乘 → 不预放，移植后只补 1:2 差额系数：
    k2 = target_cjk_adv / (src_adv * upem / src_upem)
    print(f"Sarasa Mono SC face{idx}: upem={src_upem} 汉字adv={src_adv} "
          f"graft内缩={upem/src_upem:.4f} 补缩={k2:.4f}")

    casc_cps = set(casc.getBestCmap())
    src_cps = set(src.getBestCmap())
    targets = sorted(cp for cp in src_cps - casc_cps if in_cjk(cp))
    print(f"待移植 CJK 码位: {len(targets)}")

    have = 0
    fail = []
    before = set(casc.getGlyphOrder())
    for cp in targets:
        gname = src.getBestCmap()[cp]
        new = B.graft_glyph(casc, src, gname)
        if new is None:
            new = gname
        B.graft_cmap(casc, cp, new)
        have += 1
    new_names = set(casc.getGlyphOrder()) - before  # 含闭包带入的组件字形
    scale_glyphs(casc, k2, only=new_names)          # 只补 1:2 差额
    print(f"移植完成: {have} 失败 {len(fail)} | 补缩 {len(new_names)} 字形 ×{k2:.4f}")
    # 补缩是关于基线原点的线性放大 → 汉字 em 框中心被抬高 c(k2-1)，拉丁不动，
    # 表现为"汉字上浮"：中-A=+203（参照 Sarasa +14 / 雅黑 Mono +62），中顶穿 asc -116。
    # 以 em 框中心(0.38em，汉字框 -0.12~0.88)为缩放中心 ⟺ 整体回移 c(k2-1)：
    # 回移后 中-A≈+69 对齐参照，中顶 1882 收回 asc 内。
    dy = round(0.38 * upem * (k2 - 1))              # 778×0.1719 ≈ 134
    shift_glyphs_y(casc, dy, only=new_names)
    print(f"汉字重心回移: 下移 {dy}（em框中心 {0.38 * upem:.0f}×(k2-1)）")

    # --- 度量：行高=除竖排重复记号(U+302B-3032,横排不渲染)外的全墨迹 ---
    VERTICAL_MARKS = {f"uni{cp:04X}" for cp in range(0x302B, 0x3033)}
    glyf = casc["glyf"]
    y_max, y_min = -10**9, 10**9
    neg_lsb = 0
    for g in casc.getGlyphOrder():
        gl = glyf[g]
        if gl.numberOfContours:
            gl.recalcBounds(glyf)
            if g not in VERTICAL_MARKS:  # 竖排记号 ink 到 1.55em，横排永不显示
                y_max = max(y_max, gl.yMax)
                y_min = min(y_min, gl.yMin)
        adv, lsb = casc["hmtx"][g]
        if lsb < 0:
            # 整体右移使 lsb=0（保持视觉，不改 advance）
            gl = glyf[g]
            if gl.numberOfContours > 0 and not gl.isComposite():
                gl.coordinates = type(gl.coordinates)(
                    [(x - lsb, y) for x, y in gl.coordinates])
                gl.recalcBounds(glyf)
            elif gl.isComposite():
                for c in gl.components:
                    c.x -= lsb
            casc["hmtx"][g] = (adv, 0)
            neg_lsb += 1
    print(f"lsb<0 已归零: {neg_lsb} 个 | ink yMax={y_max} yMin={y_min}")

    # 行高=1.30em：用户对 1.563em(墨迹包络)嫌多、对 1.162em(Cascadia 同款)嫌低，
    # 取 1.30 中间水位——CJK 等宽行业标尺 Sarasa=1.209、Noto Mono=1.362，Cascadia=1.162 属下沿。
    # gap=282 放基线下方：格内基线 1900/2662=71.4%（回到墨迹包络版的 72% 位置，修"字偏低"感）；
    # 上下行汉字缝 2662-2309=353px(0.17em)，此前 1.162 时只有 71px 几乎贴脸。
    # asc 1900 略低于最高汉字顶 1937（回移后 1% 高汉字微超，win 2226 全罩；Cascadia
    # 自家 box drawing 超 asc 409 同策略"极端字形渲染器不裁"）；
    # win=2226/480 全罩文本墨迹供 GDI（其行高 1.321em 与 1.300 几乎同档）。
    asc, desc, gap = 1900, 480, 282
    os2 = casc["OS/2"]
    os2.sTypoAscender, os2.sTypoDescender = asc, -desc
    os2.sTypoLineGap = gap
    os2.usWinAscent, os2.usWinDescent = 2226, 480
    hhea = casc["hhea"]
    hhea.ascent, hhea.descent, hhea.lineGap = asc, -desc, gap

    # --- cmd/FF_MODERN 标记（各档同款）+ 字重度量 ---
    casc["post"].isFixedPitch = 1
    casc["post"].italicAngle = 0
    casc["head"].macStyle = macstyle          # Bold 档置 head.macStyle bit0
    os2.fsSelection = (os2.fsSelection & ~0x61) | fs_sel  # 清 italic/bold/regular
    os2.usWeightClass = wt
    po = os2.panose
    po.bProportion = 9  # 等宽
    po.bFamilyType = 2  # Sans Serif（原值若非法顺手规范）
    # 代码页位：Sarasa(GBK 等) ∪ Cascadia
    try:
        s2 = TTFont(SUPER, fontNumber=idx, lazy=True)["OS/2"]
        os2.ulCodePageRange1 |= s2.ulCodePageRange1
        os2.ulCodePageRange2 |= s2.ulCodePageRange2
    except Exception as e:
        print("codepage 合并跳过:", e)

    # --- 名字：按 Sarasa 惯例分档（ID16/17 统一入家族，400/700 走纯名）---
    ns = casc["name"]
    for nid in (1, 4, 6, 16, 17, 2, 13):
        ns.names = [r for r in ns.names if r.nameID != nid]
    id1 = FAMILY + id1_suf
    id4 = (FAMILY + id1_suf + (" Bold" if id2_text == "Bold" else "")).strip()
    ns.setName(id1, 1, 3, 1, 0x409)
    ns.setName(id2_text, 2, 3, 1, 0x409)
    ns.setName(id4 or FAMILY, 4, 3, 1, 0x409)
    ns.setName(f"{PSNAME}-{ps_suf}", 6, 3, 1, 0x409)
    ns.setName(FAMILY, 16, 3, 1, 0x409)
    ns.setName(id17, 17, 3, 1, 0x409)
    # ID13 换掉原版"Microsoft supplied font…"声明：衍生物授权是 OFL，与 MS EULA 措辞冲突
    ns.setName("This Font Software is licensed under the SIL Open Font License, "
               "Version 1.1. This license is available with a FAQ at: "
               "https://scripts.sil.org/OFL", 13, 3, 1, 0x409)
    # ID0 追加 Sarasa 出处。r.string 是原始 bytes，必须 toUnicode() 解码——
    # 早先写成 str(r.string) 得到 repr 文本 "b'\\x00\\xa9...'"，把乱码写进了版权字段
    for r in ns.names:
        if r.nameID == 0:
            r.string = (r.toUnicode()
                        + " | CJK glyphs from Sarasa Gothic (SIL OFL 1.1)")

    # --- 自检 ---
    cm = casc.getBestCmap()
    lat_adv = casc["hmtx"][casc.getBestCmap()[ord("A")]][0]
    cn_g = cm.get(0x4E2D)
    cn_adv = casc["hmtx"][cn_g][0] if cn_g else 0
    print("=== 自检 ===")
    print(f"cmap 码位: {len(cm)} | glyph: {casc['maxp'].numGlyphs}")
    print(f"Latin adv={lat_adv} CJK adv={cn_adv} 比值={cn_adv/lat_adv:.3f} (目标 2.000)")
    print(f"isFixedPitch={casc['post'].isFixedPitch} panose.bProportion={os2.panose.bProportion}")
    print(f"家族名: {ns.getDebugName(1)} | PS: {ns.getDebugName(6)}")
    assert abs(cn_adv / lat_adv - 2.0) < 0.02, "1:2 破线"
    assert all(casc["hmtx"][g][1] >= 0 for g in casc.getGlyphOrder()), "仍有负 lsb"

    # 钉死全部 fvar 轴到默认 400 = 直接删变量表（默认位置上 gvar/cvar/HVAR 的 scalar 恒为 0，
    # 删除与钉死后逐点等价；CJK 本就是静态字形，VF 状态反而会让拉丁变粗而 CJK 不变）。
    # 顺带清过期 DSIG（内容已改，签名无效）。gvar 的 glyphCount 还是 graft 前的旧值，
    # fontTools 反汇编会 assert——用 del 走原始字节绕开，不要 instantiate。
    gasp = casc["gasp"] if "gasp" in casc else None   # Cascadia 自带分段，防 ttfautohint 覆盖
    for t in ("fvar", "gvar", "cvar", "avar", "HVAR", "STAT", "DSIG"):
        if t in casc:
            del casc[t]

    # --- hint 双分支 ---
    # HINT=1: ttfautohint -c 全字形生成 ClearType 指令（GDI 小字号像素对齐）
    # HINT=0: 纯 unhinted —— 剥掉 Cascadia 自带的拉丁指令 + 删 hint 表
    glyf = casc["glyf"]
    for _g in casc.getGlyphOrder():
        glyf[_g].recalcBounds(glyf)
    B.sync_metrics_headers(casc)

    if HINT:
        os.makedirs(B.TMP_DIR, exist_ok=True)
        tmp1 = os.path.join(B.TMP_DIR, f"_ls_raw_{abs(hash(out_name)) % 10**8}.ttf")
        tmp2 = os.path.join(B.TMP_DIR, f"_ls_hint_{abs(hash(out_name)) % 10**8}.ttf")
        casc.save(tmp1)
        del casc
        try:
            B.run_hint(tmp1, tmp2)
            hinted = TTFont(tmp2, lazy=False)
        except Exception as e:
            print("  [hint失败,保留无hint]:", e)
            hinted = TTFont(tmp1, lazy=False)
        B.repair_vmtx(hinted)      # ttfautohint 追加空字形后 vmtx 缺尾项
        if gasp is not None:
            hinted["gasp"] = gasp  # 覆盖 ttfautohint 写的单段 {65535:15}
        for p in (tmp1, tmp2):
            if os.path.exists(p):
                os.remove(p)
    else:
        n = B.strip_hint(casc)      # 剥掉 Cascadia 自带拉丁指令，避免混合状态
        print(f"  [unhinted] 剥 {n} 个字形指令 + 删 fpgm/prep/cvt "
              f"（gasp 保留 Cascadia 分段）")
        hinted = casc

    out = os.path.join(OUT, out_name)
    hinted.save(out)
    print("SAVED →", out, f"({os.path.getsize(out)/1e6:.1f} MB)")


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else None   # 如 python3 build_luoshui.py Bold
    for v in VARIANTS:
        for w in WEIGHTS:
            # 与 build_one 的 style 同款算法（否则 only=Regular 会连带跑 Bold）
            style = w[4].strip() or ("Bold" if w[5] == "Bold" else "Regular")
            if only and only.lower() not in (style.lower(), w[7].lower()):
                continue
            print("=" * 10, v[1], style)
            build_one(*v, w)


if __name__ == "__main__":
    main()