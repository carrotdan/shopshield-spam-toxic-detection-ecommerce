# Thesis DOCX build — decisions log (demo build)

Scope: rehearsal build that turns the markdown drafts in `final_reports/draft/` into a
DOCX with the structure/typography of `Khoa_luan_tot_nghiep_Pham_Hoang_Tri.docx`.
Output: `final_reports/Khoa_luan_tot_nghiep_ShopShield_AI_demo.docx`
(inputs are incomplete, so this is a *demo*; the same script rebuilds the real report).

Run: `python3 final_reports/build_thesis.py` (needs `pandoc`, `soffice`, `python-docx`,
`lxml`, `Pillow`, `PyMuPDF`). Work files go to `final_reports/.build/`, the JSON build
report to `final_reports/.build/build_report.json`.

## Method: template surgery, not pandoc output

1. `draft/00..06` → one markdown file (English front matter + chapters 1–6).
2. `pandoc --reference-doc=<template>` → `.build/body.docx`.
3. The generated body is re-styled to the template's own styles, tables, captions and
   images, then spliced into the template package after the two title pages and the
   supervisor-comment page. The template's `styles.xml`, `settings.xml` and three `sectPr`
   blocks are untouched; header and footers are rebuilt (see D16).
4. The three Word fields (contents, list of figures, list of tables) are regenerated with
   bookmarks and `PAGEREF` caches.
5. The package is rendered with LibreOffice, the printed page numbers are read back from
   the PDF footers, and the document is rebuilt once with those numbers (two passes).
6. A verification pass measures page size, margins, page numbering, fonts, broken words and
   writes `build_report.json`.

Why not just `pandoc --reference-doc`: it drops the title pages, the header/footer
references and the section structure, adds its own styles (`FirstParagraph`, `Compact`,
`Table`, `ImageCaption`, …) and emits borderless tables.

## What comes from where

| Item in the template | In the demo build |
|---|---|
| Title page 1 + title page 2 (Vietnamese, 2 pages) | kept as is; title, student, student ID, class, supervisor replaced with the draft values |
| Blank page 3 | kept (it is in the template too: both title pages are in section 1) |
| NHẬN XÉT CỦA GIẢNG VIÊN + dotted writing area | kept as is, supervisor name replaced |
| LỜI CẢM ƠN | replaced by English `ACKNOWLEDGEMENTS` (draft) |
| MỤC LỤC | replaced by `CONTENTS` field (template's `TOC \o "1-3" \h \z \u`) |
| DANH MỤC TỪ VIẾT TẮT | replaced by `LIST OF ABBREVIATIONS` (draft table, no caption) |
| DANH MỤC HÌNH ẢNH / DANH MỤC BẢNG | replaced by `LIST OF FIGURES` (`TOC \t "Heading 4,1"`) and `LIST OF TABLES` (`TOC \t "Heading 6,1"`) |
| TÓM TẮT / ABSTRACT | `EXECUTIVE SUMMARY` + `ABSTRACT` headings with an italic “TO BE ADDED” note (the draft has neither yet) |
| CHƯƠNG 1..5, TÀI LIỆU THAM KHẢO | replaced by draft chapters 1–5 and `References` |
| Appendices | not in the template, not in the draft |

## Decisions

- **D1** Title pages, supervisor page, `styles.xml`, section structure come from the
  template; only text values are substituted. Vietnamese stays Vietnamese there (user
  decision: pages the draft does not have yet keep the template's version).
- **D2** Everything else is English (guideline: report in English): headings, captions
  (`Figure 3.1.`, `Table 1.1.`), lists, contents.
- **D3** Front-matter order follows the template: Acknowledgements → Contents → Abbreviations
  → Figures → Tables → Executive Summary → Abstract.
- **D4** Headings keep their numbers in the text (`1.1.`, `1.1.1.`), exactly like the
  template; no automatic numbering.
- **D5** Caption styles are the template's: figure captions “heading 4” (styleId 5, italic
  13 pt), table captions “heading 6” (styleId 7) with **13 pt runs** (the style itself is
  12 pt; the template overrides the run size to 13 pt — the script now does the same).
  These are the styles the template's own LoF/LoT fields collect.
- **D6** The draft writes the real caption twice: as markdown alt text and as an italic
  `*Figure 3.1. …*` / `*Table 1.1. …*` line under the object. The italic line wins
  (converted to `custom-style="heading 4"/"heading 6"` before pandoc) and the alt text is
  dropped, so each figure has exactly one caption (this removed the duplicated captions).
- **D7** Table typography = the template's: `tblStyle 9`, single 6-pt borders, centred table,
  **all cell text 12 pt** (the template's own cell size; the script now forces `sz 24` on
  every run inside a cell, including hyperlink runs which previously kept 13 pt), 40-twip
  cell line spacing, header row bold and repeated across page breaks, rows `cantSplit`.
- **D8** Column widths come from measured text widths (Liberation Serif = Times New Roman
  metrics); a column is never narrower than its widest word plus padding.
- **D9** **No landscape pages.** Every page is A4 portrait. Tables that need more room get
  less cell padding instead of a smaller font: the padding is chosen from (144, 108, 72,
  54, 36) twips per column — the widest table of this draft (9 columns, Table 3.13) uses
  54 twips. If even the smallest padding cannot hold a table, the widths are scaled
  proportionally and the table is listed in `build_report.json → tight_tables` (0 in this
  build). Font size is never reduced.
- **D10** Figures: PNG only, scaled to ≤ 15.5 cm × ≤ 20 cm, centred, `keepNext` so the
  caption follows the image.
- **D11** Glyphs missing in Times New Roman are transliterated: `→` → `->`, `←` → `<-`,
  `⇔`/`⇒` → `=>`, superscripts `⁻⁵` → `-5`, `✓/✗` → `yes/no`. `$…$` math is disabled in
  pandoc (the `$` in the drafts are currency).
- **D12** Pandoc-only paragraph styles (`FirstParagraph`, `BodyText`, `Compact`,
  `CaptionedFigure`, `ImageCaption`, `BlockText`) are remapped to the template's Normal,
  heading, caption, image and list formatting; only styleIds that exist in the template
  remain (2, 3, 4, 5, 7, 15, 16, 17).
- **D13** List formatting = the template's (`numPr`, 60-twip spacing, 720/357 indent,
  justified). `word/numbering.xml` is pandoc's because the body holds the lists; the kept
  front matter uses no numbering.
- **D14** Package hygiene: pandoc's relationships are merged with fresh `rId`s (only images
  and external links); images nothing references are pruned (17 media files).
- **D15** **One continuous page numbering** from the first page to the last (`1 … 99`): every
  `w:pgNumType start="1"` of the template is removed. The two title pages carry no footer
  (section 1 defines none) but they still count, so the blank page 3 prints “3”. This was
  also the bug that made the last page show “14”: with the old landscape sections, the
  final section restarted the numbering.
- **D16** Header and footers are rebuilt from scratch on the template's frames: the text
  sits on the left, the page number is a real `PAGE` field behind a **right tab stop at
  9071 twips** (the right edge of the text area), instead of the template's literal spaces
  that left the number floating in the middle of the line.
- **D17** Contents / LoF / LoT are real Word fields with cached entries (bookmarks
  `_Toc2xxxx`, `HYPERLINK \l` + `PAGEREF`). Long entries are broken at a word boundary
  before the leader, because LibreOffice (unlike Word) lets a long entry run past the right
  tab stop instead of wrapping. Cached page numbers come from an actual render.
- **D18** Tables with up to 6 rows are kept on one page together with their caption
  (`keepNext` on the caption and on all rows but the last); larger tables may break, with
  the header row repeated. This cost ~2 pages but removed the “4-row table split 2+2”
  case.
- **D19** Draft `[TO BE ADDED: …]` notes are kept visible on purpose in the demo.

## Verification of this build (`build_report.json`)

- 99 pages, **one page size only: 595.3 × 841.9 pt (A4 portrait)**.
- Page numbering: 97 checks (pages 3–99), **0 issues** — printed number == physical page,
  and the number ends within 4 pt of the right text edge (measured 538.7 vs 538.6).
- 0 text spans or images outside the margins; 0 words broken mid-word.
- 179 TOC/LOF/LOT entries, 0 missing page numbers, 0 cached numbers that differ from the
  rendered page.
- 40 tables, 18 drawings, 17 media files, 0 undefined paragraph styles.
- Font inventory (effective size of every run):
  body 13 pt (732 runs) · headings 13 pt (99) and 14 pt (25, template's heading-2 style) ·
  captions 13 pt (55) · table cells 12 pt (1074) · default font Times New Roman.
  The PDF uses Liberation Serif because LibreOffice substitutes it for Times New Roman
  (identical metrics); the file itself specifies Times New Roman.
- Pages per part: see `parts` in the report — front pages 1–3, Acknowledgements 4–5,
  Contents 6–10, Abbreviations 11, List of Figures 12–13, List of Tables 14–15,
  Executive Summary 16, Abstract 17, Chapter 1 18–23, Chapter 2 24–39, Chapter 3 40–77,
  Chapter 4 78–90, Chapter 5 91–95, References 96–99.

## Known limitations / to settle before the real build

1. The Vietnamese title page shows the English draft title. Decide the Vietnamese title.
2. `EXECUTIVE SUMMARY` and `ABSTRACT` are placeholders; there is no appendices page in the
   template either.
3. The template has a blank page 3 between the title pages and the supervisor page; the
   demo reproduces it (and it now prints page number 3).
4. Word may repaginate by a page or two compared with LibreOffice; the fields are live, so
   Ctrl+A F9 refreshes all numbers. Times New Roman and Liberation Serif share metrics, so
   breaks should stay close.
5. Long URLs in the references wrap at arbitrary points (normal in Word too); the word
   check ignores them on purpose.
6. The demo is 99 pages — the ≤ 100 page guideline must be re-checked after the executive
   summary, abstract and appendices are written.
7. Table cells stay at 12 pt whatever happens; if a final-draft table cannot fit even with
   the smallest padding it is reported in `tight_tables` and needs a content decision
   (fewer columns), not a font change.
8. `final_reports/.build/` is scratch output and is gitignored.
