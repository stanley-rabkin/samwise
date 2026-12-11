"""Dump every non-empty cell of a model (cached values) to a text file for grepping.
Usage: python -E -X utf8 dump_model.py model.xlsx dump.txt
Open a COPY of the model (never the original): Excel locks and OneDrive syncs."""
import sys, openpyxl
src, dst = sys.argv[1], sys.argv[2]
wb = openpyxl.load_workbook(src, data_only=True)
with open(dst, 'w', encoding='utf-8') as out:
    for ws in wb.worksheets:
        out.write(f'\n===== {ws.title} =====\n')
        for row in ws.iter_rows(max_col=40):
            cells = []
            for c in row:
                v = c.value
                if v is None or (isinstance(v, str) and not v.strip()):
                    continue
                if isinstance(v, float):
                    v = round(v, 4)
                cells.append(f'{c.coordinate}={v}')
            if cells:
                out.write(' | '.join(cells) + '\n')
print('wrote', dst)
