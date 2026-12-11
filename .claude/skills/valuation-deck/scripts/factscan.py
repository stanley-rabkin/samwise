"""List every number typed by hand into slide or chart strings, so each can be checked against a source.
Numbers that come from the model dict (M[...]) are not listed: data.py already asserts them against cells.
Usage: python -E -X utf8 factscan.py build.py charts.py"""
import ast, re, sys
SKIP = ('Inches', 'Pt(', 'schemas.openxml', '{2D5ABB26', '.png', '.jpg')
for fn in sys.argv[1:]:
    tree = ast.parse(open(fn, encoding='utf-8').read())
    seen = set()
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
            continue
        s = node.value
        if any(k in s for k in SKIP) or re.fullmatch(r'[0-9a-fA-F]{6}', s):
            continue
        nums = [n for n in re.findall(r'\$?\d[\d,]*\.?\d*[%xBM]?', s)
                if not re.fullmatch(r'\d{1,2}', n) and not re.fullmatch(r'(19|20)\d\d', n)]
        key = (node.lineno, s[:60])
        if nums and key not in seen:
            seen.add(key)
            print(f'{fn}:{node.lineno}: {nums} | {s[:120]}')
