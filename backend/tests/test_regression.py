from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from docx import Document

from app.domains.reports.service import get_pdf_from_docx
from app.domains.reports.word_format import check_document, format_document
from app.schemas import RuleCreate


FIXTURES = Path('/fixtures') if Path('/fixtures').is_dir() else Path(__file__).resolve().parents[2] / 'test-docs'


@pytest.mark.parametrize('path', sorted(FIXTURES.glob('*.docx')), ids=lambda path: path.name)
def test_existing_docx_pipeline_preserves_text_tables_and_images(path):
    rule = SimpleNamespace(**RuleCreate(name='Regression').model_dump(), requirements=None)
    original = Document(path)
    before_bytes = path.read_bytes()
    findings = check_document(path, rule)
    assert all({'parameter', 'expected', 'actual', 'location', 'llm_assisted'} <= item.keys() for item in findings)
    result = format_document(path, rule)
    try:
        output = Document(result.path)
        assert get_pdf_from_docx(result.path).startswith(b'%PDF-')
        assert len(output.tables) == len(original.tables)
        assert len(output.inline_shapes) == len(original.inline_shapes)
        # Existing heading normalization is permitted. Preserve all body sentences.
        for paragraph in original.paragraphs:
            if paragraph.text.strip().endswith(('.', '!', '?')) and len(paragraph.text) > 160:
                assert paragraph.text in [p.text for p in output.paragraphs]
        with ZipFile(path) as old, ZipFile(result.path) as new:
            for name in old.namelist():
                if name.startswith('word/media/'):
                    assert old.read(name) == new.read(name)
        check_document(result.path, rule)
        assert path.read_bytes() == before_bytes
    finally:
        result.path.unlink()
