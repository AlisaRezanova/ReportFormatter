"""Index sections, numbered objects and references, then resolve their links."""

import re
from collections import defaultdict
from dataclasses import dataclass, field

from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph

from app.domains.rules.profile import CheckOptions
from .word_fields import read_fields
from .word_structure import CAPTION, HEADING_ROLES, heading_name, paragraph_text, paragraphs_in_table


NUMBER = r'[1-9]\d*(?:\.[1-9]\d*)*'
OBJECT_REF = re.compile(r'\b(рис\.|табл\.|рисунок|рисунк[аеуиом]+|таблиц[аеуы]+)\s*(' + NUMBER + r')(?![\d.])', re.I)
FORMULA_REF = re.compile(r'\b(?:формул\w*|уравнени\w*|выражени\w*)\s*\((' + NUMBER + r')\)', re.I)
FORMULA_NUMBER = re.compile(r'\((' + NUMBER + r')\)\s*$')
BIB_REF = re.compile(r'\[([^\[\]\n]+)\]')
BIB_ENTRY = re.compile(r'^\s*(?:\[([1-9]\d*)\]|([1-9]\d*)[.)]?)\s+\S')
TOC_ENTRY = re.compile(r'^(.*?)(?:\t+|\.{2,}|…+| {2,})\s*\d+\s*$')


@dataclass
class Node:
    kind: str
    number: str
    location: str
    text: str
    section: str | None = None
    level: int | None = None
    caption_location: str | None = None


@dataclass
class Reference:
    kind: str
    number: str
    location: str
    text: str


@dataclass
class DocumentIndex:
    nodes: list[Node] = field(default_factory=list)
    references: list[Reference] = field(default_factory=list)
    findings: list[dict] = field(default_factory=list)
    headings: list[Node] = field(default_factory=list)
    toc: list[Node] = field(default_factory=list)


def finding(parameter, expected, actual, location, *, kind='error', related=()):
    return {'parameter': parameter, 'expected': expected, 'actual': actual, 'location': location,
            'kind': kind, 'related': [
                {'location': node.location, 'text': node.text[:300], 'relation': 'Связанный элемент'} for node in related
            ]}


def limitation(index, text, location, parameter='link_unsupported'):
    index.findings.append(finding(parameter, 'Проверить вручную', text, location, kind='limitation'))


def parse_bibliography_reference(content):
    content = re.sub(r',\s*(?:с\.|стр\.)\s*\d+(?:\s*[-–—]\s*\d+)?\s*$', '', content, flags=re.I)
    if not re.fullmatch(r'\s*\d+(?:\s*[-–—]\s*\d+)?(?:\s*[,;]\s*\d+(?:\s*[-–—]\s*\d+)?)*\s*', content):
        return None
    numbers = []
    for group in re.split(r'[,;]', content):
        ends = re.split(r'[-–—]', group.strip())
        start, end = int(ends[0]), int(ends[-1])
        if start < 1 or end < start or end - start > 1000:
            return None
        numbers.extend(str(n) for n in range(start, end + 1))
    return list(dict.fromkeys(numbers))


def profile_options(rule):
    if rule.checks is not None:
        return CheckOptions.model_validate(rule.checks)
    # Preserve the numbering scheme of existing object/caption checks.
    return CheckOptions(figure_numbering='continuous', table_numbering='continuous')


def build_index(document, blocks, options):
    from .word_format import HeadingNumbers

    index = DocumentIndex()
    fields, toc_paragraphs, bookmarks, _ = read_fields(blocks)
    numbers = HeadingNumbers(document)
    section = None
    assigned = set()
    toc_depth = 3
    for current in fields:
        if current.command == 'TOC':
            bounds = re.search(r'\\o\s+"(\d+)-(\d+)"', current.instruction)
            if bounds:
                toc_depth = min(int(bounds[2]), 9)
            if not current.result.strip() and options.toc:
                limitation(index, 'Оглавление Word не содержит сохраненных пунктов. Обновите поле в Word', current.location, 'toc_unsupported')

    for position, block in enumerate(blocks):
        if block.role == 'toc_unsupported' and options.toc:
            limitation(index, 'Не удалось отделить название пункта от номера страницы', block.location, 'toc_unsupported')
            continue
        if block.role == 'toc' or (isinstance(block.element, Paragraph) and block.element._p in toc_paragraphs
                                  and heading_name(block.text) not in {'оглавление', 'содержание'}):
            if not options.toc or not block.text:
                continue
            match = TOC_ENTRY.match(block.text)
            title = match[1].strip() if match else block.text.strip()
            prefix = re.match(r'^(' + NUMBER + r')[.)]?\s+', title)
            style = re.fullmatch(r'(?:toc|оглавление|содержание)\s*([1-9])', block.element.style.name, re.I)
            level = int(style[1]) if style else (len(prefix[1].split('.')) if prefix else 1)
            index.toc.append(Node('toc', prefix[1] if prefix else '', block.location, title, level=level))
            continue
        if block.role in HEADING_ROLES:
            number = numbers.read(block) or ''
            clean_number = number.rstrip('.)')
            if block.level == 1:
                section = clean_number or None
            if heading_name(block.text) not in {'содержание', 'оглавление'} and (block.level or 1) <= toc_depth:
                title = block.text
                index.headings.append(Node('heading', clean_number, block.location, title, level=block.level))

        is_equation_table = block.role == 'table' and bool(block.element._tbl.xpath('.//m:oMath | .//m:oMathPara'))
        if options.objects and block.role in {'figure', 'table'} and not is_equation_table:
            kind = block.role
            label = 'Рисунок' if kind == 'figure' else 'Таблица'
            near = position + (1 if kind == 'figure' else -1)
            caption = blocks[near] if 0 <= near < len(blocks) else None
            if caption is None or caption.role != kind + '_caption':
                index.findings.append(finding('caption_missing', f'{label} Номер – Название', 'Подпись отсутствует', block.location))
                continue
            assigned.add(caption.number)
            match = CAPTION.match(caption.text)
            actual = match[2] if match and match[2] else ''
            if not re.fullmatch(r'(Рисунок|Таблица) ' + NUMBER + r' [–—-] \S.*', caption.text):
                index.findings.append(finding('caption_number', f'{label} Номер – Название', caption.text[:200], caption.location))
            if actual:
                index.nodes.append(Node(kind, actual, block.location, caption.text, section, caption_location=caption.location))

        if options.bibliography and block.role == 'bibliography_entry':
            match = BIB_ENTRY.match(block.text)
            if match:
                number = match[1] or match[2]
            else:
                number = numbers.read(block)
                number = number.rstrip('.)') if number else None
            if number and number.isdigit():
                index.nodes.append(Node('source', number, block.location, block.text))
            else:
                limitation(index, 'Запись списка литературы без поддерживаемого числового номера', block.location, 'bibliography_unsupported')

        # A table can contain an equation and its number in different cells.
        paragraphs = [(block.element, block.location)] if isinstance(block.element, Paragraph) else [
            (p, f'{block.location}, абзац таблицы {i}') for i, p in enumerate(paragraphs_in_table(block.element), 1)]
        formula_table = block.role == 'table' and bool(block.element._tbl.xpath('.//m:oMath | .//m:oMathPara'))
        if options.formulas and formula_table:
            text = ' '.join(paragraph_text(p) for p, _ in paragraphs)
            number = FORMULA_NUMBER.search(text)
            if number:
                index.nodes.append(Node('formula', number[1], block.location, text, section))
            else:
                limitation(index, 'Формула в таблице без поддерживаемого номера', block.location, 'formula_unsupported')
        for paragraph, location in paragraphs:
            text = paragraph_text(paragraph).strip()
            has_math = bool(paragraph._p.xpath('.//m:oMath | .//m:oMathPara'))
            if options.formulas and not formula_table and (has_math or block.role == 'formula'):
                match = FORMULA_NUMBER.search(text)
                if match:
                    index.nodes.append(Node('formula', match[1], location, text or 'Формула Word', section))
                else:
                    limitation(index, 'Формула без поддерживаемого номера. Ненумерованные формулы не проверяются на связи', location, 'formula_unsupported')
                continue
            if block.role not in {'body', 'table', 'uncertain'}:
                continue
            if options.objects:
                for match in OBJECT_REF.finditer(text):
                    kind = 'figure' if match[1].casefold().startswith('рис') else 'table'
                    index.references.append(Reference(kind, match[2], location, match[0]))
                    prefix = 'рис.' if kind == 'figure' else 'табл.'
                    expected = f'({prefix} {match[2]})'
                    surrounding = text[max(0, match.start() - 1):match.end() + 1].replace('\xa0', ' ')
                    if surrounding != expected:
                        index.findings.append(finding('reference_format', expected, surrounding.strip(), location))
            if options.formulas:
                for match in FORMULA_REF.finditer(text):
                    index.references.append(Reference('formula', match[1], location, match[0]))
                if re.search(r'\b(?:формул\w*|уравнени\w*)\s*\(', text, re.I) and not FORMULA_REF.search(text):
                    limitation(index, 'Неподдерживаемая запись ссылки на формулу', location, 'formula_unsupported')
            if options.bibliography:
                for match in BIB_REF.finditer(text):
                    targets = parse_bibliography_reference(match[1])
                    if targets is None:
                        # Do not classify arbitrary brackets in program code as bibliography.
                        limitation(index, f'Неподдерживаемая запись в квадратных скобках: {match[0][:120]}', location, 'bibliography_unsupported')
                    else:
                        index.references.extend(Reference('source', target, location, match[0]) for target in targets)
                if re.search(r'\([А-Яа-яA-Za-z][^()\d]{1,60},?\s+\d{4}[а-яa-z]?\)', text):
                    limitation(index, 'Авторские ссылки с годом пока не проверяются. Поддерживаются числовые ссылки в квадратных скобках', location, 'bibliography_unsupported')
                if paragraph._p.xpath('.//w:footnoteReference | .//w:endnoteReference'):
                    limitation(index, 'Библиографические связи через сноски пока не проверяются', location, 'bibliography_unsupported')

    if options.objects:
        for block in blocks:
            if block.role.endswith('_caption') and block.number not in assigned:
                index.findings.append(finding('caption_position', 'Под рисунком' if block.role == 'figure_caption' else 'Над таблицей',
                                              'Рядом нет соответствующего объекта', block.location))

    for current in fields:
        command = current.command
        if command in {'REF', 'PAGEREF'}:
            parts = current.instruction.strip().split()
            target = parts[1].strip('"') if len(parts) > 1 else ''
            if command == 'PAGEREF' and any(p in toc_paragraphs for p in current.paragraphs):
                continue
            target_location = bookmarks.get(target)
            # Only validate fields that belong to an enabled category.
            candidates = [node for node in index.nodes + index.headings
                          if target_location in {node.location, node.caption_location}]
            if target_location is None:
                index.findings.append(finding('field_target', 'Существующая закладка Word', f'Закладка {target} отсутствует', current.location))
            elif command == 'REF' and len(candidates) == 1 and candidates[0].kind != 'heading':
                node = candidates[0]
                index.references.append(Reference(node.kind, node.number, current.location, current.result or target))
                if current.result.strip() and re.fullmatch(NUMBER, current.result.strip()) and current.result.strip() != node.number:
                    index.findings.append(finding('field_stale', node.number, current.result, current.location, related=candidates))
            elif not any(p in toc_paragraphs for p in current.paragraphs):
                limitation(index, f'Поле {command}: связь существует, но ее тип или результат не поддерживается', current.location)
        elif command in {'CITATION', 'BIBLIOGRAPHY'} and options.bibliography:
            limitation(index, f'Поле Word {command}: поддерживаются числовые ссылки и нумерованный список', current.location, 'bibliography_unsupported')
        elif command == 'SEQ':
            if not re.fullmatch(NUMBER, current.result.strip()):
                limitation(index, 'Поле SEQ без сохраненного числового результата. Обновите поле в Word', current.location)
    return index


def check_numbering(index, kind, scheme):
    if scheme == 'unspecified':
        return
    counts = defaultdict(int)
    for node in [n for n in index.nodes if n.kind == kind]:
        key = node.section if scheme == 'section' else ''
        if scheme == 'section' and not key:
            limitation(index, 'Для нумерации по разделам не определен номер раздела', node.location)
            continue
        counts[key] += 1
        expected = f'{key}.{counts[key]}' if scheme == 'section' else str(counts[key])
        if node.number != expected:
            index.findings.append(finding('object_number' if kind != 'formula' else 'formula_number', expected, node.number,
                                          node.caption_location or node.location, related=[node]))


def check_toc(index):
    if not index.toc:
        return
    index.findings.append(finding('toc_pagination', 'Номера страниц проверить вручную',
                                  'Проверены названия, порядок и уровни. Фактическая пагинация не проверяется',
                                  index.toc[0].location, kind='limitation'))
    positions = defaultdict(list)
    for position, heading in enumerate(index.headings):
        positions[heading_name(heading.text)].append((position, heading))
    matched, previous = set(), -1
    for entry in index.toc:
        candidates = positions.get(heading_name(entry.text), [])
        if entry.number:
            numbered = [(p, h) for p, h in candidates if h.number == entry.number]
            if numbered:
                candidates = numbered
        if not candidates:
            index.findings.append(finding('toc_target', 'Существующий заголовок', entry.text, entry.location))
            continue
        if len(candidates) > 1:
            index.findings.append(finding('toc_ambiguous', 'Однозначный заголовок', entry.text, entry.location,
                                          related=[h for _, h in candidates]))
            continue
        position, heading = candidates[0]
        if position in matched:
            index.findings.append(finding('toc_duplicate', 'Один пункт на заголовок', entry.text, entry.location, related=[heading]))
        if position < previous:
            index.findings.append(finding('toc_order', 'Порядок как в документе', entry.text, entry.location, related=[heading]))
        if entry.level != heading.level:
            index.findings.append(finding('toc_level', str(heading.level), str(entry.level), entry.location, related=[heading]))
        if entry.number != heading.number:
            index.findings.append(finding('toc_number', heading.number or 'Без номера', entry.number or 'Без номера', entry.location, related=[heading]))
        previous = position
        matched.add(position)
    for position, heading in enumerate(index.headings):
        if position not in matched:
            index.findings.append(finding('toc_missing', 'Заголовок в оглавлении', heading.text, heading.location))


def check_document_links(document, blocks, rule):
    options = profile_options(rule)
    if not any((options.toc, options.bibliography, options.formulas, options.objects)):
        return []
    index = build_index(document, blocks, options)
    targets = defaultdict(list)
    for node in index.nodes:
        targets[(node.kind, node.number)].append(node)
    referenced = set()
    for (kind, number), nodes in targets.items():
        if len(nodes) > 1:
            index.findings.append(finding('caption_duplicate' if kind in {'figure', 'table'} else kind + '_duplicate',
                                          'Уникальный номер', number, nodes[0].location, related=nodes))
    for reference in index.references:
        nodes = targets.get((reference.kind, reference.number), [])
        parameter = {'source': 'bibliography', 'formula': 'formula'}.get(reference.kind, 'reference')
        if not nodes:
            index.findings.append(finding(parameter + '_target', 'Ссылка на существующий элемент', reference.text, reference.location))
        elif len(nodes) > 1:
            index.findings.append(finding(parameter + '_ambiguous', 'Однозначная цель ссылки', reference.text, reference.location, related=nodes))
        referenced.add((reference.kind, reference.number))
    for key, nodes in targets.items():
        kind, number = key
        if key in referenced:
            continue
        if kind in {'figure', 'table'} or (kind == 'source' and options.unused_sources):
            index.findings.append(finding('reference_missing' if kind != 'source' else 'bibliography_unused',
                                          'Ссылка в тексте', f'Нет ссылки на номер {number}', nodes[0].location, related=nodes))
    for kind, scheme in [('figure', options.figure_numbering), ('table', options.table_numbering), ('formula', options.formula_numbering)]:
        check_numbering(index, kind, scheme)
    if options.toc:
        check_toc(index)
    # Regex and Word fields can describe the same link. Keep a single finding.
    unique = {}
    for item in index.findings:
        key = (item['parameter'], item['expected'], item['actual'], item['location'])
        unique[key] = item
    return list(unique.values())
