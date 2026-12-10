import base64
from io import BytesIO
from types import SimpleNamespace

import pytest
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from app.domains.reports.word_links import check_document_links, parse_bibliography_reference
from app.domains.reports.word_structure import read_blocks


def findings(doc, **options):
    rule = SimpleNamespace(checks=options, requirements=[])
    return check_document_links(doc, read_blocks(doc), rule)


def errors(items):
    return [item for item in items if item['kind'] == 'error']


def add_figure(doc, number='1'):
    png = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9Z0uoAAAAASUVORK5CYII=')
    doc.add_picture(BytesIO(png))
    return doc.add_paragraph(f'Рисунок {number} – Схема')


def add_formula(doc, number):
    p = doc.add_paragraph()
    math = OxmlElement('m:oMath')
    run = OxmlElement('m:r')
    text = OxmlElement('m:t'); text.text = 'a=b'
    run.append(text); math.append(run); p._p.append(math)
    p.add_run(f'\t({number})')
    return p


def simple_field(paragraph, instruction, result):
    node = OxmlElement('w:fldSimple'); node.set(qn('w:instr'), instruction)
    run = OxmlElement('w:r'); text = OxmlElement('w:t'); text.text = result
    run.append(text); node.append(run); paragraph._p.append(node)


def bookmark(paragraph, name):
    start = OxmlElement('w:bookmarkStart'); start.set(qn('w:id'), '42'); start.set(qn('w:name'), name)
    end = OxmlElement('w:bookmarkEnd'); end.set(qn('w:id'), '42')
    paragraph._p.insert(0, start); paragraph._p.append(end)


@pytest.mark.parametrize(('raw', 'expected'), [('1', ['1']), ('1, 3', ['1', '3']), ('2–5', ['2','3','4','5']), ('1, с. 25', ['1']), ('5–2', None), ('Автор, 2024', None)])
def test_bibliography_syntax(raw, expected):
    assert parse_bibliography_reference(raw) == expected


def test_valid_links_no_false_errors():
    doc = Document()
    doc.add_heading('1 Метод', level=1)
    doc.add_paragraph('Схема (рис. 1), данные (табл. 1), расчет по формуле (1), источники [1, 2] и [2, с. 25].')
    add_figure(doc)
    doc.add_paragraph('Таблица 1 – Данные')
    doc.add_table(rows=1, cols=1).cell(0,0).text = 'Данные'
    add_formula(doc, '1')
    doc.add_heading('Список литературы', level=1)
    doc.add_paragraph('1. Автор. Книга. 2025.')
    doc.add_paragraph('2. Другой автор. Статья. 2024.')
    assert errors(findings(doc, figure_numbering='continuous', table_numbering='continuous', formula_numbering='continuous', unused_sources=True)) == []


def test_duplicates_ambiguous_and_missing_targets():
    doc = Document()
    doc.add_paragraph('Схемы (рис. 1) и (рис. 3). Расчет по формуле (2). Источники [1, 9].')
    add_figure(doc, '1'); add_figure(doc, '1')
    add_formula(doc, '1'); add_formula(doc, '1')
    doc.add_heading('Список литературы', level=1)
    doc.add_paragraph('1. Первая запись.')
    doc.add_paragraph('1. Повтор номера.')
    doc.add_paragraph('2. Неиспользуемая запись.')
    result = findings(doc, unused_sources=True)
    params = {item['parameter'] for item in result}
    assert {'caption_duplicate','reference_ambiguous','reference_target','formula_duplicate','formula_target',
            'source_duplicate','bibliography_ambiguous','bibliography_target','bibliography_unused'} <= params
    assert all(item['related'] for item in result if item['parameter'].endswith('_ambiguous'))


def test_section_numbering_and_caption_have_one_check():
    doc = Document()
    doc.add_heading('2 Метод', level=1)
    doc.add_paragraph('На схеме (рис. 2.1).')
    add_figure(doc, '2.1')
    assert errors(findings(doc, figure_numbering='section')) == []
    result = errors(findings(doc, figure_numbering='continuous'))
    assert [item['parameter'] for item in result] == ['object_number']


def test_manual_toc_order_level_and_missing():
    doc = Document()
    doc.add_heading('Содержание', level=1)
    doc.add_paragraph('2 Результаты\t8')
    doc.add_paragraph('1 Метод\t3')
    doc.add_paragraph('1.1 Подраздел\t4')
    doc.add_heading('1 Метод', level=1)
    doc.add_paragraph('Обычный текст.')
    doc.add_heading('1.1 Подраздел', level=2)
    doc.add_paragraph('Обычный текст.')
    doc.add_heading('2 Результаты', level=1)
    assert [item['parameter'] for item in errors(findings(doc))] == ['toc_order']


def test_automatic_toc_inside_content_control():
    doc = Document()
    doc.styles.add_style('TOC 1', WD_STYLE_TYPE.PARAGRAPH)
    doc.add_heading('Содержание', level=1)
    start = doc.add_paragraph()
    for tag, value in [('fldChar', 'begin'), ('instrText', ' TOC \\o "1-3" '), ('fldChar', 'separate')]:
        run = OxmlElement('w:r'); node = OxmlElement('w:' + tag)
        if tag == 'fldChar': node.set(qn('w:fldCharType'), value)
        else: node.text = value
        run.append(node); start._p.append(run)
    entry = doc.add_paragraph('1 Метод\t3', style='TOC 1')
    end = doc.add_paragraph()
    run = OxmlElement('w:r'); node = OxmlElement('w:fldChar'); node.set(qn('w:fldCharType'), 'end'); run.append(node); end._p.append(run)
    control = OxmlElement('w:sdt'); content = OxmlElement('w:sdtContent'); control.append(content)
    start._p.addprevious(control)
    for paragraph in (start, entry, end): content.append(paragraph._p)
    doc.add_heading('1 Метод', level=1)
    doc.add_paragraph('Основной текст.')
    result = findings(doc)
    assert errors(result) == []
    assert [item['parameter'] for item in result] == ['toc_pagination']


def test_seq_and_ref_cached_results_and_missing_bookmark():
    doc = Document()
    p = doc.add_paragraph('Схема (рис. ')
    simple_field(p, ' REF figure_one \\h ', '1')
    p.add_run(').')
    caption = add_figure(doc)
    caption.clear(); caption.add_run('Рисунок ')
    simple_field(caption, ' SEQ Figure \\* ARABIC ', '1')
    caption.add_run(' – Схема')
    bookmark(caption, 'figure_one')
    assert errors(findings(doc)) == []
    missing = doc.add_paragraph('См. ')
    simple_field(missing, ' REF nonexistent ', '1')
    assert 'field_target' in {item['parameter'] for item in findings(doc)}


def test_unused_sources_opt_in_and_all_checks_can_be_disabled():
    doc = Document()
    doc.add_heading('Список литературы', level=1)
    doc.add_paragraph('1. Источник.')
    assert errors(findings(doc)) == []
    assert [item['parameter'] for item in errors(findings(doc, unused_sources=True))] == ['bibliography_unused']
    assert findings(doc, toc=False, bibliography=False, formulas=False, objects=False) == []


def test_equation_in_table_does_not_require_table_caption():
    doc = Document()
    table = doc.add_table(rows=1, cols=2)
    math = OxmlElement('m:oMath')
    table.cell(0,0).paragraphs[0]._p.append(math)
    table.cell(0,1).text = '(1)'
    doc.add_paragraph('По формуле (1).')
    assert errors(findings(doc)) == []
