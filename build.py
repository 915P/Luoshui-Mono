#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
把 Sarasa UI SC（拉丁部分即 Inter）+ Noto 补充字形，改造成
metrics/name/覆盖 与系统原字体完全一致的微软雅黑 + Segoe UI 替换字体。

v2 变更：
  - Noto 系列补齐目标字体独有码位（Segoe 2135 / 雅黑 35 中的可得部分）
  - 阿拉伯/希伯来连写数据（GSUB/GPOS）照 Segoe UI 的做法合并进来
  - 新增字重 ExtraLight(200) / Semibold(600)（Sarasa 有源的全部新增档）
  - ttfautohint -c 重新生成 ClearType 兼容 hint（upem 缩放后必须重建）
"""

import glob
import logging
import os
import shutil
import subprocess
import sys
import time
from copy import deepcopy

from fontTools.ttLib import TTFont, TTCollection
from fontTools import subset
from fontTools.ttLib.scaleUpem import scale_upem
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.pens.transformPen import TransformPen
from fontTools.misc.transform import Transform

logging.getLogger("fontTools").setLevel(logging.ERROR)

SRC_TTC = "/usr/share/fonts/opentype/Sarasa-SuperTTC.ttc"
WIN_FONTS = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "deps", "win-orig")  # 原版字体的项目内固定副本
HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "dist")
TMP_DIR = os.path.join(HERE, "tmp")
NOTO_DIR = os.path.join(HERE, "deps/noto/usr/share/fonts/truetype/noto")
TTA_HINT = os.path.join(HERE, "deps/tools/usr/bin/ttfautohint")
TTA_LIB = os.path.join(HERE, "deps/tools/usr/lib/x86_64-linux-gnu")
UPEM = 2048

# Segoe UI 阿语/希伯来采用的特性集（对照 segoeui.ttf 实测）
ARB_GSUB = {"init", "medi", "fina", "isol", "rlig", "rclt", "ccmp", "locl"}
ARB_GPOS = {"kern", "mark", "mkmk"}

# 目标字体有、Noto 仍没有的码位（接受回退）
# Noto 也无源、且原版有轮廓的码位（Unicode 未分配）
KNOWN_MISSING = {0x20C1, 0x20C3, 0x20C4}
# 上述码位若 Noto 无源，是否直接从微软原版字体拷贝字形补齐（用户指定）。
# 仅自用场景；若要对外分发字体文件，置为 False 后重新构建（这 3 个未分配
# 码位改走系统回退）。
MS_GLYPH_FALLBACK = False  # 公开仓库默认 False：禁止从微软原版拷字形（公开分发红线）

# Sarasa 源 face 选择: key -> (nameID1, nameID2)
SRC_SELECTOR = {
    "R":  ("Sarasa UI SC", "Regular"),
    "B":  ("Sarasa UI SC", "Bold"),
    "I":  ("Sarasa UI SC", "Italic"),
    "BI": ("Sarasa UI SC", "Bold Italic"),
    "L":  ("Sarasa UI SC Light", "Regular"),
    "LI": ("Sarasa UI SC Light", "Italic"),
    "XL": ("Sarasa UI SC XLight", "Regular"),
    "SB": ("Sarasa UI SC SemiBold", "Regular"),
    "SBI": ("Sarasa UI SC SemiBold", "Italic"),
}

# 原字体 12 face：(源key, 目标文件, 目标face序号)
COPY_TASKS = [
    ("R",  "msyh.ttc",     0),
    ("R",  "msyh.ttc",     1),
    ("B",  "msyhbd.ttc",   0),
    ("B",  "msyhbd.ttc",   1),
    ("L",  "msyhl.ttc",    0),
    ("L",  "msyhl.ttc",    1),
    ("R",  "segoeui.ttf",  0),
    ("B",  "segoeuib.ttf", 0),
    ("I",  "segoeuii.ttf", 0),
    ("BI", "segoeuiz.ttf", 0),
    ("L",  "segoeuil.ttf", 0),
    ("L",  "segoeuisl.ttf", 0),
    # 之前漏网的 Segoe 家族（grep 模式没覆盖的缩写文件名）
    ("SB", "seguisb.ttf", 0),
    ("SBI", "seguisbi.ttf", 0),
    ("B",  "seguibl.ttf", 0),   # Black(900)：Sarasa 无对应字重，字形用 Bold 近似
    ("BI", "seguibli.ttf", 0),
    ("LI", "seguili.ttf", 0),
    ("LI", "seguisli.ttf", 0),  # Semilight Italic(350)：字形用 Light Italic 近似
]

# SegUIVar.ttf 改走 build_segoevf()：InterVariable 真可变字体路线
# （原静态 4-face 伪装方案已废弃，rewrite_name_varstyle 留作备用）

# 新增字重（无原字体，模板=msyhl 的 name 结构 + msyh.ttc 的行高）
# (源key, 显示词, usWeightClass, panose weight位, 输出文件, 是否UI变体)
NEW_WEIGHTS = [
    ("XL", "ExtraLight", 200, 3, "msyhx.ttc"),
    ("SB", "Semibold",   600, 6, "msyhsb.ttc"),
]

NAME_FROM_TARGET = {1, 2, 3, 4, 6, 16, 17}
NAME_DELETE_ALWAYS = {16, 17, 21, 22, 25}
OFL_NAME13 = ("This Font Software is licensed under the SIL Open Font "
              "License, Version 1.1.")
OFL_NAME14 = "https://openfontlicense.org"

# Noto 字重文件后缀匹配（标准宽度）
NOTO_SUFFIX = {
    "R":  ["-Regular.ttf"],
    "B":  ["-Bold.ttf"],
    "L":  ["-Light.ttf"],
    "XL": ["-ExtraLight.ttf", "-Thin.ttf"],
    "SB": ["-SemiBold.ttf"],
    "I":  ["-Italic.ttf", "-Regular.ttf"],
    "BI": ["-BoldItalic.ttf", "-Bold.ttf"],
    "LI": ["-LightItalic.ttf", "-Italic.ttf"],
    "SBI": ["-SemiBoldItalic.ttf", "-BoldItalic.ttf", "-Italic.ttf"],
}


# ---------------------------------------------------------------- 基础工具

def find_src_index():
    coll = TTCollection(SRC_TTC, lazy=True)
    want = {}
    for i, f in enumerate(coll.fonts):
        key = (str(f["name"].getDebugName(1)), str(f["name"].getDebugName(2)))
        for k, sel in SRC_SELECTOR.items():
            if key == sel and k not in want:
                want[k] = i
    missing = set(SRC_SELECTOR) - set(want)
    if missing:
        sys.exit(f"源字体缺少 face: {missing}")
    return want


_NOTO_FILES = None
_CP_INDEX = None


def noto_files():
    global _NOTO_FILES
    if _NOTO_FILES is None:
        _NOTO_FILES = sorted(glob.glob(os.path.join(NOTO_DIR, "*.ttf")))
    return _NOTO_FILES


def cp_index():
    """cp -> [含该码位的 Noto 文件]，全量扫一遍后常驻。"""
    global _CP_INDEX
    if _CP_INDEX is None:
        idx = {}
        for fp in noto_files():
            try:
                cm = TTFont(fp, lazy=True).getBestCmap()
            except Exception:
                continue
            for cp in cm:
                idx.setdefault(cp, []).append(fp)
        _CP_INDEX = idx
    return _CP_INDEX


def pick_noto(cp, suffixes, deny=()):
    """按 (字重后缀精确 > 回退, Sans优先, 字典序) 选含该码位的 Noto 文件。"""
    fps = cp_index().get(cp, [])
    ok = [fp for fp in fps
          if not any(d in os.path.basename(fp) for d in deny)]

    def exact(fp):
        return any(os.path.basename(fp).endswith(s) for s in suffixes)

    cands = [fp for fp in ok if exact(fp)] or ok
    if not cands:
        return None
    cands.sort(key=lambda p: (0 if "Sans" in os.path.basename(p)
                              and "Serif" not in os.path.basename(p) else 1,
                              os.path.basename(p)))
    return cands[0]


def load_target(fn, idx):
    path = os.path.join(WIN_FONTS, fn)
    if fn.endswith(".ttc"):
        f = TTFont(path, fontNumber=idx, lazy=False)
        f._target_path, f._target_idx = path, idx  # parity 回填需要原路重开
        return f
    f = TTFont(path, lazy=False)
    f._target_path, f._target_idx = path, -1
    return f


def get_cps(font):
    return sorted(font.getBestCmap().keys())


def do_subset(font, cps):
    opts = subset.Options()
    opts.hinting = False
    opts.name_IDs = ["*"]
    opts.name_legacy = True
    opts.name_languages = ["*"]
    opts.layout_features = ["*"]
    opts.notdef_outline = True
    opts.recalc_bounds = True
    opts.drop_tables += ["VDMX", "LTSH", "hdmx", "MERG", "kern"]
    s = subset.Subsetter(options=opts)
    s.populate(unicodes=cps)
    s.subset(font)
    for t in ("cvt ", "fpgm", "prep"):
        if t in font:
            del font[t]


# ---------------------------------------------------------------- 字形移植

def graft_glyph(dst, src, gname, new_name=None):
    """把 src 的 glyph（composite 展开）搬进 dst，upem 不同则线性变换。"""
    from fontTools.pens.recordingPen import DecomposingRecordingPen
    name = new_name or gname
    if name in dst.getGlyphOrder():
        return None  # 目标已有（.notdef/space 等），跳过
    scale = dst["head"].unitsPerEm / src["head"].unitsPerEm
    try:
        gs = src.getGlyphSet()
        rec = DecomposingRecordingPen(gs)
        gs[gname].draw(rec)
    except Exception:
        # 源字体 vmtx/vhea 损坏（我们产物曾有 vhea off-by-one）→ 剥离垂直度量重试
        for t in ("vmtx", "vhea"):
            if t in src:
                del src[t]
        gs = src.getGlyphSet()
        rec = DecomposingRecordingPen(gs)
        gs[gname].draw(rec)
    pen = TTGlyphPen(None)
    if scale == 1.0:
        rec.replay(pen)
    else:
        rec.replay(TransformPen(pen, Transform(scale, 0, 0, scale, 0, 0)))
    dst["glyf"][name] = pen.glyph()
    adv, lsb = src["hmtx"][gname]
    dst["hmtx"][name] = (round(adv * scale), round(lsb * scale))
    if "vmtx" in dst:  # 垂直度量表按 glyph 对齐，缺条目会编译失败
        val = None
        if "vmtx" in src:
            try:
                vh, vt = src["vmtx"][gname]
                val = (round(vh * scale), round(vt * scale))
            except Exception:
                val = None
        dst["vmtx"][name] = val or (dst["head"].unitsPerEm, 0)
    return name


def graft_cmap(dst, cp, gname):
    """补一个码位映射。format 4/6 是 16 位表，放不下增补平面（cp>0xFFFF
    会 OverflowError: unsigned short），须路由到 format 12；目标若无全平面
    子表则新建（platform 3 encoding 10）。"""
    hit = False
    for t in dst["cmap"].tables:
        if t.format == 14 or not t.isUnicode():
            continue
        if t.format in (0, 4, 6) and cp > 0xFFFF:
            continue
        t.cmap[cp] = gname
        hit = True
    if not hit:  # 无处安放 → 新建 format 12，并把存量 BMP 映射并入
        # （否则 getBestCmap 会选中这个只含增补平面的空瘦子表）
        from fontTools.ttLib.tables._c_m_a_p import CmapSubtable
        t12 = CmapSubtable.newSubtable(12)
        t12.platformID, t12.platEncID, t12.language = 3, 10, 0
        t12.cmap = {}
        for t in dst["cmap"].tables:
            if t.format != 14 and t.isUnicode():
                t12.cmap.update(t.cmap)
        t12.cmap[cp] = gname
        dst["cmap"].tables.append(t12)


def graft_codepoint(dst, cp, suffixes, deny=(), _cache={}):
    """按字重为当前 face 补一个码位。返回是否成功。"""
    key = (cp, tuple(suffixes), deny)
    if key not in _cache:
        _cache[key] = pick_noto(cp, suffixes, deny)
    fp = _cache[key]
    if not fp:
        return False
    src = TTFont(fp, lazy=True)
    gname = src.getBestCmap().get(cp)
    if gname is None:
        return False
    new = graft_glyph(dst, src, gname)
    if new is None:
        new = gname  # 同名已存在，直接映射
    graft_cmap(dst, cp, new)
    return True


SCRIPTS_WANTED = {"arab", "hebr"}


def merge_gdef(dst_font, src_font):
    """合并 glyph 分类（mark/base/lig）与 MarkGlyphSets——mark 定位的前提。"""
    if "GDEF" not in src_font:
        return
    sg = src_font["GDEF"].table
    if "GDEF" not in dst_font:
        dst_font["GDEF"] = deepcopy(src_font["GDEF"])
        return
    dg = dst_font["GDEF"].table
    if getattr(sg, "GlyphClassDef", None) is not None:
        if getattr(dg, "GlyphClassDef", None) is None:
            dg.GlyphClassDef = deepcopy(sg.GlyphClassDef)
        else:
            for gname, cls in sg.GlyphClassDef.classDefs.items():
                dg.GlyphClassDef.classDefs.setdefault(gname, cls)
    # MarkGlyphSets：dst 无则整体搬，有则追加并记录偏移
    mgs = getattr(sg, "MarkGlyphSetsDef", None)
    if mgs is not None:
        mgs.ensureDecompiled()
        if getattr(dg, "MarkGlyphSetsDef", None) is None:
            dg.MarkGlyphSetsDef = deepcopy(mgs)
            return 0
        d = dg.MarkGlyphSetsDef
        d.ensureDecompiled()
        offset = len(d.Coverage)
        d.Coverage.extend(deepcopy(mgs.Coverage))
        d.MarkSetCount = len(d.Coverage)
        return offset
    return 0


def merge_shaping(dst_font, src_font, gsub_feats, gpos_feats):
    """把 src_font 中指定 feature 的 lookup 整体并入 dst：同名 feature 追加
    lookup 索引、否则新建；挂 src 的 arab/hebr script；GDEF 分类同步。
    双方 glyph 名共享同一目标字体的名字空间，无需 gid 重映射。"""
    # 深拷贝前必须递归 decompile，否则 lazy offset 对象拷贝后无法遍历/编译
    for _t in ("GSUB", "GPOS", "GDEF"):
        if _t in src_font:
            src_font[_t].ensureDecompiled(recurse=True)
    mk_offset = merge_gdef(dst_font, src_font)
    for tbl, keep in (("GSUB", gsub_feats), ("GPOS", gpos_feats)):
        if tbl not in src_font:
            continue
        src = src_font[tbl].table
        if not src.FeatureList or not src.LookupList:
            continue
        if tbl not in dst_font:  # 防御：目标缺此表（Sarasa 实际都有）
            dst_font[tbl] = deepcopy(src_font[tbl])
            continue
        dst = dst_font[tbl].table

        src_feat_idx = [i for i, r in enumerate(src.FeatureList.FeatureRecord)
                        if r.FeatureTag in keep]
        if not src_feat_idx:
            continue

        # 1) 深拷贝对应 lookup（markFilteringSet 索引补 mk_offset）
        lk_map = {}
        for si in sorted({i for fi in src_feat_idx
                          for i in src.FeatureList.FeatureRecord[fi]
                          .Feature.LookupListIndex}):
            lk = deepcopy(src.LookupList.Lookup[si])
            if lk.LookupFlag & 0x10:
                lk.MarkFilteringSet = lk.MarkFilteringSet + mk_offset
            dst.LookupList.Lookup.append(lk)
            lk_map[si] = len(dst.LookupList.Lookup) - 1

        # 2) feature：同 tag 追加 lookup，否则新建
        feat_map = {}
        for fi in src_feat_idx:
            fr = src.FeatureList.FeatureRecord[fi]
            new_lk = [lk_map[i] for i in fr.Feature.LookupListIndex]
            existing = None
            for di, dr in enumerate(dst.FeatureList.FeatureRecord):
                if dr.FeatureTag == fr.FeatureTag:
                    existing = di
                    break
            if existing is not None:
                cur = dst.FeatureList.FeatureRecord[existing].Feature
                cur.LookupListIndex = list(dict.fromkeys(
                    list(cur.LookupListIndex) + new_lk))
                feat_map[fr.FeatureTag] = existing
            else:
                nf = type(fr)()
                nf.FeatureTag = fr.FeatureTag
                nf.Feature = deepcopy(fr.Feature)
                nf.Feature.LookupListIndex = new_lk
                dst.FeatureList.FeatureRecord.append(nf)
                feat_map[fr.FeatureTag] = len(dst.FeatureList.FeatureRecord) - 1

        # 3) script：只挂 arab/hebr；同 tag 并入 LangSys，否则新建
        for sr in src.ScriptList.ScriptRecord:
            tag = sr.ScriptTag
            if tag not in SCRIPTS_WANTED:
                continue
            ls = sr.Script.DefaultLangSys
            if ls is None:
                continue
            feat_indices = list(dict.fromkeys(
                feat_map[src.FeatureList.FeatureRecord[i].FeatureTag]
                for i in ls.FeatureIndex
                if i < len(src.FeatureList.FeatureRecord)
                and src.FeatureList.FeatureRecord[i].FeatureTag in feat_map))
            if not feat_indices:
                continue
            exist = None
            for di, dr in enumerate(dst.ScriptList.ScriptRecord):
                if dr.ScriptTag == tag:
                    exist = di
                    break
            if exist is None:
                nls = type(ls)()
                nls.LookupOrder = None
                nls.ReqFeatureIndex = 0xFFFF
                nls.FeatureIndex = feat_indices
                nscript = type(sr)()
                nscript.ScriptTag = tag
                nscript.Script = deepcopy(sr.Script)
                nscript.Script.DefaultLangSys = nls
                dst.ScriptList.ScriptRecord.append(nscript)
            else:
                dls = dst.ScriptList.ScriptRecord[exist].Script.DefaultLangSys
                if dls is None:
                    dst.ScriptList.ScriptRecord[exist].Script.DefaultLangSys = \
                        deepcopy(ls)
                    dst.ScriptList.ScriptRecord[exist].Script.DefaultLangSys \
                        .FeatureIndex = feat_indices
                else:
                    dls.FeatureIndex = list(dict.fromkeys(
                        list(dls.FeatureIndex) + feat_indices))


def graft_all_glyphs(dst, src_font, target_cps):
    """搬 src 全部 glyph（保证 GSUB/GPOS 引用闭包，含无 cmap 的复合 mark），
    cmap 只映射目标字体原本覆盖的码位（覆盖与原版一致）。"""
    added = 0
    for g in src_font.getGlyphOrder():
        if graft_glyph(dst, src_font, g) is not None:
            added += 1
    tgt = set(target_cps)
    dst_cmap = set(dst.getBestCmap())
    for cp, g in src_font.getBestCmap().items():
        if cp in tgt and cp not in dst_cmap:
            graft_cmap(dst, cp, g)
    return added


# ---------------------------------------------------------------- 参数对齐

def copy_metrics(target, font, force_weight=None, panose_weight=None,
                 fs_sel=None, mac_style=None):
    assert target["head"].unitsPerEm == font["head"].unitsPerEm
    for attr in ("ascent", "descender", "lineGap"):
        setattr(font["hhea"], attr, getattr(target["hhea"], attr))
    font["head"].macStyle = mac_style if mac_style is not None \
        else target["head"].macStyle
    s, ts = font["OS/2"], target["OS/2"]
    for attr in (
        "sTypoAscender", "sTypoDescender", "sTypoLineGap",
        "usWinAscent", "usWinDescent",
        "usWidthClass", "fsType",
        "ulCodePageRange1", "ulCodePageRange2",
        "ulUnicodeRange1", "ulUnicodeRange2", "ulUnicodeRange3",
        "ulUnicodeRange4",
        "ySubscriptXSize", "ySubscriptYSize", "ySubscriptXOffset",
        "ySubscriptYOffset", "ySuperscriptXSize", "ySuperscriptYSize",
        "ySuperscriptXOffset", "ySuperscriptYOffset",
        "yStrikeoutSize", "yStrikeoutPosition",
        "achVendID",
    ):
        setattr(s, attr, getattr(ts, attr))
    s.usWeightClass = force_weight if force_weight is not None \
        else ts.usWeightClass
    s.fsSelection = fs_sel if fs_sel is not None else ts.fsSelection
    s.panose = deepcopy(ts.panose)
    if panose_weight is not None:
        s.panose.bWeight = panose_weight


def rewrite_name(target, font):
    ns, ts = font["name"], target["name"]
    drop = NAME_FROM_TARGET | NAME_DELETE_ALWAYS
    ns.names = [r for r in ns.names if r.nameID not in drop]
    for nid in sorted(NAME_FROM_TARGET):
        for rec in ts.names:
            if rec.nameID != nid:
                continue
            if nid == 3 and "copyright" in str(rec).lower():
                continue
            ns.setName(str(rec), nid, rec.platformID, rec.platEncID, rec.langID)
    if not any(r.nameID == 13 for r in ns.names):
        ns.setName(OFL_NAME13, 13, 3, 1, 0x409)
    if not any(r.nameID == 14 for r in ns.names):
        ns.setName(OFL_NAME14, 14, 3, 1, 0x409)


def rewrite_name_varstyle(font, tmpl, style_word):
    """SegUIVar 伪装：family 保持目标的 'Segoe UI Variable'，只改 style 相关条目。"""
    ns, ts = font["name"], tmpl["name"]
    drop = NAME_FROM_TARGET | NAME_DELETE_ALWAYS
    ns.names = [r for r in ns.names if r.nameID not in drop]
    fam = str(ts.getName(1, 3, 1, 0x409)) or "Segoe UI Variable"
    ps_base = str(ts.getName(6, 3, 1, 0x409)) or "SegoeUIVariable"
    # ID1：抄目标全部 lang 条目（family 原样）
    id1_langs = []
    for rec in ts.names:
        if rec.nameID == 1:
            ns.setName(str(rec), 1, rec.platformID, rec.platEncID, rec.langID)
            id1_langs.append((rec.platformID, rec.platEncID, rec.langID))
    # ID2：保留目标的 lang 结构，值统一为 style 词
    id2_langs = [(r.platformID, r.platEncID, r.langID)
                 for r in ts.names if r.nameID == 2] or [(3, 1, 0x409)]
    for pid, eid, lid in id2_langs:
        ns.setName(style_word, 2, pid, eid, lid)
    # ID4 full / ID6 ps：结构照目标，值按 style 生成
    full = fam if style_word == "Regular" else f"{fam} {style_word}"
    ps = ps_base if style_word == "Regular" else f"{ps_base}-{style_word}"
    for rec in ts.names:
        if rec.nameID == 4:
            ns.setName(full, 4, rec.platformID, rec.platEncID, rec.langID)
        elif rec.nameID == 6:
            ns.setName(ps, 6, rec.platformID, rec.platEncID, rec.langID)
    if not any(r.nameID == 4 for r in ns.names):
        ns.setName(full, 4, 3, 1, 0x409)
    if not any(r.nameID == 6 for r in ns.names):
        ns.setName(ps, 6, 3, 1, 0x409)
    # ID3 / ID16 / ID17
    ns.setName(f"{fam} {style_word}" if style_word != "Regular" else fam,
               3, 3, 1, 0x409)
    ns.setName(fam, 16, 3, 1, 0x409)
    ns.setName(style_word, 17, 3, 1, 0x409)
    if not any(r.nameID == 13 for r in ns.names):
        ns.setName(OFL_NAME13, 13, 3, 1, 0x409)
    if not any(r.nameID == 14 for r in ns.names):
        ns.setName(OFL_NAME14, 14, 3, 1, 0x409)


def rewrite_name_newweight(font, tmpl_face, disp, ui):
    """新字重：以 msyhl 对应 face 为模板做字符串替换。"""
    ns, ts = font["name"], tmpl_face["name"]
    drop = NAME_FROM_TARGET | NAME_DELETE_ALWAYS
    ns.names = [r for r in ns.names if r.nameID not in drop]
    for nid in sorted(NAME_FROM_TARGET):
        for rec in ts.names:
            if rec.nameID != nid:
                continue
            val = str(rec).replace("Light", disp)
            ns.setName(val, nid, rec.platformID, rec.platEncID, rec.langID)
    # zh-cn family/full 名若未含显示词则追加
    if not any(r.nameID == 13 for r in ns.names):
        ns.setName(OFL_NAME13, 13, 3, 1, 0x409)
    if not any(r.nameID == 14 for r in ns.names):
        ns.setName(OFL_NAME14, 14, 3, 1, 0x409)


# ---------------------------------------------------------------- hint

def run_hint(src_path, dst_path):
    env = dict(os.environ, LD_LIBRARY_PATH=TTA_LIB)
    subprocess.run([TTA_HINT, "-c", src_path, dst_path],
                   check=True, env=env, capture_output=True)


# ---------------------------------------------------------------- 主流程

def sync_metrics_headers(font):
    """save 前同步 hhea/vhea 的 numberOfMetrics。

    fontTools 编译 hmtx/vmtx 时才 setattr 到 header 表；若 header 表已先
    序列化，文件里保留旧值 → 反编译 IndexError（实测 vhea off-by-one）。
    按 compile 的“尾部等宽收缩”公式预计算，两边必然一致。
    """
    for htag, mtag, fname in (("hhea", "hmtx", "numberOfHMetrics"),
                              ("vhea", "vmtx", "numberOfVMetrics")):
        if mtag not in font or htag not in font:
            continue
        order = font.getGlyphOrder()
        m = font[mtag].metrics
        advs = [m[g][0] for g in order]  # 缺条目 → KeyError 响亮失败
        last = advs[-1]
        i = len(advs)
        while i > 1 and advs[i - 2] == last:
            i -= 1
        setattr(font[htag], fname, int(i))


def repair_vmtx(font):
    """ttfautohint 会在字形表尾部追加一个空字形（hmtx 跟着 +2B），但不补 vmtx：

    结果 vhea.numberOfVMetrics 比 vmtx 数据多 1 项，fontTools 反汇编直接
    IndexError（垂直排版/校验器全崩）。这里从原始字节手工解析 metrics，
    补上缺失的尾项（空字形 tsb=0），再同步 header。
    """
    if "vmtx" not in font or "vhea" not in font:
        return False
    try:
        font["vmtx"].metrics          # 触发反汇编，正常则无需修复
        return False
    except Exception:
        pass
    import struct as _s
    raw = font.reader["vmtx"]
    order = font.getGlyphOrder()
    ng = len(order)
    n = font["vhea"].numberOfVMetrics
    n = min(n, ng)
    advs, tsbs = [], []
    off = 0
    for _ in range(n):                 # n 个 (advance, tsb) 长项
        a, t = _s.unpack_from(">Hh", raw, off)
        advs.append(a); tsbs.append(t); off += 4
    short = _s.unpack_from(f">{(len(raw) - off) // 2}h", raw, off)
    tail_adv = advs[-1] if advs else font["head"].unitsPerEm
    covered = n + len(short)
    m = {}
    for i, g in enumerate(order):
        if i < n:
            m[g] = (advs[i], tsbs[i])
        elif i < covered:
            m[g] = (tail_adv, short[i - n])
        else:                          # ttfautohint 追加的空字形
            m[g] = (tail_adv, 0)
    font["vmtx"].metrics = m
    sync_metrics_headers(font)
    print(f"  [repair vmtx] 补 {ng - covered} 项（ttfautohint 追加字形）")
    return True


def add_gdi_tables(font, tmpl):
    """补齐 GDI 小字号三件表（原版有、我们缺；Explorer/cmd 这类 GDI 路径会读）。

    - VDMX：与字形无关的 ppem→行高表，直接拷原版字节。拷了之后 GDI 的行高
      选择回到原版行为（无表时 GDI 用 usWinAscent+Descent 合成，与原版不同）。
    - LTSH：每字形 yPels 按字形名从模板映射，新增字形给模板众数 50。
    - hdmx：宽度按**我们自己的 advance** 用 GDI MulDiv 同款公式
      （round-half-up = (adv*ppem + upem/2)//upem）算 —— 与 GDI 无表时的回退
      计算完全一致 ⇒ 渲染行为零变化，纯粹补齐 parity。
    """
    import struct as _s
    from fontTools.ttLib.tables.DefaultTable import DefaultTable
    from fontTools.ttLib.tables._h_d_m_x import table__h_d_m_x, _GlyphnamedList
    import array as _array

    order = font.getGlyphOrder()
    upem = font["head"].unitsPerEm

    # --- VDMX：原样字节拷贝 ---
    if "VDMX" in tmpl.reader.tables and "VDMX" not in font:
        v = DefaultTable("VDMX")
        v.data = tmpl.reader["VDMX"]
        font["VDMX"] = v

    # --- LTSH：按字形名映射 ---
    if "LTSH" in tmpl.reader.tables and "LTSH" not in font:
        raw = tmpl.reader["LTSH"]
        ver, n = _s.unpack(">HH", raw[:4])
        yp = list(raw[4:4 + n])
        torder = tmpl.getGlyphOrder()
        tmap = {g: yp[i] for i, g in enumerate(torder) if i < len(yp)}
        data = _s.pack(">HH", ver, len(order)) + bytes(tmap.get(g, 50) for g in order)
        lt = DefaultTable("LTSH")
        lt.data = data
        font["LTSH"] = lt

    # --- hdmx：17 档 ppem（与原版同档），按 GDI 回退公式算 ---
    if "hdmx" not in tmpl.reader.tables:
        return
    ppems = (11, 12, 13, 15, 16, 17, 19, 21, 24, 27, 29, 32, 33, 37, 42, 46, 50)
    hmtx = font["hmtx"].metrics
    rev = font.getReverseGlyphMap()
    hd = table__h_d_m_x("hdmx")
    hd.hdmx = {}
    for ppem in ppems:
        # hdmx 宽度是 uint8；Sarasa 侧的超宽阿语符号（uniFDFD, adv≈9.8em）
        # 在 ppem50 会算出 >255，clamp 到上限（原版 Segoe 该字形没这么大，
        # 属拉丁/阿语 advance 口径差异，GDI 冷门字形 + 大字号，可忽略）
        ws = _array.array(
            "B", [min(255, (hmtx[g][0] * ppem + upem // 2) // upem) for g in order])
        hd.hdmx[ppem] = _GlyphnamedList(rev, ws)
    font["hdmx"] = hd


def _drop_var_devices(obj, depth=0):
    """遍历布局对象，摘掉 VariationIndex(DeltaFormat=0x8000) 设备表。"""
    if depth > 14 or obj is None:
        return
    if isinstance(obj, (list, tuple)):
        for x in obj:
            _drop_var_devices(x, depth + 1)
        return
    if not hasattr(obj, "__dict__"):
        return
    for k, v in list(vars(obj).items()):
        if (k.endswith("Device") and v is not None
                and getattr(v, "DeltaFormat", None) == 0x8000):
            setattr(obj, k, None)
        else:
            _drop_var_devices(v, depth + 1)


def backfill_template_layout(font, metrics_tmpl):
    """parity：布局表换回模板（微软原版）的 GSUB/GPOS/GDEF + legacy kern。

    base 是 Sarasa UI（upem 1000→2048 缩放），其自带 liga/calt/kern/palt 与
    原版排版行为不一致：实测成品 GPOS kern —— msyh 0→2620（外来对）、
    segoe 20490→4489（整套被置换），原版遗留 kern 表（msyh 583、segoe 8292
    对）全部缺失 → HarfBuzz/LO 对齐漂移。修法：
    1) 模板按当前 glyph 名单 subset（引用不存在字形的 lookup/特征自动剪除），
       只取其 GSUB/GPOS/GDEF；模板 upem=2048=UPEM，锚点值无需换算；
    2) legacy kern 表单独 pair 级过滤拷入（键=字形名二元组，双端都在才留）；
    3) 阿语/希伯来 merge_shaping 仍在此之后跑，叠加到模板布局之上。
    不加 DSIG：HB/LO 只读布局内容，从不读签名。"""
    from copy import deepcopy
    from fontTools import subset as subset_mod

    path = getattr(metrics_tmpl, "_target_path", None)
    if not path:
        rf = getattr(metrics_tmpl, "reader", None)
        path = getattr(getattr(rf, "file", None), "name", None)
    if not path or not os.path.exists(path):
        print("    [!] parity 跳过：模板无可用路径")
        return -1
    idx = getattr(metrics_tmpl, "_target_idx", -1)

    def reopen(lazy):
        return TTFont(path, fontNumber=idx, lazy=lazy) if idx >= 0 \
            else TTFont(path, lazy=lazy)

    # 1) 模板按当前名单 subset → 原生 GSUB/GPOS/GDEF
    t = reopen(False)
    # 可变字体模板(Segoe UI Variable)：GDEF VarStore + GPOS 的 VarIdx 会让
    # subset 的 varidx 修剪 IndexError(items[minor] 越界) → 静态化：丢 VarStore
    # 与 VariationIndex 设备表（Positioning 取默认实例值，特征集仍与模板一致）
    if "GDEF" in t:
        gt = t["GDEF"].table
        if getattr(gt, "VarStore", None) is not None:
            del gt.VarStore                      # hasattr 才是 fontTools 的判据
            if hasattr(gt, "VarIdxMap"):
                del gt.VarIdxMap
            for _tb in ("GPOS", "GSUB", "GDEF"):
                if _tb in t:
                    _drop_var_devices(t[_tb].table)
    tglyphs = set(t.getGlyphOrder())
    keep = sorted(g for g in font.getGlyphOrder() if g in tglyphs)
    opts = subset_mod.Options()
    opts.layout_features = ["*"]
    opts.layout_scripts = ["*"]
    opts.layout_closure = False  # 关键：不许闭包把模板独有字形拉回（我们只取布局表，
    #                          # 字形集仍是我们自己的，引用多余字形的 lookup 交给 subset 剪）
    opts.glyph_names = True
    opts.hinting = False
    opts.name_IDs = ["*"]
    opts.name_languages = ["*"]
    opts.name_legacy = True
    opts.notdef_glyph = False
    opts.notdef_outline = False
    opts.recommended_glyphs = False
    opts.drop_tables = list(opts.drop_tables) + ["kern"]  # legacy kern 另走 pair 过滤
    sub = subset_mod.Subsetter(options=opts)
    sub.populate(glyphs=keep)
    sub.subset(t)
    for tb in ("GSUB", "GPOS", "GDEF"):
        if tb in t:
            font[tb] = t[tb]
        elif tb in font:
            del font[tb]

    # 2) legacy kern：pair 级过滤
    n_pairs = 0
    raw = reopen(True)
    if "kern" in raw.keys():
        names = set(font.getGlyphOrder())
        kt = deepcopy(raw["kern"])
        for st in kt.kernTables:
            st.kernTable = {k: v for k, v in st.kernTable.items()
                            if k[0] in names and k[1] in names}
            n_pairs += len(st.kernTable)
        font["kern"] = kt
    print(f"    parity 回填: GSUB={'Y' if 'GSUB' in font else '-'}"
          f" GPOS={'Y' if 'GPOS' in font else '-'}"
          f" GDEF={'Y' if 'GDEF' in font else '-'}"
          f" + kern {n_pairs} 对 (名单 {len(keep)})")
    return n_pairs


def build_face(src_key, src_idx, target_cps, metrics_tmpl, name_tmpl,
               label, weight_key, extra_metrics=None, extra_name=None,
               arab=True, var_style=None):
    t0 = time.time()
    font = TTFont(SRC_TTC, fontNumber=src_idx, lazy=False)
    do_subset(font, target_cps)

    # --- Noto 补码位 ---
    missing = sorted(set(target_cps) - set(font.getBestCmap()))
    suffixes = NOTO_SUFFIX[weight_key]
    # 1) 阿语/希伯来文种 face：整字体移植 + 连写数据合并
    arab_fp = pick_noto(0x0627, [s for s in suffixes] or ["-Regular.ttf"],
                        deny=("Serif", "Kufi", "Naskh"))
    heb_fp = pick_noto(0x05D0, suffixes, deny=("Serif",))
    merged_fonts = []
    got = 0
    if arab and arab_fp and any(0x600 <= c <= 0x6FF for c in missing):
        af = TTFont(arab_fp, lazy=True)
        graft_all_glyphs(font, af, target_cps)
        merged_fonts.append((af, ARB_GSUB, ARB_GPOS))
        got += 1
    if any(0x590 <= c <= 0x5FF for c in missing) and heb_fp:
        hf = TTFont(heb_fp, lazy=True)
        graft_all_glyphs(font, hf, target_cps)
        merged_fonts.append((hf, {"ccmp", "locl"}, ARB_GPOS))
        got += 1
    # 2) 其余码位逐个补
    still = sorted(set(target_cps) - set(font.getBestCmap()))
    fail = []
    for cp in still:
        if not graft_codepoint(font, cp, suffixes, deny=("Serif", "Kufi",
                                                          "Naskh")) \
           and not graft_codepoint(font, cp, suffixes):  # 兜底：放行 Serif
            fail.append(cp)
    # 原版对未分配码位映射空字形（如 U+1CBB/1CBC contours=0）→ 造空字形对齐
    tmpl_cmap = metrics_tmpl.getBestCmap()
    ratio = font["head"].unitsPerEm / metrics_tmpl["head"].unitsPerEm
    for cp in list(fail):
        g = tmpl_cmap.get(cp)
        gl = metrics_tmpl["glyf"][g] if g else None
        if gl is not None and getattr(gl, "numberOfContours", 1) == 0:
            new = f"empty{cp:04X}"
            if new not in font.getGlyphOrder():
                from fontTools.pens.ttGlyphPen import TTGlyphPen
                font["glyf"][new] = TTGlyphPen(None).glyph()
                adv, lsb = metrics_tmpl["hmtx"][g]
                font["hmtx"][new] = (round(adv * ratio), round(lsb * ratio))
                if "vmtx" in font:
                    font["vmtx"][new] = (font["head"].unitsPerEm, 0)
            graft_cmap(font, cp, new)
            fail.remove(cp)
    # 用户指定：仍未补上的直接从微软原版拷字形（MS_GLYPH_FALLBACK 开关控制）
    if MS_GLYPH_FALLBACK:
        for cp in list(fail):
            g = tmpl_cmap.get(cp)
            if not g:
                continue
            new = graft_glyph(font, metrics_tmpl, g)
            if new:
                graft_cmap(font, cp, new)
                fail.remove(cp)
    # 3) parity：先回填模板原生布局（Sarasa 底自带的连字/kern 与原版不一致，
    #    是 LO/终端对齐漂移的根因），再合并阿语/希伯来 shaping
    backfill_template_layout(font, metrics_tmpl)
    for af, gf, pf in merged_fonts:
        merge_shaping(font, af, gf, pf)

    # 布局/编码/name 表与 upem 无关，摘出避免 visitor 遍历（也更快）；
    # kern 是模板回填的 2048 值，同样不许被 scale_upem 碰
    _stash = {t: font[t] for t in ("GSUB", "GPOS", "GDEF", "cmap", "name",
                                   "kern")
              if t in font}
    for t in _stash:
        del font[t]
    scale_upem(font, UPEM)
    for _t, _v in _stash.items():
        font[_t] = _v
    if extra_metrics:
        copy_metrics(metrics_tmpl, font, **extra_metrics)
    else:
        copy_metrics(metrics_tmpl, font)
    if var_style:
        rewrite_name_varstyle(font, name_tmpl, var_style)
    elif extra_name:
        rewrite_name_newweight(font, name_tmpl, *extra_name)
    else:
        rewrite_name(name_tmpl, font)

    # --- 中间落盘 → ttfautohint → 读回 ---
    os.makedirs(TMP_DIR, exist_ok=True)
    glyf = font["glyf"]  # 新 graft 的 glyph 无 bounds，hhea/maxp 需要
    for _g in font.getGlyphOrder():
        glyf[_g].recalcBounds(glyf)
    sync_metrics_headers(font)
    tmp1 = os.path.join(TMP_DIR, f"_raw_{abs(hash(label)) % 10**8}.ttf")
    tmp2 = os.path.join(TMP_DIR, f"_hint_{abs(hash(label)) % 10**8}.ttf")
    font.save(tmp1)
    del font
    try:
        run_hint(tmp1, tmp2)
        hinted = TTFont(tmp2, lazy=False)
    except Exception as e:
        print(f"  [hint失败,保留无hint] {label}: {e}")
        hinted = TTFont(tmp1, lazy=False)
    repair_vmtx(hinted)   # ttfautohint 追加字形后 vmtx 缺尾项（未 hint 路径也可能缺）
    # gasp：ttfautohint 写成单段 {65535:15}（ClearType 全开，大字有彩边）。
    # 恢复原版分段策略（微软按 ppem 调的：小字 ClearType、大字灰度平滑）。
    if "gasp" in metrics_tmpl:
        hinted["gasp"] = metrics_tmpl["gasp"]
    add_gdi_tables(hinted, metrics_tmpl)   # hdmx/LTSH/VDMX 三件补齐（模板有则补）
    for p in (tmp1, tmp2):
        if os.path.exists(p):
            os.remove(p)
    print(f"  [ok] {label:<44} 补{len(missing)}缺{len(fail)}码位 "
          f"{time.time()-t0:5.1f}s")
    return hinted


def rewrite_name_vf(target, font):
    """VF 身份条目（1,2,3,4,6,16,17）照目标 Segoe UI Variable；
    Inter 源自带的版权/版本/OFL（0,5,7..13,14）原样保留。"""
    ns, ts = font["name"], target["name"]
    drop = NAME_FROM_TARGET | NAME_DELETE_ALWAYS
    ns.names = [r for r in ns.names if r.nameID not in drop]
    for nid in sorted(NAME_FROM_TARGET):
        for rec in ts.names:
            if rec.nameID == nid:
                ns.setName(str(rec), nid, rec.platformID,
                           rec.platEncID, rec.langID)
    if not any(r.nameID == 13 for r in ns.names):
        ns.setName(OFL_NAME13, 13, 3, 1, 0x409)
    if not any(r.nameID == 14 for r in ns.names):
        ns.setName(OFL_NAME14, 14, 3, 1, 0x409)


def setup_var_instances(font):
    """按目标命名习惯重建 fvar 具名实例（Light..Bold；opsz 取轴默认值）。"""
    fvar = font["fvar"]
    axes = {a.axisTag: a for a in fvar.axes}
    ns = font["name"]
    used = {r.nameID for r in ns.names}

    def nid_for(s):
        for r in ns.names:
            if r.nameID >= 256 and str(r) == s:
                return r.nameID
        n = 256
        while n in used:
            n += 1
        used.add(n)
        ns.setName(s, n, 3, 1, 0x409)
        ns.setName(s, n, 1, 0, 0)
        return n

    from fontTools.ttLib.tables._f_v_a_r import NamedInstance
    insts = []
    for s, w in (("Light", 300), ("Semilight", 350), ("Regular", 400),
                 ("Semibold", 600), ("Bold", 700)):
        co = {"wght": float(w)}
        if "opsz" in axes:
            co["opsz"] = float(axes["opsz"].defaultValue)
        ni = NamedInstance()
        ni.subfamilyNameID = nid_for(s)
        ni.coordinates = co
        insts.append(ni)
    fvar.instances = insts


def pad_varidx_maps(font):
    """graft 在 subset 之后往 glyphOrder 尾部追加字形，但 HVAR 的
    DeltaSetIndexMap（fontTools 类名 VarIdxMap）仍只覆盖 subset 时的 glyph 集
    （Inter: mapping 2593 < glyphOrder 3336，缺 CR/NULL/uni05D0 等 743 个 graft 字形）。
    保存时 VarIdxMap.preWrite 按全 glyphOrder 索引 mapping → KeyError('CR')。
    按 OT 规范「glyph ID 超出映射范围取末位值」补齐——与 fontTools postRead
    解码时的 padding 行为、读取方语义完全一致（末位值 = 解码序最后一条）。"""
    go = font.getGlyphOrder()
    n = 0
    for tag, attrs in (("HVAR", ("AdvWidthMap", "LSBMap", "RSBMap")),
                       ("VVAR", ("AdvWidthMap", "LSBMap", "RSBMap")),
                       ("GDEF", ("VarIdxMap",))):
        if tag not in font:
            continue
        tbl = getattr(font[tag], "table", font[tag])
        for a in attrs:
            obj = getattr(tbl, a, None)
            m = getattr(obj, "mapping", None) if obj is not None else None
            if isinstance(m, dict) and m:
                pad = m[next(reversed(m))]  # dict 插入序 = 解码时 glyphOrder 序
                before = len(m)
                for g in go:
                    m.setdefault(g, pad)
                n += len(m) - before
    return n


def build_segoevf():
    """SegUIVar.ttf：真可变字体——InterVariable 为底，family 伪装 Segoe UI Variable。

    upem 同为 2048 无需缩放；目标无 hint 方案（ttfautohint 不支持 VF），
    wght 轴 100-900（比原 300-700 更宽）、opsz 14-32（原 5-36）。
    """
    t0 = time.time()
    target = load_target("SegUIVar.ttf", 0)
    target_cps = get_cps(target)
    font = TTFont(os.path.join(HERE, "deps/inter/InterVariable.ttf"), lazy=False)
    if "cvar" in font and "cvt " not in font:
        del font["cvar"]  # 无 cvt 时 cvar 无意义，避免编译歧路
    do_subset(font, target_cps)

    # Noto 补码位（与 build_face 同流程：目标无阿语，希伯来 3 码位整字体移植）
    missing = sorted(set(target_cps) - set(font.getBestCmap()))
    suffixes = NOTO_SUFFIX["R"]
    merged_fonts = []
    arab_fp = pick_noto(0x0627, suffixes, deny=("Serif", "Kufi", "Naskh"))
    heb_fp = pick_noto(0x05D0, suffixes, deny=("Serif",))
    if arab_fp and any(0x600 <= c <= 0x6FF for c in missing):
        af = TTFont(arab_fp, lazy=True)
        graft_all_glyphs(font, af, target_cps)
        merged_fonts.append((af, ARB_GSUB, ARB_GPOS))
    if heb_fp and any(0x590 <= c <= 0x5FF for c in missing):
        hf = TTFont(heb_fp, lazy=True)
        graft_all_glyphs(font, hf, target_cps)
        merged_fonts.append((hf, {"ccmp", "locl"}, ARB_GPOS))
    fail = []
    for cp in sorted(set(target_cps) - set(font.getBestCmap())):
        if not graft_codepoint(font, cp, suffixes,
                               deny=("Serif", "Kufi", "Naskh")) \
           and not graft_codepoint(font, cp, suffixes):
            fail.append(cp)
    tmpl_cmap = target.getBestCmap()
    for cp in list(fail):  # 目标空字形（未分配码位）→ 造空字形对齐
        g = tmpl_cmap.get(cp)
        gl = target["glyf"][g] if g else None
        if gl is not None and getattr(gl, "numberOfContours", 1) == 0:
            new = f"empty{cp:04X}"
            if new not in font.getGlyphOrder():
                from fontTools.pens.ttGlyphPen import TTGlyphPen
                font["glyf"][new] = TTGlyphPen(None).glyph()
                adv, lsb = target["hmtx"][g]
                font["hmtx"][new] = (adv, lsb)  # upem 同为 2048
            graft_cmap(font, cp, new)
            fail.remove(cp)
    if MS_GLYPH_FALLBACK:  # 用户指定：剩余从目标（原版）拷字形
        for cp in list(fail):
            g = tmpl_cmap.get(cp)
            if g:
                new = graft_glyph(font, target, g)
                if new:
                    graft_cmap(font, cp, new)
                    fail.remove(cp)
    backfill_template_layout(font, target)
    for af, gf, pf in merged_fonts:
        merge_shaping(font, af, gf, pf)

    copy_metrics(target, font)   # upem 一致，无需 scale_upem
    rewrite_name_vf(target, font)
    setup_var_instances(font)
    sync_metrics_headers(font)
    pad_varidx_maps(font)
    for g in font.getGlyphOrder():
        font["glyf"][g].recalcBounds(font["glyf"])
    print(f"  [ok] {'SegUIVar.ttf[VF Inter]':<44} "
          f"补{len(missing)}缺{len(fail)}码位 {time.time()-t0:5.1f}s")
    return font


def build_notoemoji():
    """seguiemj.ttf：Noto Color Emoji 3D（google/fonts COLRv1）→ 伪装 Segoe UI Emoji。

    目标原版也是 COLRv1 → DWrite 渲染路径一致（本机 apt 的 CBDT 位图版不能用）。
    Noto upem 1024 保守不缩放（scaleUpem 对 COLRv1 LayerList 的 76786 条
    覆盖不确定，缩放恐致渐变错位），行高/OS2 按 upem 比例缩放抄目标，
    视觉行高一致；upem 数值 1024≠2048 是本字体唯一有意偏差。
    """
    t0 = time.time()
    target = load_target("seguiemj.ttf", 0)
    target_cps = get_cps(target)
    font = TTFont(os.path.join(HERE, "deps/NotoColorEmoji-gf.ttf"), lazy=False)
    # 保留 Noto 全部码位（含目标没有的新表情），再尝试目标码位
    do_subset(font, sorted(set(target_cps) | set(font.getBestCmap())))

    # 目标独有码位（ASCII/符号为主）→ Noto Sans 单色轮廓补齐（与目标 base 层一致）
    missing = sorted(set(target_cps) - set(font.getBestCmap()))
    suffixes = NOTO_SUFFIX["R"]
    fail = []
    for cp in missing:
        if not graft_codepoint(font, cp, suffixes,
                               deny=("Serif", "Kufi", "Naskh")) \
           and not graft_codepoint(font, cp, suffixes):
            fail.append(cp)
    tmpl_cmap = target.getBestCmap()
    ratio = font["head"].unitsPerEm / target["head"].unitsPerEm  # 0.5
    for cp in list(fail):  # 目标空字形 → 造空字形
        g = tmpl_cmap.get(cp)
        gl = target["glyf"][g] if g else None
        if gl is not None and getattr(gl, "numberOfContours", 1) == 0:
            new = f"empty{cp:04X}"
            if new not in font.getGlyphOrder():
                from fontTools.pens.ttGlyphPen import TTGlyphPen
                font["glyf"][new] = TTGlyphPen(None).glyph()
                adv, lsb = target["hmtx"][g]
                font["hmtx"][new] = (round(adv * ratio), round(lsb * ratio))
                if "vmtx" in font:  # NotoColorEmoji 带 vmtx，缺条目会编译失败
                    font["vmtx"][new] = (font["head"].unitsPerEm, 0)
            graft_cmap(font, cp, new)
            fail.remove(cp)
    if MS_GLYPH_FALLBACK:  # 用户指定：剩余从目标拷
        for cp in list(fail):
            g = tmpl_cmap.get(cp)
            if g:
                new = graft_glyph(font, target, g)
                if new:
                    graft_cmap(font, cp, new)
                    fail.remove(cp)

    # 行高/OS2：按 upem 比例抄目标（font 1024 / target 2048 → 视觉等高）
    th, oh = target["hhea"], font["hhea"]
    for attr in ("ascent", "descent", "lineGap", "advanceWidthMax",
                 "minLeftSideBearing", "minRightSideBearing", "xMaxExtent",
                 "caretOffset"):
        setattr(oh, attr, round(getattr(th, attr) * ratio))
    to, oo = target["OS/2"], font["OS/2"]
    for attr in ("sTypoAscender", "sTypoDescender", "sTypoLineGap",
                 "usWinAscent", "usWinDescent", "xAvgCharWidth",
                 "sxHeight", "sCapHeight"):
        if hasattr(to, attr) and hasattr(oo, attr):
            setattr(oo, attr, round(getattr(to, attr) * ratio))
    oo.fsSelection = to.fsSelection
    oo.usWeightClass = to.usWeightClass
    oo.usWidthClass = to.usWidthClass
    import copy as _copy
    oo.panose = _copy.deepcopy(to.panose)
    for attr in ("ulCodePageRange1", "ulCodePageRange2"):
        if hasattr(to, attr) and hasattr(oo, attr):
            setattr(oo, attr, getattr(to, attr))
    font["head"].macStyle = target["head"].macStyle

    rewrite_name(target, font)  # 身份=目标；Noto/Google OFL 版权保留
    sync_metrics_headers(font)
    for g in font.getGlyphOrder():
        font["glyf"][g].recalcBounds(font["glyf"])
    print(f"  [ok] {'seguiemj.ttf[Noto COLRv1]':<44} "
          f"补{len(missing)}缺{len(fail)}码位 {time.time()-t0:5.1f}s")
    return font


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    src_idx = find_src_index()
    print("源 face:", {k: src_idx[k] for k in SRC_SELECTOR})

    groups = {}  # file -> [(order, font)]

    # A) 原字体 12 face
    for key, fn, fidx in COPY_TASKS:
        target = load_target(fn, fidx)
        label = f"{fn}[{fidx}] {target['name'].getDebugName(1)}"
        font = build_face(key, src_idx[key], get_cps(target),
                          target, target, label, key)
        groups.setdefault(fn, []).append((fidx, font))

    # B) 新增字重（metrics 模板=msyh.ttc，name 模板=msyhl）
    for src_key, disp, wclass, pano_w, out_fn in NEW_WEIGHTS:
        for ui in (False, True):
            t_idx = 1 if ui else 0
            mt = load_target("msyh.ttc", t_idx)          # 行高模板
            nt = load_target("msyhl.ttc", t_idx)          # name 结构模板
            label = f"{out_fn}[{'UI' if ui else 'plain'}] {disp}"
            font = build_face(
                src_key, src_idx[src_key], get_cps(mt),
                mt, nt, label, src_key,
                extra_metrics=dict(force_weight=wclass,
                                   panose_weight=pano_w,
                                   fs_sel=0x100, mac_style=0),
                extra_name=(disp, ui),
                arab=False)  # 雅黑家族无阿语，不合并
            # name 里 family 显示词已替换；新 face 顺序：plain, UI
            groups.setdefault(out_fn, []).append((t_idx, font))

    # C) SegUIVar.ttf：真可变字体（InterVariable 底 + Noto 补位 + family 伪装）
    groups.setdefault("SegUIVar.ttf", []).append((0, build_segoevf()))

    # D) seguiemj.ttf：Noto Color Emoji 3D（COLRv1 同格式替换）
    groups.setdefault("seguiemj.ttf", []).append((0, build_notoemoji()))

    print("\n写出文件:")
    total = 0
    for fn, items in sorted(groups.items()):
        items.sort(key=lambda x: x[0])
        out = os.path.join(OUT_DIR, fn)
        if len(items) > 1 or fn.endswith(".ttc"):
            coll = TTCollection()
            coll.version = 0x00020000
            coll.fonts = [f for _, f in items]
            coll.save(out)
        else:
            items[0][1].save(out)
        size = os.path.getsize(out)
        total += size
        print(f"  [out] {fn:<16} {size/1024/1024:7.2f} MB")
    print(f"合计 {total/1024/1024:.1f} MB -> {OUT_DIR}")


if __name__ == "__main__":
    main()