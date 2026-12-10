"""Opt-in live model evaluation. No credentials or source bodies are printed.

Run with the evaluation service in infrastr/docker-compose.test.yaml.
The small annotated examples are regression data, not a representative benchmark.
"""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from docx import Document
from app.domains.rules.extraction import extract_method
from app.domains.rules.profile import supported


def key(values):
    values = list(values)
    if isinstance(values[2], str):
        values[2] = values[2].casefold().strip()
    return tuple(values)


def main():
    cases = json.loads((Path(__file__).parent / 'fixtures/requirements.json').read_text())
    results = []
    for case in cases:
        with TemporaryDirectory(prefix='extraction-evaluation-') as directory:
            path = Path(directory) / 'method.docx'
            document = Document()
            for text in case['paragraphs']:
                document.add_paragraph(text)
            document.save(path)
            items, _, warnings = extract_method(path)
        actual = {key([item['scope'], item['parameter'], item['value'], item['unit'], item['modality']])
                  for item in items if supported(item)}
        expected = {key(item) for item in case['expected']}
        results.append({
            'case': case['name'], 'correct': len(actual & expected),
            'missed': sorted(expected - actual, key=str), 'unexpected': sorted(actual - expected, key=str),
            'unsupported_proposals': sum(not supported(item) for item in items), 'warnings': warnings,
        })
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
