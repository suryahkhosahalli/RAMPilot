with open('generate_pdf_report.py', 'r', encoding='utf-8') as f:
    text = f.read()

replaces = [
    ('—', '--'),
    ('–', '-'),
    ('•', '-'),
    ('≤', '<='),
    ('≥', '>='),
    ('∈', ' in '),
    ('∑', 'sum'),
    ('∅', 'null'),
    ('“', '"'),
    ('”', '"'),
    ('’', "'"),
    ('‘', "'"),
    ('\\in', ' in '),
    ('\\sum', 'sum'),
    ('\\forall', 'for all'),
    ('\\emptyset', 'null'),
    ('\\le', '<='),
    ('\\ge', '>='),
    ('\\langle', '<'),
    ('\\rangle', '>'),
    ('\\times', 'x'),
    ('\\approx', 'approx.'),
    ('\\cdot', '*'),
    ('\\Phi', 'Phi'),
    ('\\Psi', 'Psi'),
    ('\\tau', 'tau'),
    ('\\pi', 'pi'),
    ('\\mathbb{I}', 'I'),
    ('\\mathbb{N}', 'N'),
    ('\\mathbb{S}', 'S'),
    ('\\mathcal{H}', 'H'),
    ('\\mathcal{W}', 'W'),
    ('\\mathcal{Q}', 'Q'),
    ('\\mathcal{J}', 'J'),
    ('\\text', ''),
    ('{', ''),
    ('}', ''),
    ('\\', ''),
]

for old, new in replaces:
    text = text.replace(old, new)

with open('generate_pdf_report.py', 'w', encoding='utf-8') as f:
    f.write(text)

print('Sanitization done!')
