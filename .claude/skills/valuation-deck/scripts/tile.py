"""Tile rendered slide PNGs, four (2x2) per sheet, for review.
Usage: python tile.py RENDER_DIR [s04 s05 ...]   (no names = all slides)"""
import sys, glob, os
from PIL import Image
d = sys.argv[1]
names = sys.argv[2:]
fs = [os.path.join(d, n + '.png') for n in names] if names else sorted(glob.glob(os.path.join(d, 's[0-9][0-9].png')))
for k in range(0, len(fs), 4):
    sheet = Image.new('RGB', (1610, 910), (90, 90, 90))
    for i, f in enumerate(fs[k:k + 4]):
        im = Image.open(f).convert('RGB').resize((800, 450))
        sheet.paste(im, ((i % 2) * 810, (i // 2) * 460))
    out = os.path.join(d, f'tile{k // 4 + 1}.jpg')
    sheet.save(out, quality=85)
    print(out)
