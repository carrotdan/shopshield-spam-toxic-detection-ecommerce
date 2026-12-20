#!/usr/bin/env python3
"""Build the thesis DOCX from the markdown drafts using the reference thesis DOCX
as a template (template surgery; see final_reports/BUILD_DECISIONS.md).

Pipeline
  1. prepare markdown  ->  .build/body.md  (front matter + chapters 1..6)
  2. pandoc            ->  .build/body.docx (markdown -> WordprocessingML)
  3. restyle           ->  remap pandoc paragraph styles to the template styles,
                           rebuild tables/images/bookmarks
  4. splice            ->  keep the Vietnamese title pages + supervisor page of the
                           template, append the generated content, keep the template
                           sections, header, footers and styles
  5. toc/lof/lot       ->  regenerate the three Word fields with cached entries
  6. render            ->  LibreOffice PDF to read the real page numbers,
                           build again with those numbers, then verify

Usage
  python3 final_reports/build_thesis.py [--no-verify]
"""
from __future__ import annotations

import collections
import json
import re
import shutil
import subprocess
import sys
import zipfile
from copy import deepcopy
from pathlib import Path

from lxml import etree
from PIL import ImageFont

ROOT = Path(__file__).resolve().parent

FONT_REGULAR = "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"
DRAFT = ROOT / "draft"
TEMPLATE = ROOT / "Khoa_luan_tot_nghiep_Pham_Hoang_Tri.docx"
OUT = ROOT / "Khoa_luan_tot_nghiep_ShopShield_AI_demo.docx"
BUILD = ROOT / ".build"

TEXT_WIDTH = 9071  # twips, text area of the template page: 11906-1701-1134
MAX_IMG_W_TW = 8800
MAX_IMG_H_TW = 11500
EMU_PER_TWIP = 635

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
WP_NS = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
PIC_NS = "http://schemas.openxmlformats.org/drawingml/2006/picture"
XML_NS = "http://www.w3.org/XML/1998/namespace"


def q(name: str) -> str:
    prefix, local = name.split(":")
    return "{%s}%s" % (
        {
            "w": W_NS,
            "r": R_NS,
            "wp": WP_NS,
            "a": A_NS,
            "pic": PIC_NS,
        }[prefix],
        local,
    )


def el(tag: str, **attrs) -> etree._Element:
    node = etree.Element(q(tag))
    for k, v in attrs.items():
        if k == "xml:space":
            node.set("{%s}space" % XML_NS, v)
        else:
            node.set(q("w:" + k), str(v))
    return node


def sub(parent, tag: str, **attrs):
    node = el(tag, **attrs)
    parent.append(node)
    return node


def para_text(p) -> str:
    return "".join(t.text or "" for t in p.iter(q("w:t")))


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


# --------------------------------------------------------------------------- #
# 1. markdown preparation
# --------------------------------------------------------------------------- #
# Times New Roman misses some of the glyphs the drafts use; transliterate them.
GLYPH_MAP = {
    "\u2192": "->",
    "\u2190": "<-",
    "\u2194": "<->",
    "\u21d2": "=>",
    "\u207b": "-",
    "\u2075": "5",
    "\u2074": "4",
    "\u2070": "0",
    "\u2713": "yes",
    "\u2717": "no",
}

CAPTION_RE = re.compile(r"^\*(Table \d+\.\d+\..+)\*\s*$")
FIGURE_CAPTION_RE = re.compile(r"^\*(Figure \d+\.\d+\..+)\*\s*$")
IMAGE_RE = re.compile(r"^!\[(.*?)\]\((.+?)\)\s*$")

PLACEHOLDERS = {
    "EXECUTIVE SUMMARY": (
        "*[TO BE ADDED: one-page executive summary "
        "(problem, method, results, recommendations).]*"
    ),
    "ABSTRACT": "*[TO BE ADDED: abstract in English.]*",
}


def split_md_sections(text: str):
    """Split a markdown file on '# ' headings -> list of (title, body)."""
    out: list[tuple[str, str]] = []
    title = None
    buf: list[str] = []
    for line in text.splitlines():
        if line.startswith("# "):
            if title is not None:
                out.append((title, "\n".join(buf).strip()))
            title = line[2:].strip()
            buf = []
        else:
            buf.append(line)
    if title is not None:
        out.append((title, "\n".join(buf).strip()))
    return out


def md_subsection(body: str, heading: str) -> str:
    """Return the body of a '## heading' subsection inside a markdown body."""
    pattern = re.compile(r"^## " + re.escape(heading) + r"\s*$", re.M)
    m = pattern.search(body)
    if not m:
        return ""
    rest = body[m.end():]
    nxt = re.search(r"^#{2,3} ", rest, re.M)
    return rest[: nxt.start()].strip() if nxt else rest.strip()


def read_title_page() -> dict:
    """Read title, student, supervisor fields from the draft front matter."""
    text = (DRAFT / "00_title_and_toc.md").read_text(encoding="utf-8")
    sections = split_md_sections(text)
    info = {"title": "", "student": "", "student_id": "", "supervisor": "", "class": ""}
    for title, body in sections:
        if title.startswith("ShopShield"):
            info["title"] = title
            fields = dict(
                re.findall(r"\*\*(.+?):\*\*\s*(.+)", body)
            )
            info["student"] = fields.get("Student", "").strip()
            info["student_id"] = fields.get("Student ID", "").strip()
            info["supervisor"] = fields.get("Supervisor", "").strip()
            info["class"] = fields.get("Class", "").strip()
    if not info["title"]:
        raise SystemExit("could not read the thesis title from 00_title_and_toc.md")
    return info


def prepare_markdown() -> tuple[str, dict]:
    """Assemble one markdown document: English front matter + chapters 1..6."""
    info = read_title_page()
    front = split_md_sections((DRAFT / "00_title_and_toc.md").read_text(encoding="utf-8"))
    contents_body = next(body for title, body in front if title == "Contents")
    ack_body = next(body for title, body in front if title == "Acknowledgements")
    abbrev = md_subsection(contents_body, "List of Abbreviations")

    parts = [
        "# ACKNOWLEDGEMENTS",
        "",
        ack_body,
        "",
        "# CONTENTS",
        "",
        "# LIST OF ABBREVIATIONS",
        "",
        abbrev,
        "",
        "# LIST OF FIGURES",
        "",
        "# LIST OF TABLES",
        "",
    ]
    for heading, note in PLACEHOLDERS.items():
        parts += ["# " + heading, "", note, ""]

    for name in [
        "01_introduction.md",
        "02_literature_review.md",
        "03_product_design.md",
        "04_deployment_business.md",
        "05_conclusion_roadmap.md",
        "06_references_apa.md",
    ]:
        parts += [(DRAFT / name).read_text(encoding="utf-8").strip(), ""]

    md = "\n".join(parts)

    # glyphs that Times New Roman cannot render
    for bad, good in GLYPH_MAP.items():
        md = md.replace(bad, good)

    # italic "*Table 1.1. Caption.*" lines -> paragraph with the template caption
    # style ("heading 6", styleId 7) so the List of Tables field can pick them up;
    # the same for "*Figure 3.1. Caption.*" with the figure caption style
    # ("heading 4", styleId 5). When a figure caption line follows an image, the
    # markdown alt text is dropped so the caption is not printed twice.
    src_lines = md.splitlines()
    lines = []
    for i, line in enumerate(src_lines):
        m = CAPTION_RE.match(line)
        if m:
            lines += ['::: {custom-style="heading 6"}', m.group(1).strip(), ":::"]
            continue
        m = FIGURE_CAPTION_RE.match(line)
        if m:
            lines += ['::: {custom-style="heading 4"}', m.group(1).strip(), ":::"]
            continue
        img = IMAGE_RE.match(line)
        if img:
            nxt = next((l for l in src_lines[i + 1:] if l.strip()), "")
            if FIGURE_CAPTION_RE.match(nxt):
                lines += ["![](%s)" % img.group(2)]
                continue
        lines.append(line)
    return "\n".join(lines), info


def run_pandoc(md_path: Path, out_path: Path) -> None:
    cmd = [
        "pandoc",
        str(md_path),
        "-f",
        "markdown-tex_math_dollars",
        "-t",
        "docx",
        "--reference-doc",
        str(TEMPLATE),
        "--resource-path",
        str(DRAFT),
        "-o",
        str(out_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise SystemExit("pandoc failed:\n" + res.stderr)


def read_zip(path: Path) -> dict:
    with zipfile.ZipFile(path) as z:
        return {i.filename: z.read(i.filename) for i in z.infolist()}


def write_zip(parts: dict, path: Path) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items():
            z.writestr(name, data)


# --------------------------------------------------------------------------- #
# 2. restyle the pandoc body with the template typography
# --------------------------------------------------------------------------- #
PANDOC_ONLY_STYLES = {
    "FirstParagraph",
    "BodyText",
    "Compact",
    "CaptionedFigure",
    "ImageCaption",
    "Normal",
    "Table",
    "Figure",
    "BlockText",
}

HEADING_STYLE = {"2": 1, "3": 2, "4": 3}
FIG_CAPTION_STYLE = "5"  # template "heading 4": used by its "Hình ..." captions
TBL_CAPTION_STYLE = "7"  # template "heading 6": used by its "Bảng ..." captions


def _pPr(**kw):
    """Build a w:pPr with children in schema order."""
    ppr = el("w:pPr")
    if kw.get("style"):
        sub(ppr, "w:pStyle", val=kw["style"])
    if kw.get("keep_next_flag"):
        sub(ppr, "w:keepNext")
    if kw.get("keep_next") is not None:
        sub(ppr, "w:keepNext", val=kw["keep_next"])
    if kw.get("page_break"):
        sub(ppr, "w:pageBreakBefore")
    if kw.get("num"):
        num = sub(ppr, "w:numPr")
        sub(num, "w:ilvl", val=kw["num"][0])
        sub(num, "w:numId", val=kw["num"][1])
    if kw.get("tabs"):
        tabs = sub(ppr, "w:tabs")
        for val, pos, leader in kw["tabs"]:
            attrs = {"val": val, "pos": str(pos)}
            if leader:
                attrs["leader"] = leader
            sub(tabs, "w:tab", **attrs)
    if kw.get("before") is not None or kw.get("after") is not None:
        sub(
            ppr,
            "w:spacing",
            before=kw.get("before", 0),
            after=kw.get("after", 0),
            line=kw.get("line", 276),
            lineRule="auto",
        )
    if kw.get("ind"):
        sub(ppr, "w:ind", **kw["ind"])
    if kw.get("jc"):
        sub(ppr, "w:jc", val=kw["jc"])
    return ppr


def ppr_heading1(first: bool):
    return _pPr(
        style="2",
        page_break=not first,
        before=0,
        after=240,
        line=276,
        keep_next_flag=True,
    )


def ppr_heading2():
    return _pPr(style="3", before=160, after=80, line=276, ind={"firstLine": "0"},
                keep_next_flag=True)


def ppr_heading3():
    return _pPr(style="4", before=120, after=60, line=276, ind={"firstLine": "0"},
                keep_next_flag=True)


def ppr_figure_caption():
    return _pPr(style=FIG_CAPTION_STYLE, before=40, after=200, line=276,
                ind={"firstLine": "0"}, jc="center", keep_next="0")


def ppr_table_caption():
    return _pPr(style=TBL_CAPTION_STYLE, before=80, after=200, line=276,
                ind={"firstLine": "0"}, jc="center", keep_next="0")


def ppr_image():
    return _pPr(before=120, after=0, line=276, ind={"firstLine": "0"},
                jc="center", keep_next_flag=True)


def ppr_list(item):
    return _pPr(
        num=(item.find(q("w:ilvl")).get(q("w:val")),
             item.find(q("w:numId")).get(q("w:val"))),
        before=60,
        after=60,
        line=276,
        ind={"left": "720", "hanging": "357"},
        jc="both",
    )


def replace_ppr(p, new_ppr):
    old = p.find(q("w:pPr"))
    sect = old.find(q("w:sectPr")) if old is not None else None
    if old is not None:
        p.remove(old)
    if sect is not None:
        new_ppr.append(sect)
    p.insert(0, new_ppr)


def strip_private_attrs(root):
    """Drop w14/wp14 ids: they belong to another document revision."""
    for node in root.iter():
        for attr in list(node.attrib):
            if attr.startswith("{http://schemas.microsoft.com/office/word/2010/wordml}"):
                del node.attrib[attr]


def renumber_bookmarks(elements, start=300):
    mapping = {}
    nxt = start
    for e in elements:
        for b in e.iter(q("w:bookmarkStart"), q("w:bookmarkEnd")):
            old = b.get(q("w:id"))
            if old is None:
                continue
            if old not in mapping:
                mapping[old] = str(nxt)
                nxt += 1
            b.set(q("w:id"), mapping[old])


def restyle_paragraphs(elements) -> list:
    """Apply the template paragraph formats. Returns the ordered TOC items."""
    items: list[dict] = []
    first_h1 = True
    for e in elements:
        if e.tag != q("w:p"):
            continue
        st = e.find(q("w:pPr") + "/" + q("w:pStyle"))
        style = st.get(q("w:val")) if st is not None else None

        if style in HEADING_STYLE:
            replace_ppr(e, (ppr_heading1(first_h1) if style == "2"
                            else ppr_heading2() if style == "3"
                            else ppr_heading3()))
            if style == "2":
                first_h1 = False
            items.append({"kind": "toc", "level": HEADING_STYLE[style], "node": e})
        elif style == FIG_CAPTION_STYLE:
            replace_ppr(e, ppr_figure_caption())
            items.append({"kind": "fig", "level": 0, "node": e})
        elif style == TBL_CAPTION_STYLE:
            replace_ppr(e, ppr_table_caption())
            for r in e.iter(q("w:r")):
                rpr = r.find(q("w:rPr"))
                if rpr is None:
                    rpr = el("w:rPr")
                    r.insert(0, rpr)
                for tag in ("w:sz", "w:szCs"):
                    node = rpr.find(q(tag))
                    if node is None:
                        node = sub(rpr, tag)
                    node.set(q("w:val"), "26")
            items.append({"kind": "tab", "level": 0, "node": e})
        elif style == "ImageCaption" or style == "CaptionedFigure":
            if e.findall(".//" + q("w:drawing")):
                replace_ppr(e, ppr_image())
            elif para_text(e).strip():
                replace_ppr(e, ppr_figure_caption())
                items.append({"kind": "fig", "level": 0, "node": e})
            else:
                e.getparent().remove(e)
        elif style in PANDOC_ONLY_STYLES:
            if e.findall(".//" + q("w:drawing")):
                replace_ppr(e, ppr_image())
            elif e.find(q("w:pPr") + "/" + q("w:numPr")) is not None:
                replace_ppr(e, ppr_list(e.find(q("w:pPr") + "/" + q("w:numPr"))))
            else:
                ppr = e.find(q("w:pPr"))
                if ppr is not None:
                    e.remove(ppr)
        else:
            if e.findall(".//" + q("w:drawing")):
                replace_ppr(e, ppr_image())
            elif e.find(q("w:pPr") + "/" + q("w:numPr")) is not None:
                replace_ppr(e, ppr_list(e.find(q("w:pPr") + "/" + q("w:numPr"))))
    return items


def set_cell_text_format(tc, bold_header: bool):
    text = para_text(tc)
    for p in tc.findall(q("w:p")):
        replace_ppr(
            p,
            _pPr(before=40, after=40, line=264, ind={"firstLine": "0"},
                 jc="center" if len(text) <= 28 else "left"),
        )
        for r in p.iter(q("w:r")):
            rpr = r.find(q("w:rPr"))
            if rpr is None:
                rpr = el("w:rPr")
                r.insert(0, rpr)
            for tag in ("w:sz", "w:szCs"):
                node = rpr.find(q(tag))
                if node is None:
                    node = sub(rpr, tag)
                node.set(q("w:val"), "24")
            if bold_header:
                pos = 0
                for i, child in enumerate(rpr):
                    if child.tag in (q("w:rStyle"), q("w:rFonts")):
                        pos = i + 1
                for offset, tag in enumerate(("w:b", "w:bCs")):
                    if rpr.find(q(tag)) is None:
                        rpr.insert(pos + offset, el(tag))


_font_cache: dict = {}


def text_width_twips(text: str, bold: bool = False, size_pt: int = 12) -> int:
    key = (bold, size_pt)
    if key not in _font_cache:
        _font_cache[key] = ImageFont.truetype(
            FONT_BOLD if bold else FONT_REGULAR, size_pt * 8
        )
    font = _font_cache[key]
    return int(font.getlength(text) / 8 * 20)


def column_minimums(rows, ncol: int, pad_total: int) -> list[int]:
    """Narrowest column width that keeps every word whole, with pad_total twips
    of horizontal cell padding."""
    mins = []
    for ci in range(ncol):
        widest = 0
        for ri, r in enumerate(rows):
            cells = r.findall(q("w:tc"))
            if ci >= len(cells):
                continue
            for word in para_text(cells[ci]).split():
                widest = max(widest, text_width_twips(word, bold=(ri == 0)))
        mins.append(widest + pad_total)
    return mins


# horizontal cell padding (twips, both sides together) the template uses; a wide
# table may go down this list before any word has to be broken
PADDING_STEPS = (144, 108, 72, 54, 36)
SAFETY_TWIPS = 30


def restyle_tables(elements) -> list:
    """Rebuild table properties. Returns the tables that do not fit softly."""
    tight_tables = []
    for tbl in elements:
        for t in tbl.iter(q("w:tbl")):
            grid = t.find(q("w:tblGrid"))
            cols = grid.findall(q("w:gridCol")) if grid is not None else []
            if not cols:
                continue
            ncol = len(cols)
            rows = t.findall(q("w:tr"))
            rel = [0.0] * ncol          # how much text the column holds
            for r in rows:
                cells = r.findall(q("w:tc"))
                for i, tc in enumerate(cells[:ncol]):
                    rel[i] = max(rel[i], min(len(para_text(tc)), 80))
            rel = [max(w, 4.0) for w in rel]

            pad_total = 144
            minimum = column_minimums(rows, ncol, 144 + SAFETY_TWIPS)
            for pad in PADDING_STEPS:
                candidate = column_minimums(rows, ncol, pad + SAFETY_TWIPS)
                if sum(candidate) <= TEXT_WIDTH:
                    pad_total, minimum = pad, candidate
                    break
            else:
                # cannot fit without breaking a word: keep the smallest padding,
                # shrink proportionally and report the table
                pad_total = PADDING_STEPS[-1]
                minimum = column_minimums(rows, ncol, pad_total + SAFETY_TWIPS)
                tight_tables.append(t)

            if sum(minimum) >= TEXT_WIDTH:
                widths = [int(w * TEXT_WIDTH / sum(minimum)) for w in minimum]
            else:
                extra = TEXT_WIDTH - sum(minimum)
                rel_total = sum(rel)
                widths = [minimum[i] + int(extra * rel[i] / rel_total)
                          for i in range(ncol)]

            tblpr = el("w:tblPr")
            sub(tblpr, "w:tblStyle", val="9")
            sub(tblpr, "w:tblW", w=str(sum(widths)), type="dxa")
            sub(tblpr, "w:jc", val="center")
            borders = sub(tblpr, "w:tblBorders")
            for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
                sub(borders, "w:" + side, val="single", color="000000", sz="6",
                    space="0")
            sub(tblpr, "w:tblLayout", type="fixed")
            cellmar = sub(tblpr, "w:tblCellMar")
            side_pad = pad_total // 2
            for side, w in (("top", 0), ("left", side_pad), ("bottom", 0),
                            ("right", side_pad)):
                sub(cellmar, "w:" + side, w=str(w), type="dxa")
            sub(tblpr, "w:tblLook", val="0020", firstRow="1", lastRow="0",
                firstColumn="0", lastColumn="0", noHBand="0", noVBand="1")
            old = t.find(q("w:tblPr"))
            if old is not None:
                t.remove(old)
            t.insert(0, tblpr)

            for i, gc in enumerate(cols):
                gc.set(q("w:w"), str(widths[i]))
            for ri, r in enumerate(rows):
                old_trpr = r.find(q("w:trPr"))
                trpr = el("w:trPr")
                sub(trpr, "w:cantSplit")
                if ri == 0:
                    sub(trpr, "w:tblHeader")
                if old_trpr is not None:
                    r.remove(old_trpr)
                r.insert(0, trpr)
                for ci, tc in enumerate(r.findall(q("w:tc"))):
                    set_cell_text_format(tc, bold_header=(ri == 0))
                    tcpr = tc.find(q("w:tcPr"))
                    grid_span = tcpr.find(q("w:gridSpan")) if tcpr is not None else None
                    if tcpr is not None:
                        tc.remove(tcpr)
                    tcpr = el("w:tcPr")
                    sub(tcpr, "w:tcW", w=str(widths[min(ci, ncol - 1)]), type="dxa")
                    if grid_span is not None:
                        tcpr.append(grid_span)
                    sub(tcpr, "w:vAlign", val="center")
                    tc.insert(0, tcpr)
    return tight_tables


def keep_tables_whole(elements, max_rows: int = 6) -> None:
    """For tables that fit one page, forbid a break between caption and rows."""
    def turn_keep_next(p):
        ppr = p.find(q("w:pPr"))
        if ppr is None or ppr.find(q("w:keepNext")) is not None:
            return
        st = ppr.find(q("w:pStyle"))
        ppr.insert(1 if st is not None else 0, el("w:keepNext"))

    for i, e in enumerate(elements):
        if e.tag != q("w:tbl"):
            continue
        rows = e.findall(q("w:tr"))
        if len(rows) > max_rows:
            continue
        if i > 0 and elements[i - 1].tag == q("w:p"):
            caption = elements[i - 1]
            ppr = caption.find(q("w:pPr"))
            off = ppr.find(q("w:keepNext")) if ppr is not None else None
            if off is not None:
                ppr.remove(off)
            turn_keep_next(caption)
        for r in rows[:-1]:
            for p in r.iter(q("w:p")):
                turn_keep_next(p)


def restyle_images(elements) -> None:
    max_w = MAX_IMG_W_TW * EMU_PER_TWIP
    max_h = MAX_IMG_H_TW * EMU_PER_TWIP
    for e in elements:
        for inline in e.iter(q("wp:inline"), q("wp:anchor")):
            extent = inline.find(q("wp:extent"))
            if extent is None:
                continue
            cx, cy = int(extent.get("cx")), int(extent.get("cy"))
            scale = min(1.0, max_w / cx, max_h / cy)
            new_cx, new_cy = int(cx * scale), int(cy * scale)
            extent.set("cx", str(new_cx))
            extent.set("cy", str(new_cy))
            for ext in inline.iter(q("a:ext")):
                if ext.get("cx") and ext.get("cy"):
                    ext.set("cx", str(new_cx))
                    ext.set("cy", str(new_cy))


# --------------------------------------------------------------------------- #
# 3. splice into the template, regenerate the three Word fields
# --------------------------------------------------------------------------- #
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
NSMAP = {"": REL_NS} if False else None


def replace_text_nodes(root, mapping):
    for t in root.iter(q("w:t")):
        if not t.text:
            continue
        new = t.text
        for a, b in mapping.items():
            new = new.replace(a, b)
        if new != t.text:
            t.text = new


def set_para_text(p, text):
    runs = p.findall(q("w:r"))
    if not runs:
        run = sub(p, "w:r")
        t = sub(run, "w:t")
        t.text = text
    else:
        first = runs[0]
        for run in runs[1:]:
            p.remove(run)
        t = first.find(q("w:t"))
        if t is None:
            t = sub(first, "w:t")
        t.text = text
    t.set("{%s}space" % XML_NS, "preserve")


def split_title(title, max_len=52):
    words = title.split()
    line1 = []
    for w in words:
        if line1 and len(" ".join(line1 + [w])) > max_len:
            break
        line1.append(w)
    return " ".join(line1), " ".join(words[len(line1):])


def substitute_front(keep, info):
    """Put the draft title / student / supervisor on the Vietnamese pages."""
    mapping = {
        "Phạm Hoàng Trí": info["student"],
        ": 22AD050": ": " + info["student_id"],
        ": ThS. Nguyễn Thanh Cẩm": ": " + info["supervisor"],
    }
    for e in keep:
        replace_text_nodes(e, mapping)
    line1, line2 = split_title(info["title"])
    for e in keep:
        if e.tag != q("w:p"):
            continue
        txt = para_text(e).strip()
        if txt.startswith("XÂY DỰNG HỆ THỐNG TỰ ĐỘNG"):
            set_para_text(e, line1)
        elif txt.startswith("BÌNH LUẬN TIÊU CỰC"):
            set_para_text(e, line2)


def _run_fld(char: str):
    r = el("w:r")
    sub(r, "w:fldChar", fldCharType=char)
    return r


def _run_instr(text: str):
    r = el("w:r")
    t = sub(r, "w:instrText")
    t.set("{%s}space" % XML_NS, "preserve")
    t.text = text
    return r


def _run_text(text: str):
    r = el("w:r")
    t = sub(r, "w:t")
    t.set("{%s}space" % XML_NS, "preserve")
    t.text = text
    return r


def split_entry_text(text: str, page: int) -> tuple[str, str]:
    """Word wraps a long TOC/LoF/LoT entry; LibreOffice would let it run past the
    right tab stop instead, so long entries are broken at a word boundary here."""
    number_width = text_width_twips(str(page), size_pt=13) + 400
    available = TEXT_WIDTH - 283 - number_width
    if text_width_twips(text, size_pt=13) <= available:
        return text, ""
    words = text.split()
    head: list[str] = []
    for word in words:
        trial = " ".join(head + [word])
        if text_width_twips(trial, size_pt=13) > available and head:
            break
        head.append(word)
    return " ".join(head), " ".join(words[len(head):])


def entry_paragraph(style_id, text, name, page, open_field=None):
    p = el("w:p")
    p.append(_pPr(style=style_id, tabs=[("right", TEXT_WIDTH, "dot")]))
    if open_field:
        p.extend([_run_fld("begin"), _run_instr(open_field), _run_fld("separate")])
    head, tail = split_entry_text(text, page)
    p.extend([
        _run_fld("begin"),
        _run_instr(" HYPERLINK \\l %s " % name),
        _run_fld("separate"),
        _run_text(head),
    ])
    if tail:
        r = el("w:r")
        sub(r, "w:br")
        t = sub(r, "w:t")
        t.set("{%s}space" % XML_NS, "preserve")
        t.text = tail
        p.append(r)
    tab = el("w:r")
    sub(tab, "w:tab")
    p.append(tab)
    p.extend([
        _run_fld("begin"),
        _run_instr(" PAGEREF %s \\h " % name),
        _run_fld("separate"),
        _run_text(str(page)),
        _run_fld("end"),
        _run_fld("end"),
    ])
    return p


def field_closing_paragraph():
    p = el("w:p")
    p.append(_pPr(before=100, after=100, line=276, ind={"firstLine": "0"},
                  jc="left"))
    p.append(_run_fld("end"))
    return p


FIELD_SPECS = {
    "toc": (' TOC \\o "1-3" \\h \\z \\u ', "CONTENTS", {1: "15", 2: "16", 3: "17"}),
    "fig": (' TOC \\h \\z \\t "Heading 4,1" ', "LIST OF FIGURES", {0: "15"}),
    "tab": (' TOC \\h \\z \\t "Heading 6,1" ', "LIST OF TABLES", {0: "15"}),
}


def insert_fields(body, items, page_numbers):
    for kind, (instr, heading_text, style_map) in FIELD_SPECS.items():
        sel = [it for it in items if it["kind"] == kind]
        heading = None
        for p in body.findall(q("w:p")):
            st = p.find(q("w:pPr") + "/" + q("w:pStyle"))
            if st is not None and st.get(q("w:val")) == "2" \
                    and norm(para_text(p)) == heading_text.lower():
                heading = p
                break
        if heading is None:
            raise SystemExit("heading not found: " + heading_text)
        idx = list(body).index(heading)
        new_nodes = []
        for i, it in enumerate(sel):
            new_nodes.append(entry_paragraph(
                style_map[it["level"]],
                para_text(it["node"]).strip(),
                it["bookmark_name"],
                page_numbers.get(it["bookmark_name"], 0) or 0,
                open_field=instr if i == 0 else None,
            ))
        new_nodes.append(field_closing_paragraph())
        for offset, node in enumerate(new_nodes):
            body.insert(idx + 1 + offset, node)


def _hf_run(text=None, tab=False, field=None):
    r = el("w:r")
    rpr = sub(r, "w:rPr")
    sub(rpr, "w:color", val="000000")
    sub(rpr, "w:sz", val="24")
    sub(rpr, "w:szCs", val="24")
    if tab:
        sub(r, "w:tab")
    elif field:
        sub(r, "w:fldChar", fldCharType=field)
    elif text is not None:
        t = sub(r, "w:t")
        t.set("{%s}space" % XML_NS, "preserve")
        t.text = text
    return r


def _hf_instr(text):
    r = el("w:r")
    rpr = sub(r, "w:rPr")
    sub(rpr, "w:color", val="000000")
    sub(rpr, "w:sz", val="24")
    sub(rpr, "w:szCs", val="24")
    t = sub(r, "w:instrText")
    t.set("{%s}space" % XML_NS, "preserve")
    t.text = text
    return r


def rebuild_header_footer(parts, info):
    """Header and footers: text on the left, page number hard against the right
    edge of the text area (right tab stop), like the template intended."""
    def frame(root, border_side, before, after):
        for child in list(root):
            root.remove(child)
        p = el("w:p")
        ppr = el("w:pPr")
        pbdr = sub(ppr, "w:pBdr")
        sub(pbdr, "w:" + border_side, val="single", color="823B0B", sz="24",
            space="1")
        tabs = sub(ppr, "w:tabs")
        sub(tabs, "w:tab", val="right", pos=str(TEXT_WIDTH))
        sub(ppr, "w:spacing", before=str(before), after=str(after), line="240",
            lineRule="auto")
        sub(ppr, "w:ind", firstLine="0")
        rpr = sub(ppr, "w:rPr")
        sub(rpr, "w:color", val="000000")
        sub(rpr, "w:sz", val="24")
        sub(rpr, "w:szCs", val="24")
        p.append(ppr)
        root.append(p)
        return p

    header = etree.fromstring(parts["word/header1.xml"])
    p = frame(header, "bottom", 0, 240)
    p.append(_hf_run("Khóa luận tốt nghiệp"))
    p.append(_hf_run(tab=True))
    p.append(_hf_run("GVHD: " + info["supervisor"]))
    parts["word/header1.xml"] = etree.tostring(
        header, xml_declaration=True, encoding="UTF-8", standalone=True
    )

    footer_text = "SVTH: %s - Lớp: %s" % (info["student"], info["class"])
    for name in ("word/footer1.xml", "word/footer2.xml"):
        footer = etree.fromstring(parts[name])
        p = frame(footer, "top", 240, 0)
        p.append(_hf_run(footer_text))
        p.append(_hf_run(tab=True))
        p.append(_hf_run(field="begin"))
        p.append(_hf_instr(" PAGE "))
        p.append(_hf_run(field="separate"))
        p.append(_hf_run("1"))
        p.append(_hf_run(field="end"))
        parts[name] = etree.tostring(
            footer, xml_declaration=True, encoding="UTF-8", standalone=True
        )


def merge_rels(parts, src_parts):
    """Copy pandoc's relationships (images, hyperlinks) into the template."""
    tpl_rels = etree.fromstring(parts["word/_rels/document.xml.rels"])
    src_rels = etree.fromstring(src_parts["word/_rels/document.xml.rels"])
    used = [int(m.group(1)) for r in tpl_rels
            for m in [re.match(r"rId(\d+)$", r.get("Id"))] if m]
    nxt = max(used) + 1 if used else 1
    mapping = {}
    copied = {}
    for rel in src_rels:
        old_id = rel.get("Id")
        rtype = rel.get("Type", "")
        external = rel.get("TargetMode") == "External"
        # only images and external links come from the pandoc document; styles,
        # numbering, settings and theme are the template's (numbering is
        # replaced explicitly below)
        if not external and not rtype.endswith("/image"):
            continue
        new_id = "rId%d" % nxt
        nxt += 1
        mapping[old_id] = new_id
        target = rel.get("Target")
        new_target = target
        if not external:
            src_path = "word/" + target.lstrip("/")
            if src_path in src_parts:
                if src_path not in copied:
                    name = "pod_" + Path(target).name
                    parts["word/media/" + name] = src_parts[src_path]
                    copied[src_path] = "media/" + name
                new_target = copied[src_path]
        node = etree.SubElement(tpl_rels, "{%s}Relationship" % REL_NS)
        node.set("Id", new_id)
        node.set("Type", rtype)
        node.set("Target", new_target)
        if external:
            node.set("TargetMode", "External")
    parts["word/_rels/document.xml.rels"] = etree.tostring(
        tpl_rels, xml_declaration=True, encoding="UTF-8", standalone=True
    )
    return mapping


def rewrite_rel_ids(root, mapping):
    for node in root.iter():
        for attr in list(node.attrib):
            name = etree.QName(attr).localname
            if name in ("embed", "id", "link") and node.attrib[attr] in mapping:
                node.set(attr, mapping[node.attrib[attr]])


def prune_media(parts):
    """Drop images whose relationship is no longer referenced by any part."""
    rels_name = "word/_rels/document.xml.rels"
    rels = etree.fromstring(parts[rels_name])
    used = set()
    for name, data in parts.items():
        if name.startswith("word/") and name.endswith(".xml") and "_rels" not in name:
            used |= set(re.findall(rb'r:(?:embed|id|link)="([^"]+)"', data))
    used = {u.decode() for u in used}
    for rel in list(rels):
        if rel.get("Type", "").endswith("/image") and rel.get("Id") not in used:
            rels.remove(rel)
    parts[rels_name] = etree.tostring(
        rels, xml_declaration=True, encoding="UTF-8", standalone=True
    )
    targets = set()
    for name, data in parts.items():
        if name.endswith(".rels"):
            for m in re.finditer(rb'Target="([^"]*media/[^"]+)"', data):
                targets.add(Path(m.group(1).decode()).name)
    for name in list(parts):
        if name.startswith("word/media/") and Path(name).name not in targets:
            del parts[name]


def ensure_content_types(parts, src_parts):
    ct = etree.fromstring(parts["[Content_Types].xml"])
    have = {d.get("Extension").lower() for d in ct.findall("{%s}Default" % CT_NS)}
    for d in src_parts["[Content_Types].xml"].decode("utf8").split("<Default")[1:]:
        ext = re.search(r'Extension="([^"]+)"', d)
        ctype = re.search(r'ContentType="([^"]+)"', d)
        if ext and ctype and ext.group(1).lower() not in have:
            node = etree.SubElement(ct, "{%s}Default" % CT_NS)
            node.set("Extension", ext.group(1))
            node.set("ContentType", ctype.group(1))
            have.add(ext.group(1).lower())
    parts["[Content_Types].xml"] = etree.tostring(
        ct, xml_declaration=True, encoding="UTF-8", standalone=True
    )


def break_paragraph(sectpr):
    p = el("w:p")
    ppr = _pPr(before=0, line=276, ind={"firstLine": "0"})
    ppr.append(sectpr)
    p.append(ppr)
    return p


def assemble(info, page_numbers: dict):
    """Return the full package parts for the final document."""
    tpl_parts = read_zip(TEMPLATE)
    src_parts = read_zip(BUILD / "body.docx")

    tpl_doc = etree.fromstring(tpl_parts["word/document.xml"])
    body = tpl_doc.find(q("w:body"))
    children = list(body)

    # template front matter to keep: everything before its own "LỜI CẢM ƠN"
    # heading (minus the page-break paragraph pandoc put in front of it)
    first_h1 = None
    for i, e in enumerate(children):
        if e.tag != q("w:p"):
            continue
        st = e.find(q("w:pPr") + "/" + q("w:pStyle"))
        if st is not None and st.get(q("w:val")) == "2":
            first_h1 = i
            break
    if first_h1 is None:
        raise SystemExit("template front matter not recognised")
    keep = [deepcopy(e) for e in children[: first_h1 - 1]]
    substitute_front(keep, info)

    sect_prs = [
        e.find(q("w:pPr") + "/" + q("w:sectPr"))
        for e in children
        if e.tag == q("w:p") and e.find(q("w:pPr") + "/" + q("w:sectPr")) is not None
    ]
    front_sectpr = deepcopy(sect_prs[1])  # section 2: header1 + footer1
    final_sectpr = deepcopy(children[-1])

    src_doc = etree.fromstring(src_parts["word/document.xml"])
    src_body = src_doc.find(q("w:body"))
    src_elements = [e for e in src_body if e.tag != q("w:sectPr")]
    for e in src_elements:
        strip_private_attrs(e)
    renumber_bookmarks(src_elements)

    items = restyle_paragraphs(src_elements)
    tight_tables = restyle_tables(src_elements)
    keep_tables_whole(src_elements)
    restyle_images(src_elements)

    # one bookmark per heading/caption so the TOC fields can jump to them
    bm_id = 1000
    for i, it in enumerate(items):
        name = "_Toc%d" % (20000 + i)
        node = it["node"]
        it["bookmark_name"] = name
        start = el("w:bookmarkStart", id=str(bm_id), name=name)
        end = el("w:bookmarkEnd", id=str(bm_id))
        bm_id += 1
        ppr = node.find(q("w:pPr"))
        pos = 1 if ppr is not None else 0
        node.insert(pos, start)
        node.append(end)

    # compose body: kept Vietnamese pages + generated content + template sections
    for e in list(body):
        body.remove(e)
    for e in keep:
        body.append(e)
    brk = break_paragraph(front_sectpr)

    chapter1 = False
    for e in src_elements:
        if not chapter1 and e.tag == q("w:p"):
            st = e.find(q("w:pPr") + "/" + q("w:pStyle"))
            if st is not None and st.get(q("w:val")) == "2" \
                    and norm(para_text(e)).startswith("chapter 1"):
                body.append(brk)  # section break: front matter -> body (page 1)
                chapter1 = True
        body.append(e)
    if not chapter1:
        raise SystemExit("chapter 1 heading not found")
    body.append(final_sectpr)

    rel_map = merge_rels(tpl_parts, src_parts)
    for e in src_elements:
        rewrite_rel_ids(e, rel_map)

    insert_fields(body, items, page_numbers)

    # one continuous page numbering: drop every "restart at 1" instruction
    for sect in tpl_doc.iter(q("w:sectPr")):
        num = sect.find(q("w:pgNumType"))
        if num is not None:
            sect.remove(num)

    tpl_parts["word/document.xml"] = etree.tostring(
        tpl_doc, xml_declaration=True, encoding="UTF-8", standalone=True
    )
    tpl_parts["word/numbering.xml"] = src_parts["word/numbering.xml"]
    ensure_content_types(tpl_parts, src_parts)
    prune_media(tpl_parts)
    rebuild_header_footer(tpl_parts, info)

    return tpl_parts, items, tight_tables
    return tpl_parts, items


# --------------------------------------------------------------------------- #
# 4. render with LibreOffice, read the real page numbers back
# --------------------------------------------------------------------------- #
def convert_pdf(docx_path: Path, outdir: Path) -> Path:
    outdir.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        ["soffice", "--headless", "--norestore", "--convert-to", "pdf",
         str(docx_path), "--outdir", str(outdir)],
        capture_output=True, text=True, timeout=900,
    )
    pdf = outdir / (docx_path.stem + ".pdf")
    if res.returncode != 0 or not pdf.exists():
        raise SystemExit("libreoffice failed:\n" + res.stderr)
    return pdf


def page_lines(fitz_doc):
    pages = []
    for page in fitz_doc:
        lines = [norm(l) for l in page.get_text().splitlines() if l.strip()]
        pages.append(lines)
    return pages


def displayed_number(lines) -> int | None:
    """Page number printed in the footer of this page (None on the title pages)."""
    tail = lines[-4:]
    for line in reversed(tail):
        if re.fullmatch(r"\d+", line):
            return int(line)
    for line in reversed(tail):
        if "svth" in line:
            m = re.search(r"(\d+)\s*$", line)
            if m:
                return int(m.group(1))
    return None


def _titles_match(item: str, got: str) -> bool:
    if item == got:
        return True
    if min(len(item), len(got)) < 15:
        return False
    return item.startswith(got) or got.startswith(item)


def map_item_pages(items, fitz_doc) -> tuple[dict, int]:
    """Read the displayed page number of every heading/caption from the PDF.

    The PDF outline (built by LibreOffice from the heading styles) lists the
    headings and captions in document order, so it can be matched against the
    items one by one; the printed page number comes from the page footer.
    """
    lines_by_page = page_lines(fitz_doc)
    disp = [displayed_number(l) for l in lines_by_page]
    outline = [(norm(title), page) for _lvl, title, page in fitz_doc.get_toc(simple=True)]

    pages: dict[str, int | None] = {}
    physical: dict[str, int | None] = {}
    oi = 0
    for it in items:
        text = norm(para_text(it["node"]))
        found = None
        k = oi
        while k < len(outline):
            if _titles_match(text, outline[k][0]):
                found = k
                break
            k += 1
        if found is not None:
            oi = found + 1
            pages[it["bookmark_name"]] = disp[outline[found][1] - 1]
            physical[it["bookmark_name"]] = outline[found][1]
            continue
        # fallback: exact line search in the pages after the previous hit
        page_guess = outline[oi - 1][1] - 1 if oi else 0
        hit = None
        for pi in range(page_guess, len(lines_by_page)):
            if any(l == text for l in lines_by_page[pi]):
                hit = pi
                break
        pages[it["bookmark_name"]] = disp[hit] if hit is not None else None
        physical[it["bookmark_name"]] = (hit + 1) if hit is not None else None
    return pages, physical, fitz_doc.page_count


# --------------------------------------------------------------------------- #
# 5. verification
# --------------------------------------------------------------------------- #
def part_pages(items, physical, page_count) -> list:
    """Pages per top-level part, from the printed page of each level-1 heading."""
    h1 = [it for it in items if it["kind"] == "toc" and it["level"] == 1]
    parts = []
    first = physical.get(h1[0]["bookmark_name"]) if h1 else None
    if first:
        parts.append({"part": "Title pages + supervisor comments (front pages)",
                      "from": 1, "to": first - 1, "pages": first - 1})
    for i, it in enumerate(h1):
        start = physical.get(it["bookmark_name"])
        if start is None:
            continue
        if i + 1 < len(h1):
            nxt = physical.get(h1[i + 1]["bookmark_name"])
            end = (nxt - 1) if nxt else page_count
        else:
            end = page_count
        parts.append({"part": para_text(it["node"]).strip(),
                      "from": start, "to": end, "pages": end - start + 1})
    return parts


def verify(docx_path: Path, pdf_path: Path, items, pages: dict) -> dict:
    import fitz

    report: dict = {"file": docx_path.name}
    doc = etree.fromstring(read_zip(docx_path)["word/document.xml"])
    styles = read_zip(docx_path)["word/styles.xml"].decode("utf8")
    defined = set(re.findall(r'w:styleId="([^"]+)"', styles))
    used = {e.get(q("w:val")) for e in doc.iter(q("w:pStyle"))}
    report["undefined_styles"] = sorted(used - defined)
    report["paragraph_styles_used"] = sorted(used)
    report["tables"] = len(list(doc.iter(q("w:tbl"))))
    report["drawings"] = len(list(doc.iter(q("w:drawing"))))
    report["headings"] = {
        lvl: sum(1 for it in items if it["kind"] == "toc" and it["level"] == lvl)
        for lvl in (1, 2, 3)
    }
    report["figure_captions"] = sum(1 for it in items if it["kind"] == "fig")
    report["table_captions"] = sum(1 for it in items if it["kind"] == "tab")
    report["media_files"] = len([n for n in read_zip(docx_path) if n.startswith("word/media/")])
    report["missing_page_numbers"] = sorted(
        it["bookmark_name"] for it in items if not pages.get(it["bookmark_name"])
    )

    fitz_doc = fitz.open(pdf_path)
    report["pages"] = fitz_doc.page_count
    left_limit = 1701 / 20.0
    right_margin = 1134 / 20.0
    overflow = []
    for pno, page in enumerate(fitz_doc, start=1):
        right_limit = page.rect.width - right_margin
        raw = page.get_text("rawdict")
        for block in raw["blocks"]:
            if block.get("type") != 0:
                continue
            for line in block["lines"]:
                for span in line["spans"]:
                    chars = [c for c in span["chars"] if c["c"].strip()]
                    if not chars:
                        continue
                    x0 = min(c["bbox"][0] for c in chars)
                    x1 = max(c["bbox"][2] for c in chars)
                    if x1 > right_limit + 1.0 or x0 < left_limit - 1.0:
                        overflow.append({"page": pno, "kind": "text",
                                         "x0": round(x0, 1), "x1": round(x1, 1),
                                         "text": "".join(c["c"] for c in chars)[:60]})
        for info in page.get_image_info():
            x0, _, x1, _ = info["bbox"]
            if x1 > right_limit + 1.0 or x0 < left_limit - 1.0:
                overflow.append({"page": pno, "kind": "image",
                                 "x0": round(x0, 1), "x1": round(x1, 1)})
    report["overflow"] = overflow[:25]

    # page geometry, continuous numbering, page number position
    report["page_sizes"] = sorted({(round(p.rect.width, 1), round(p.rect.height, 1))
                                   for p in fitz_doc})
    numbering = []
    for pno, page in enumerate(fitz_doc, start=1):
        if pno <= 2:          # the two title pages carry no footer
            continue
        words = [w for w in page.get_text("words") if w[4].strip()]
        bottom = [w for w in words if w[3] > page.rect.height - 90]
        digits = [w for w in bottom if w[4].strip().isdigit()]
        if not digits:
            numbering.append({"page": pno, "problem": "no page number"})
            continue
        num = int(digits[-1][4])
        edge = page.rect.width - right_margin
        if num != pno:
            numbering.append({"page": pno, "problem": "printed %d" % num})
        if abs(digits[-1][2] - edge) > 4:
            numbering.append({"page": pno, "problem": "number not at right edge",
                              "x1": round(digits[-1][2], 1),
                              "edge": round(edge, 1)})
    report["page_number_issues"] = numbering[:20]

    # typography inventory: effective font size of every run (pt)
    style_sz = {}
    for m in re.finditer(r'<w:style [^>]*w:styleId="([^"]+)"[^>]*>(.*?)</w:style>',
                         styles, re.S):
        mm = re.search(r'<w:sz w:val="(\d+)"', m.group(2))
        style_sz[m.group(1)] = int(mm.group(1)) / 2 if mm else None
    normal_sz = style_sz.get("1") or 13.0

    def size_of(p):
        st = p.find(q("w:pPr") + "/" + q("w:pStyle"))
        base = style_sz.get(st.get(q("w:val"))) if st is not None else None
        return base if base is not None else normal_sz

    def inventory(pnodes):
        counter = collections.Counter()
        for p in pnodes:
            base = size_of(p)
            for r in p.iter(q("w:r")):
                if not "".join(t.text or "" for t in r.iter(q("w:t"))).strip():
                    continue
                rpr = r.find(q("w:rPr"))
                sz = rpr.find(q("w:sz")) if rpr is not None else None
                counter[float(sz.get(q("w:val"))) / 2 if sz is not None else base] += 1
        return {str(k): v for k, v in sorted(counter.items())}

    def style_vals(p):
        st = p.find(q("w:pPr") + "/" + q("w:pStyle"))
        return st.get(q("w:val")) if st is not None else None

    def in_table_cell(p):
        node = p.getparent()
        while node is not None:
            if node.tag == q("w:tc"):
                return True
            node = node.getparent()
        return False

    cell_paragraphs = [p for p in doc.iter(q("w:p")) if in_table_cell(p)]
    paragraphs = [p for p in doc.iter(q("w:p")) if not in_table_cell(p)]
    report["font_sizes_pt"] = {
        "body": inventory([p for p in paragraphs if style_vals(p) is None]),
        "headings": inventory([p for p in paragraphs if style_vals(p) in ("2", "3", "4")]),
        "captions": inventory([p for p in paragraphs if style_vals(p) in ("5", "7")]),
        "table_cells": inventory(cell_paragraphs),
    }
    default_fonts = re.search(r"<w:docDefaults>.*?</w:docDefaults>", styles, re.S)
    report["default_font"] = sorted(set(re.findall(r'w:ascii="([^"]+)"',
                                                   default_fonts.group(0) if default_fonts else "")))
    report["pdf_fonts"] = sorted({f[3] for p in fitz_doc for f in p.get_fonts()})

    # every word of the document should survive the layout intact (a column that
    # is too narrow breaks words without a hyphen)
    def words_of(text):
        """Words that must survive the layout intact (URLs may wrap anywhere)."""
        out = set()
        for raw in text.split():
            if "://" in raw or "/" in raw:
                continue
            clean = raw.strip(".,;:()[]\u201c\u201d\u2018\u2019\"'").replace("-", "")
            if len(clean) >= 5:
                out.add(clean.lower())
        return out

    pdf_words = set()
    for page in fitz_doc:
        tokens = [w[4] for w in page.get_text("words")]
        for tok in tokens:
            pdf_words |= words_of(tok)
        for a, b in zip(tokens, tokens[1:]):
            if a.endswith("-"):
                pdf_words |= words_of(a[:-1] + b)
    doc_words = words_of(" ".join(t.text or "" for t in doc.iter(q("w:t"))))
    report["broken_words"] = sorted(w for w in doc_words if w not in pdf_words)[:25]
    report["overflow_count"] = len(overflow)
    return report


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def main() -> int:
    BUILD.mkdir(exist_ok=True)
    md, info = prepare_markdown()
    (BUILD / "body.md").write_text(md, encoding="utf-8")
    run_pandoc(BUILD / "body.md", BUILD / "body.docx")

    pages: dict = {}
    for attempt in (1, 2):
        parts, items, tight = assemble(info, pages)
        target = BUILD / "pass1.docx" if attempt == 1 else OUT
        write_zip(parts, target)
        pdf = convert_pdf(target, BUILD if attempt == 1 else BUILD / "final")
        fitz_doc = __import__("fitz").open(pdf)
        new_pages, physical, page_count = map_item_pages(items, fitz_doc)
        missing = [k for k, v in new_pages.items() if not v]
        if attempt == 1:
            pages = {k: (v or 0) for k, v in new_pages.items()}
            print("pass 1: %d pages, %d items, %d without page number"
                  % (page_count, len(items), len(missing)))
            continue
        report = verify(target, pdf, items, new_pages)
        report["parts"] = part_pages(items, physical, page_count)
        report["tight_tables"] = len(tight)
        report["page_numbers_stable"] = not missing
        report["info"] = info
        (BUILD / "build_report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
