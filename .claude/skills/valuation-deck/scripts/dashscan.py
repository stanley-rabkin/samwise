"""Fail if any slide text, table cell or speaker note has an em or en dash.
Usage: python -E -X utf8 dashscan.py deck.pptx"""
import sys
from pptx import Presentation
p = Presentation(sys.argv[1]); hits = []
for i, s in enumerate(p.slides, 1):
    t = []
    for sh in s.shapes:
        if sh.has_text_frame:
            t.append(sh.text_frame.text)
        if getattr(sh, 'has_table', False) and sh.has_table:
            t += [c.text for r in sh.table.rows for c in r.cells]
    if s.has_notes_slide:
        t.append(s.notes_slide.notes_text_frame.text)
    if any(ch in x for x in t for ch in '–—'):
        hits.append(i)
print('dash slides:', hits or 'none')
sys.exit(1 if hits else 0)
