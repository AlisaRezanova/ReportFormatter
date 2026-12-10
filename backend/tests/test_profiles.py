from pathlib import Path
from types import SimpleNamespace

import pytest
from docx import Document
from docx.shared import Cm, Pt, RGBColor

from app.domains.rules.profile import Requirement, validate_confirmation, value_problem
from app.domains.rules import extraction
from app.domains.reports.word_format import check_document, format_document
from app.domains.reports.word_structure import read_blocks
from app.domains.reports.profile_format import check_profile_formatting


def requirement(**changes):
    return Requirement(id='r1', scope='body', parameter='font_size', value=14, unit='pt',
                       decision='accept', sources=[], **changes)


def test_confirmation_rejects_pending_conflict_and_bad_units():
    item = requirement()
    validate_confirmation([item])
    with pytest.raises(ValueError, match='каждое'):
        validate_confirmation([item.model_copy(update={'decision': 'pending'})])
    with pytest.raises(ValueError, match='конфликт'):
        validate_confirmation([item, item.model_copy(update={'id': 'r2', 'value': 12})])
    with pytest.raises(ValueError, match='единица'):
        validate_confirmation([item.model_copy(update={'unit': 'cm'})])
    for bad in [True, -1, 0, float('nan'), float('inf'), '12–14']:
        assert value_problem(item.model_copy(update={'value': bad}))


def test_only_approved_scoped_properties_change(tmp_path):
    doc = Document()
    heading = doc.add_heading('1 Метод', level=1)
    heading.runs[0].font.size = Pt(19)
    paragraph = doc.add_paragraph('Обычный текст отчета.')
    paragraph.runs[0].font.size = Pt(10)
    paragraph.runs[0].font.color.rgb = RGBColor(255, 0, 0)
    paragraph.paragraph_format.first_line_indent = Cm(0.75)
    before_margin = doc.sections[0].left_margin
    path = tmp_path / 'input.docx'
    doc.save(path)
    rule = SimpleNamespace(requirements=[requirement().model_dump()], checks={
        'toc': False, 'bibliography': False, 'objects': False, 'formulas': False})
    findings = check_document(path, rule, False)
    assert [item['parameter'] for item in findings] == ['font_size']
    result = format_document(path, rule, False)
    try:
        output = Document(result.path)
        assert output.paragraphs[0].runs[0].font.size.pt == 19
        assert output.paragraphs[1].runs[0].font.size.pt == 14
        assert output.paragraphs[1].runs[0].font.color.rgb == RGBColor(255, 0, 0)
        assert output.paragraphs[1].paragraph_format.first_line_indent == paragraph.paragraph_format.first_line_indent
        assert output.sections[0].left_margin == before_margin
        assert [p.text for p in output.paragraphs] == [p.text for p in doc.paragraphs]
        assert check_document(result.path, rule, False) == []
    finally:
        result.path.unlink()


def test_exact_line_spacing_is_distinct_from_multiple():
    doc = Document()
    p = doc.add_paragraph('Основной текст.')
    p.paragraph_format.line_spacing = 1.5
    item = requirement().model_copy(update={'parameter': 'line_spacing', 'value': 18.0, 'unit': 'pt'})
    rule = SimpleNamespace(requirements=[item.model_dump()])
    assert check_profile_formatting(doc, read_blocks(doc), rule)
    check_profile_formatting(doc, read_blocks(doc), rule, fix=True)
    assert check_profile_formatting(doc, read_blocks(doc), rule) == []


def test_sample_keeps_exceptions_and_style_inheritance(tmp_path):
    doc = Document()
    doc.styles['Normal'].font.name = 'Times New Roman'
    doc.styles['Normal'].font.size = Pt(14)
    p = doc.add_paragraph('Обычный текст с отдельным выделением.')
    p.add_run('Вставка').font.size = Pt(10)
    doc.add_heading('1 Метод', level=1)
    path = tmp_path / 'sample.docx'
    doc.save(path)
    items, fragments, warnings = extraction.extract_sample(path)
    sizes = [item for item in items if item['scope'] == 'body' and item['parameter'] == 'font_size']
    assert {item['value'] for item in sizes} == {10, 14}
    assert all(item['decision'] == 'pending' for item in items)
    assert all(item['sources'] for item in items)
    assert any('heading_2' in text for text in warnings)
    assert len(fragments) >= len(items)


def test_method_grounding_and_modalities(tmp_path, monkeypatch):
    doc = Document()
    doc.add_paragraph('Основной текст: размер шрифта 14 пт. Рекомендуется отступ 1,25 см.')
    path = tmp_path / 'method.docx'
    doc.save(path)
    def model(_prompt, fragments, **_kwargs):
        fragment_id = fragments[0]['id']
        return {'items': [
            {'scope': 'body', 'parameter': 'font_size', 'value': 14, 'unit': 'pt', 'modality': 'mandatory',
             'fragment_id': fragment_id, 'quote': 'размер шрифта 14 пт'},
            {'scope': 'body', 'parameter': 'first_line_indent', 'value': 1.25, 'unit': 'cm', 'modality': 'recommendation',
             'fragment_id': fragment_id, 'quote': 'Рекомендуется отступ 1,25 см'},
            {'scope': 'body', 'parameter': 'font_name', 'value': 'Arial', 'fragment_id': fragment_id, 'quote': 'Шрифт Arial'},
        ]}
    monkeypatch.setattr(extraction, 'request_document_json', model)
    items, _, warnings = extraction.extract_method(path)
    assert len(items) == 2
    assert {item['modality'] for item in items} == {'mandatory', 'recommendation'}
    assert all(item['decision'] == 'pending' for item in items)
    assert any('цитаты' in text for text in warnings)


def test_scan_and_encrypted_pdf_rejected(tmp_path):
    from pypdf import PdfWriter
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    path = tmp_path / 'scan.pdf'
    writer.write(path)
    with pytest.raises(ValueError, match='Сканы'):
        extraction.read_fragments(path)
    writer.encrypt('test')
    writer.write(path)
    with pytest.raises(ValueError, match='паролем'):
        extraction.read_fragments(path)


def test_text_pdf_preserves_page_source(tmp_path):
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    writer = PdfWriter()
    page = writer.add_blank_page(width=200, height=200)
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
    stream = DecodedStreamObject()
    stream.set_data(b'BT /F1 12 Tf 10 100 Td (Font size: 14 pt) Tj ET')
    page[NameObject('/Contents')] = writer._add_object(stream)
    path = tmp_path / 'method.pdf'
    writer.write(path)
    fragments, warnings = extraction.read_fragments(path)
    assert '14 pt' in fragments[0]['text']
    assert fragments[0]['location'].startswith('Страница 1')
    assert warnings == []
