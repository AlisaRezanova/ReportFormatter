"""Formatting driven exclusively by explicitly approved scoped requirements."""

from collections import defaultdict

from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

from app.domains.rules.profile import active_requirements
from .fixes import Fixes


def check_profile_formatting(document, blocks, rule, *, fix=False, skip_cover_section=False, override=None, target=None):
    from .word_format import DocumentFormatting, find_word_attribute, has_bold_formatting, same_value, text_runs, word_property_value

    if fix is True:
        fix = Fixes()
    formatting = DocumentFormatting(document)
    by_scope = defaultdict(dict)
    for requirement in ([override] if override else active_requirements(rule)):
        by_scope[requirement['scope']][requirement['parameter']] = requirement
    findings = []

    def report(item, actual, location):
        expected = item['value']
        if same_value(actual, expected):
            return
        def display(value):
            if type(value) is bool:
                return 'Да' if value else 'Нет'
            return str(value) if value is not None else 'Не определено'
        findings.append({
            'parameter': item['parameter'], 'expected': display(expected) + (' ' + item['unit'] if item['unit'] else ''),
            'actual': display(actual), 'location': location,
            'related': [{'location': ref['location'], 'text': ref['quote'], 'relation': 'Источник требования'} for ref in item['sources']],
        })

    for index, section in enumerate(document.sections, 1):
        if skip_cover_section and index == 1:
            continue
        for parameter, item in by_scope['page'].items():
            location = f'Раздел {index - (fix.section_offset if fix else 0)}'
            if (target and target != location) or (fix and not fix.allows(parameter, location)):
                continue
            attribute = parameter.removeprefix('margin_') + '_margin'
            value = getattr(section, attribute)
            actual = value.cm if value is not None else None
            report(item, actual, f'Раздел {index}')
            if fix:
                setattr(section, attribute, Cm(item['value']))

    if target and override['scope'] == 'body':
        from .word_structure import paragraphs_in_table
        from dataclasses import replace
        selected = []
        for block in blocks:
            if block.role == 'table':
                for index, paragraph in enumerate(paragraphs_in_table(block.element), 1):
                    if target == f'{block.location}, абзац таблицы {index}':
                        selected.append(replace(block, role='body', element=paragraph))
            elif block.location == target:
                selected.append(replace(block, role='body'))
        blocks = selected
    if override and override['scope'] == 'body' and not any(block.role == 'body' for block in blocks):
        from .word_format import InvalidDocument
        raise InvalidDocument(f'Не найден абзац для ручной правки {target or "основного текста"}')

    for block in blocks:
        scope = 'body' if block.role == 'body' else (
            f'heading_{block.level}' if block.role in {'heading', 'structural_heading', 'conclusions'} else None)
        if scope is None or not by_scope[scope]:
            continue
        paragraph = block.element
        props = formatting.paragraph_properties(paragraph)
        for parameter, item in by_scope[scope].items():
            if fix and not fix.allows(parameter, block.location):
                continue
            value = item['value']
            paragraph_format = paragraph.paragraph_format
            if parameter == 'first_line_indent':
                report(item, formatting.indent(props), block.location)
                if fix:
                    paragraph_format.first_line_indent = Cm(value)
                    indentation = paragraph._p.pPr.find(qn('w:ind'))
                    for attr in ('firstLineChars', 'hangingChars'):
                        indentation.attrib.pop(qn('w:' + attr), None)
            elif parameter == 'alignment':
                actual = word_property_value(props, 'jc') or 'left'
                report(item, {'start': 'left', 'end': 'right'}.get(actual, actual), block.location)
                if fix:
                    paragraph_format.alignment = {'left': WD_ALIGN_PARAGRAPH.LEFT, 'right': WD_ALIGN_PARAGRAPH.RIGHT,
                                                  'center': WD_ALIGN_PARAGRAPH.CENTER, 'both': WD_ALIGN_PARAGRAPH.JUSTIFY}[value]
            elif parameter == 'line_spacing':
                line = word_property_value(props, 'spacing', ('line',))
                mode = word_property_value(props, 'spacing', ('lineRule',)) or 'auto'
                actual_unit = 'pt' if mode in {'exact', 'atLeast'} else 'multiple'
                actual = int(line) / (20 if actual_unit == 'pt' else 240) if line else 1
                if actual_unit != item['unit'] or mode == 'atLeast':
                    actual = f'{actual:g} {actual_unit}' + (' минимум' if mode == 'atLeast' else '')
                report(item, actual, block.location)
                if fix:
                    paragraph_format.line_spacing = Pt(value) if item['unit'] == 'pt' else float(value)
                    if item['unit'] == 'pt':
                        paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
            elif parameter in {'space_before', 'space_after'}:
                side = parameter.removeprefix('space_')
                unit, raw = find_word_attribute(props, 'spacing', (side + 'Lines', side))
                auto = word_property_value(props, 'spacing', (side + 'Autospacing',))
                actual = int(raw or 0) / 20
                if unit and unit.endswith('Lines') and int(raw):
                    actual = f'{int(raw) / 100:g} строки'
                if auto in {'1', 'true', 'on'}:
                    actual = 'Автоматический интервал'
                report(item, actual, block.location)
                if fix:
                    setattr(paragraph_format, parameter, Pt(value))
                    node = paragraph._p.pPr.find(qn('w:spacing'))
                    for attr in (side + 'Lines', side + 'Autospacing'):
                        node.set(qn('w:' + attr), '0')
            else:
                mismatches = set()
                for run in text_runs(paragraph):
                    run_props = formatting.run_properties(paragraph, run)
                    if parameter == 'font_name':
                        actual = formatting.font(run_props)
                        if fix:
                            run.font.name = value
                            node = run._r.rPr.find(qn('w:rFonts'))
                            for attr in ('asciiTheme', 'hAnsiTheme', 'eastAsiaTheme', 'cstheme'):
                                node.attrib.pop(qn('w:' + attr), None)
                    elif parameter == 'font_size':
                        raw = word_property_value(run_props, 'sz')
                        actual = int(raw) / 2 if raw else None
                        if fix:
                            run.font.size = Pt(value)
                    elif parameter in {'bold', 'italic'}:
                        if parameter == 'bold':
                            actual = has_bold_formatting(run_props)
                        else:
                            actual = effective_toggle(run_props, 'i')
                        if fix:
                            setattr(run.font, parameter, value)
                    else:
                        continue
                    if not same_value(actual, value):
                        mismatches.add(actual)
                if mismatches:
                    if len(mismatches) == 1:
                        report(item, next(iter(mismatches)), block.location)
                    else:
                        report(item, ', '.join(sorted(str(v) for v in mismatches)), block.location)
    return findings


def effective_toggle(properties, tag):
    enabled = False
    direct, *styles = properties
    for container in reversed(styles):
        node = container.find(qn('w:' + tag)) if container is not None else None
        if node is not None and node.get(qn('w:val')) not in {'0', 'false', 'off'}:
            enabled = not enabled
    node = direct.find(qn('w:' + tag)) if direct is not None else None
    return enabled if node is None else node.get(qn('w:val')) not in {'0', 'false', 'off'}
