"""Check and correct measurable DOCX formatting."""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from itertools import islice
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile, ZipFile

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.opc.exceptions import PackageNotFoundError
from docx.oxml import parse_xml
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from docx.text.paragraph import Paragraph
from docx.text.run import Run
from lxml.etree import XMLSyntaxError, tostring

from app.models import Rule

from .word_pages import apply_page_numbers, cover_story_parts, find_cover, page_number_problem, split_cover
from .word_sections import REQUIRED_TITLES, fill_required_sections, fix_section_gaps, required_sections, section_gaps, set_outline_level
from .word_structure import CAPTION, HEADING, HEADING_ROLES, is_code, paragraphs_in_table, read_blocks, resolve_uncertain, style_chain


MARGIN_FIELDS = {
    "margin_left": "left_margin",
    "margin_right": "right_margin",
    "margin_top": "top_margin",
    "margin_bottom": "bottom_margin",
}
REFERENCE = re.compile(r"\b(рис\.|табл\.|рисунок|рисунк[аеуиом]+|таблиц[аеуы]+)\s*(\d+)\b", re.I)
CAPTION_FORMAT = re.compile(r"^(Рисунок|Таблица) ([1-9]\d*) [–—-] \S")
ALIGNMENTS = {None: "По левому краю", "left": "По левому краю", "start": "По левому краю",
              "right": "По правому краю", "end": "По правому краю",
              "center": "По центру", "both": "По ширине"}
MAX_DOCX_EXPANDED_BYTES = 128 * 1024 * 1024


class InvalidDocument(ValueError):
    pass


@dataclass
class FormattedDocument:
    path: Path
    missing_sections: tuple[str, ...]


def open_document(path: Path):
    try:
        with ZipFile(path) as package:
            if sum(item.file_size for item in package.infolist()) > MAX_DOCX_EXPANDED_BYTES:
                raise InvalidDocument("Document exceeds the processing limit")
        return Document(path)
    except (BadZipFile, PackageNotFoundError, XMLSyntaxError, ValueError, KeyError) as exc:
        if isinstance(exc, InvalidDocument):
            raise
        raise InvalidDocument("Invalid DOCX document") from exc


def find_word_attribute(containers, tag, names=("val",)):
    for container in containers:
        child = container.find(qn(f"w:{tag}")) if container is not None else None
        if child is not None:
            for name in names:
                value = child.get(qn(f"w:{name}"))
                if value is not None:
                    return name, value
    return None, None


def word_property_value(containers, tag, names=("val",)):
    return find_word_attribute(containers, tag, names)[1]


@dataclass
class DocumentFormatting:
    document: object
    defaults: dict = field(init=False)
    theme: dict = field(init=False)
    palette: dict = field(init=False)

    def __post_init__(self):
        styles = self.document.styles.element
        self.defaults = {
            kind: styles.find(f"w:docDefaults/w:{kind}Default/w:{kind}", namespaces=styles.nsmap)
            for kind in ("pPr", "rPr")
        }
        self.theme = {}
        self.palette = {}
        theme_relationship = next(
            (rel for rel in self.document.part.rels.values() if rel.reltype == RELATIONSHIP_TYPE.THEME
             and not rel.is_external),
            None,
        )
        if theme_relationship:
            theme = parse_xml(theme_relationship.target_part.blob)
            for scale in ("major", "minor"):
                group = theme.find(f".//a:{scale}Font", namespaces=theme.nsmap)
                latin = group.find(qn("a:latin")) if group is not None else None
                if latin is not None:
                    self.theme[f"{scale}Ascii"] = self.theme[f"{scale}HAnsi"] = latin.get("typeface")
            scheme = theme.find(f".//{qn('a:clrScheme')}")
            if scheme is not None:
                self.palette = {
                    entry.tag.rsplit("}", 1)[-1]: entry[0].get("lastClr") or entry[0].get("val")
                    for entry in scheme if len(entry)
                }

    def paragraph_properties(self, paragraph):
        return [paragraph._p.pPr, *(
            style.element.find(qn("w:pPr")) for style in style_chain(paragraph.style)
        ), self.defaults["pPr"]]

    def run_properties(self, paragraph, run):
        direct = run._r.rPr
        style = run.style if direct is not None and direct.find(qn("w:rStyle")) is not None else None
        return [run._r.rPr, *(
            item.element.find(qn("w:rPr")) for item in style_chain(style)
        ), *(
            item.element.find(qn("w:rPr")) for item in style_chain(paragraph.style)
        ), self.defaults["rPr"]]

    def font(self, properties):
        name, font = find_word_attribute(properties, "rFonts", ("hAnsiTheme", "hAnsi", "asciiTheme", "ascii"))
        return self.theme.get(font) if name and name.endswith("Theme") else font

    def indent(self, properties):
        name, amount = find_word_attribute(properties, "ind", ("firstLineChars", "hangingChars", "firstLine", "hanging"))
        if amount is None:
            return 0
        if name.endswith("Chars"):
            return f"{int(amount) / 100:g} симв."
        return int(amount) / 1440 * 2.54 * (-1 if name == "hanging" else 1)

    def spacing(self, properties):
        line = word_property_value(properties, "spacing", ("line",))
        if line is None:
            return 1
        if word_property_value(properties, "spacing", ("lineRule",)) in {"exact", "atLeast"}:
            return f"{int(line) / 20:g} пт"
        return int(line) / 240

    def color(self, properties):
        for props in properties:
            color = props.find(qn("w:color")) if props is not None else None
            if color is None:
                continue
            theme = color.get(qn("w:themeColor"))
            value = color.get(qn("w:val"), "auto")
            if theme:
                alias = {
                    "text1": "dk1", "text2": "dk2", "background1": "lt1", "background2": "lt2",
                    "dark1": "dk1", "dark2": "dk2", "light1": "lt1", "light2": "lt2",
                    "hyperlink": "hlink", "followedHyperlink": "folHlink",
                }.get(theme, theme)
                value = self.palette.get(alias) or value
                tint = color.get(qn("w:themeTint"))
                if value.upper() == "000000" and tint not in (None, "FF", "ff"):
                    return f"Цвет темы ({theme})"
            if value not in ("auto", "000000"):
                return f"#{value.upper()}"
            break
        return "Черный"


def format_measurement(amount, suffix=""):
    if isinstance(amount, (int, float)):
        return f"{amount:.2f}".rstrip("0").rstrip(".").replace(".", ",") + suffix
    return amount or "Не определено"


def same_value(actual, expected):
    if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
        return abs(actual - expected) < 0.005
    if isinstance(actual, str) and isinstance(expected, str):
        return actual.casefold() == expected.casefold()
    return actual == expected


def issue(parameter, expected, actual, location):
    return {"parameter": parameter, "expected": expected, "actual": actual, "location": location}


def has_bold_formatting(properties):
    enabled = False
    direct, *styles = properties
    for container in reversed(styles):
        node = container.find(qn("w:b")) if container is not None else None
        if node is not None and node.get(qn("w:val")) not in {"0", "false", "off"}:
            enabled = not enabled
    node = direct.find(qn("w:b")) if direct is not None else None
    return enabled if node is None else node.get(qn("w:val")) not in {"0", "false", "off"}


def text_runs(paragraph):
    for item in paragraph.iter_inner_content():
        runs = [item] if isinstance(item, Run) else item.runs
        for run in runs:
            if run.text.strip():
                yield run


def check_margins(document, rule, fix, skip_cover_section):
    findings = []
    for index, section in enumerate(document.sections, 1):
        if index == 1 and skip_cover_section:
            continue
        for rule_field, section_field in MARGIN_FIELDS.items():
            margin = getattr(section, section_field)
            actual = margin.cm if margin is not None else None
            expected = getattr(rule, rule_field)
            if same_value(actual, expected):
                continue
            findings.append(issue(rule_field, format_measurement(expected, " см"), format_measurement(actual, " см"), f"Раздел {index}"))
            if fix:
                setattr(section, section_field, Cm(expected))
    return findings


def check_document_formatting(document, blocks, rule, fix=False, skip_cover_section=False):
    formatting = DocumentFormatting(document)
    findings = check_margins(document, rule, fix, skip_cover_section)
    for block in blocks:
        if block.role == "uncertain":
            findings.append(issue("paragraph_role", "Уточнить назначение абзаца", block.text[:120], block.location))
            continue
        if block.role == "title":
            continue
        elements = paragraphs_in_table(block.element) if block.role == "table" else (block.element,)
        for index, paragraph in enumerate(elements, 1):
            if block.role == "table" and not paragraph.text.strip() and not paragraph._p.xpath(".//pic:pic | .//w:pict"):
                continue
            location = f"{block.location}, абзац таблицы {index}" if block.role == "table" else block.location
            role = "code" if block.role == "table" and is_code(paragraph) else block.role
            findings.extend(check_paragraph(formatting, paragraph, role, rule, location, fix))
    return findings


def document_paragraphs(document, fix=False, cover=None):
    body_started = cover is None
    first_body = None
    if cover is not None:
        first = next(islice(document.iter_inner_content(), cover.first_body_block - 1, None), None)
        first_body = first._element if first is not None else None
    note_kinds = {
        RELATIONSHIP_TYPE.FOOTNOTES: "footnote",
        RELATIONSHIP_TYPE.ENDNOTES: "endnote",
    }
    cover_notes = {kind: set() for kind in note_kinds.values()}
    for index, node in enumerate(document.element.body, 1):
        if node is first_body:
            body_started = True
        if not body_started:
            for kind, ids in cover_notes.items():
                ids.update(ref.get(qn("w:id")) for ref in node.iter(qn(f"w:{kind}Reference")))
            continue
        if node.tag == qn("w:p"):
            yield Paragraph(node, document), f"Блок {index}"
        for nested, element in enumerate(node.xpath(".//w:p"), 1):
            yield Paragraph(element, document), f"Блок {index}, вложенный абзац {nested}"
    labels = {
        RELATIONSHIP_TYPE.HEADER: "Верхний колонтитул",
        RELATIONSHIP_TYPE.FOOTER: "Нижний колонтитул",
        RELATIONSHIP_TYPE.FOOTNOTES: "Сноски",
        RELATIONSHIP_TYPE.ENDNOTES: "Концевые сноски",
    }
    cover_parts = cover_story_parts(document, cover)
    for relation in document.part.rels.values():
        if relation.is_external or relation.reltype not in labels:
            continue
        part = relation.target_part
        if part in cover_parts:
            continue
        root = getattr(part, "element", None)
        raw_part = root is None
        if raw_part:
            root = parse_xml(part.blob)
        note_kind = note_kinds.get(relation.reltype)
        has_body_paragraphs = False
        for index, element in enumerate(root.iter(qn("w:p")), 1):
            if note_kind and cover_notes[note_kind]:
                note = next(element.iterancestors(qn(f"w:{note_kind}")), None)
                if note is not None and note.get(qn("w:id")) in cover_notes[note_kind]:
                    continue
            has_body_paragraphs = True
            yield Paragraph(element, document), f"{labels[relation.reltype]}, абзац {index}"
        if raw_part and fix and has_body_paragraphs:
            part._blob = tostring(root, encoding="UTF-8", xml_declaration=True, standalone=True)


def check_uniform_formatting(document, fix=False, cover=None):
    formatting = DocumentFormatting(document)
    findings = []
    for paragraph, location in document_paragraphs(document, fix, cover):
        properties = formatting.paragraph_properties(paragraph)
        for side, parameter in (("before", "space_before"), ("after", "space_after")):
            auto = word_property_value(properties, "spacing", (side + "Autospacing",))
            unit, value = find_word_attribute(properties, "spacing", (side + "Lines", side))
            actual = None
            if auto in {"1", "on", "true"}:
                actual = "Автоматический интервал"
            elif value and int(value):
                if unit.endswith("Lines"):
                    actual = format_measurement(int(value) / 100, " строки")
                else:
                    actual = format_measurement(int(value) / 20, " пт")
            if actual:
                findings.append(issue(parameter, "0 пт", actual, location))
            if fix:
                spacing = paragraph._p.get_or_add_pPr().get_or_add_spacing()
                for attr in (side, side + "Lines", side + "Autospacing"):
                    spacing.set(qn(f"w:{attr}"), "0")

        colors = set()
        for node in paragraph._p.xpath(".//w:r[w:t or w:instrText or w:fldChar]"):
            if next(node.iterancestors(qn("w:p")), None) is not paragraph._p:
                continue
            run = Run(node, paragraph)
            color = formatting.color(formatting.run_properties(paragraph, run))
            if color != "Черный":
                colors.add(color)
            if fix:
                run.font.color.rgb = RGBColor(0, 0, 0)
                element = run._r.rPr.find(qn("w:color"))
                for attr in ("themeColor", "themeTint", "themeShade"):
                    element.attrib.pop(qn(f"w:{attr}"), None)
        if colors:
            findings.append(issue("text_color", "Черный", ", ".join(sorted(colors)), location))
    return findings


def check_paragraph(formatting, paragraph, role, rule, location, fix):
    findings = check_paragraph_layout(formatting, paragraph, role, rule, location, fix)
    if role != "figure":
        findings.extend(check_text_formatting(formatting, paragraph, role, rule, location, fix))
    return findings


def check_paragraph_layout(formatting, paragraph, role, rule, location, fix):
    findings = []
    properties = formatting.paragraph_properties(paragraph)
    paragraph_format = paragraph.paragraph_format
    is_listing = role == "code"
    indent = 1.25 if is_listing else rule.first_line_indent
    if role in {"figure", "figure_caption", "table_caption", "table", "structural_heading"}:
        indent = 0
    actual_indent = formatting.indent(properties)
    if not same_value(actual_indent, indent):
        key = "code_first_line_indent" if is_listing else "first_line_indent"
        findings.append(issue(key, format_measurement(indent, " см"), format_measurement(actual_indent, " см"), location))
        if fix:
            paragraph_format.first_line_indent = Cm(indent)
            indentation = paragraph._p.pPr.find(qn("w:ind"))
            for name in ("firstLineChars", "hangingChars"):
                indentation.attrib.pop(qn(f"w:{name}"), None)

    expected_alignment, word_alignment = {
        "figure": ("center", WD_ALIGN_PARAGRAPH.CENTER),
        "figure_caption": ("center", WD_ALIGN_PARAGRAPH.CENTER),
        "table_caption": ("left", WD_ALIGN_PARAGRAPH.LEFT),
        "structural_heading": ("center", WD_ALIGN_PARAGRAPH.CENTER),
    }.get(role, ("both", WD_ALIGN_PARAGRAPH.JUSTIFY))
    actual_alignment = word_property_value(properties, "jc")
    actual_label = ALIGNMENTS.get(actual_alignment, actual_alignment)
    expected_label = ALIGNMENTS[expected_alignment]
    if actual_label != expected_label:
        findings.append(issue("alignment", expected_label, actual_label, location))
        if fix:
            paragraph_format.alignment = word_alignment

    if role == "figure":
        return findings

    actual_spacing = formatting.spacing(properties)
    spacing = 1.0 if is_listing else rule.line_spacing
    if not same_value(actual_spacing, spacing):
        key = "code_line_spacing" if is_listing else "line_spacing"
        findings.append(issue(key, format_measurement(spacing), format_measurement(actual_spacing), location))
        if fix:
            paragraph_format.line_spacing = float(spacing)
    return findings


def check_text_formatting(formatting, paragraph, role, rule, location, fix):
    is_heading = role in HEADING_ROLES
    if role == "code":
        expected_name, expected_size = "Courier New", max(1, rule.font_size - 1)
        font_key, size_key = "code_font_name", "code_font_size"
    elif is_heading:
        expected_name, expected_size = rule.heading_font_name, rule.heading_font_size
        font_key, size_key = "heading_font_name", "heading_font_size"
    else:
        expected_name, expected_size = rule.font_name, rule.font_size
        font_key, size_key = "font_name", "font_size"
    mismatches = defaultdict(set)
    for run in text_runs(paragraph):
        run_properties = formatting.run_properties(paragraph, run)
        actual_name = formatting.font(run_properties)
        size = word_property_value(run_properties, "sz")
        actual_size = int(size) / 2 if size is not None else None
        bold = has_bold_formatting(run_properties)
        if not same_value(actual_name, expected_name):
            mismatches[font_key].add((expected_name, format_measurement(actual_name)))
            if fix:
                run.font.name = expected_name
                fonts = run._r.rPr.find(qn("w:rFonts"))
                for name in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
                    fonts.attrib.pop(qn(f"w:{name}"), None)
        if not same_value(actual_size, expected_size):
            mismatches[size_key].add((format_measurement(expected_size, " пт"), format_measurement(actual_size, " пт")))
            if fix:
                run.font.size = Pt(expected_size)
        if is_heading and not bold:
            mismatches["heading_bold"].add(("Полужирный", "Обычный"))
            if fix:
                run.bold = True
    findings = []
    for parameter, values in mismatches.items():
        expected = next(iter(values))[0]
        actual = ", ".join(sorted({pair[1] for pair in values}))
        findings.append(issue(parameter, expected, actual, location))
    return findings


class HeadingNumbers:
    def __init__(self, document):
        self.formatting = DocumentFormatting(document)
        self.counts = {}
        try:
            self.numbering = document.part.numbering_part.element
        except NotImplementedError:
            self.numbering = None

    def numbering_properties(self, block):
        properties = self.formatting.paragraph_properties(block.element)
        return [prop.find(qn("w:numPr")) for prop in properties if prop is not None]

    def has_word_number(self, block):
        return word_property_value(self.numbering_properties(block), "numId") not in (None, "0")

    def read(self, block):
        if block.explicit_number:
            return block.explicit_number[1] + block.explicit_number[2]
        if self.numbering is None:
            return None
        properties = self.numbering_properties(block)
        num_id = word_property_value(properties, "numId")
        if num_id in (None, "0"):
            return None
        level = int(word_property_value(properties, "ilvl") or block.level - 1)
        if not 0 <= level < 9:
            return None
        instance = next((n for n in self.numbering.num_lst if str(n.numId) == num_id), None)
        if instance is None:
            return None
        abstract_id = str(instance.abstractNumId.val)
        abstract = next((node for node in self.numbering.findall(qn("w:abstractNum"))
                         if node.get(qn("w:abstractNumId")) == abstract_id), None)
        if abstract is None:
            return None
        levels = {int(node.get(qn("w:ilvl"))): node for node in abstract.findall(qn("w:lvl"))}
        overrides = {int(node.get(qn("w:ilvl"))): node for node in instance.findall(qn("w:lvlOverride"))}
        for key, override in overrides.items():
            replacement = override.find(qn("w:lvl"))
            if replacement is not None:
                levels[key] = replacement
        if level not in levels or word_property_value([levels[level]], "numFmt") != "decimal":
            return None
        template = word_property_value([levels[level]], "lvlText")
        if not template:
            return None
        counts = self.counts.setdefault(num_id, [None] * 9)
        for depth in range(level + 1):
            if counts[depth] is None:
                counts[depth] = int(word_property_value([overrides.get(depth)], "startOverride") or
                                    word_property_value([levels.get(depth)], "start") or 1)
            elif depth == level:
                counts[depth] += 1
        counts[level + 1:] = [None] * (8 - level)
        return re.sub(r"%([1-9])", lambda token: str(counts[int(token[1]) - 1] or 0), template)


def rewrite_heading_text(paragraph, replacement, *, replace_title=False):
    nodes = paragraph._p.xpath("./w:r/w:t | ./w:r/w:tab | ./w:hyperlink/w:r/w:t | ./w:hyperlink/w:r/w:tab")
    parts = [(node, "\t" if node.tag == qn("w:tab") else node.text or "") for node in nodes]
    raw = "".join(text for _, text in parts)
    trimmed = raw.lstrip()
    prefix = HEADING.match(trimmed)
    length = len(raw) if replace_title else len(raw) - len(trimmed) + (prefix.start(3) if prefix else 0)
    first_text = next((node for node, _ in parts if node.tag == qn("w:t")), None)
    if first_text is None:
        paragraph.add_run(replacement)
        return
    for node, text in parts:
        if length <= 0:
            break
        if node.tag == qn("w:tab"):
            node.getparent().remove(node)
        else:
            node.text = text[length:]
            node.set(qn("xml:space"), "preserve")
        length -= len(text)
    first_text.text = replacement + (first_text.text or "")
    first_text.set(qn("xml:space"), "preserve")


def check_headings(document, blocks, fix=False):
    findings = []
    numbers = HeadingNumbers(document)
    counters = [0] * 9
    numbered = []
    normalize_word_numbers = False
    objective = required_sections(blocks)["objective"].heading
    started = False
    for block in blocks:
        if block.role not in HEADING_ROLES:
            continue
        actual = numbers.read(block)
        word_numbered = numbers.has_word_number(block)
        if block.role == "conclusions":
            title = block.explicit_number[3] if block.explicit_number else block.text
            if title != REQUIRED_TITLES["conclusions"]:
                findings.append(issue("section_title", REQUIRED_TITLES["conclusions"], title, block.location))
            if actual or word_numbered:
                findings.append(issue("heading_number", "Без номера", actual or "Автонумерация Word", block.location))
                normalize_word_numbers |= word_numbered
            if fix:
                if block.explicit_number or title != REQUIRED_TITLES["conclusions"]:
                    rewrite_heading_text(block.element, REQUIRED_TITLES["conclusions"], replace_title=True)
                if word_numbered:
                    block.element._p.get_or_add_pPr().get_or_add_numPr().get_or_add_numId().val = 0
            continue

        if block is objective:
            started = True
        if not started:
            if objective is not None and (actual or word_numbered):
                findings.append(issue("heading_number", "Без номера до цели работы",
                                      actual or "Автонумерация Word", block.location))
                normalize_word_numbers |= word_numbered
                if fix:
                    if block.explicit_number:
                        rewrite_heading_text(block.element, "")
                        set_outline_level(block.element, block.level or 1)
                    if word_numbered:
                        block.element._p.get_or_add_pPr().get_or_add_numPr().get_or_add_numId().val = 0
            continue

        requested = max(1, min(block.level or 1, 9))
        level = next((i + 1 for i, count in enumerate(counters[:requested - 1]) if not count), requested)
        counters[level - 1] += 1
        counters[level:] = [0] * (9 - level)
        expected = ".".join(str(number) for number in counters[:level])
        duplicate_number = word_numbered and block.explicit_number is not None
        wrong_number = actual != expected or duplicate_number or level != requested
        if wrong_number:
            actual_label = "Ручной номер и автонумерация Word" if duplicate_number else actual or "Номер отсутствует"
            if level != requested:
                actual_label = f"Пропущен родительский уровень. {actual_label}"
            findings.append(issue("heading_number", expected, actual_label, block.location))
            normalize_word_numbers = True
        numbered.append((block, expected, level, wrong_number, word_numbered))

    if fix and normalize_word_numbers:
        for block, expected, level, wrong_number, word_numbered in numbered:
            if wrong_number or word_numbered:
                rewrite_heading_text(block.element, expected + " ")
            if word_numbered:
                block.element._p.get_or_add_pPr().get_or_add_numPr().get_or_add_numId().val = 0
            if level != block.level:
                set_outline_level(block.element, level)
                block.level = level
    return findings


def check_objects(blocks):
    findings = []
    object_numbers = {"figure": {}, "table": {}}
    counts = {"figure": 0, "table": 0}
    assigned_captions = set()
    references = set()

    for index, block in enumerate(blocks):
        if block.role not in counts:
            continue
        kind = block.role
        counts[kind] += 1
        label = "Рисунок" if kind == "figure" else "Таблица"
        expected = counts[kind]
        near = index + (1 if kind == "figure" else -1)
        caption = blocks[near] if 0 <= near < len(blocks) else None
        if caption is None or caption.role != f"{kind}_caption":
            findings.append(issue("caption_missing", f"{label} {expected} – Название", "Подпись отсутствует", block.location))
            continue

        assigned_captions.add(caption.number)
        match = CAPTION.match(caption.text)
        actual = int(match[2]) if match and match[2] else None
        if actual != expected or not CAPTION_FORMAT.match(caption.text):
            findings.append(issue("caption_number", f"{label} {expected} – Название", caption.text[:160], caption.location))
        if actual is not None:
            if actual in object_numbers[kind]:
                findings.append(issue("caption_duplicate", f"Уникальный номер {expected}", str(actual), caption.location))
            object_numbers[kind].setdefault(actual, block.location)

    for block in blocks:
        if block.role.endswith("_caption") and block.number not in assigned_captions:
            expected = "Под рисунком" if block.role == "figure_caption" else "Над таблицей"
            findings.append(issue("caption_position", expected, "Рядом нет соответствующего объекта", block.location))
        if block.role not in {"body", "table"}:
            continue
        elements = (p.text for p in paragraphs_in_table(block.element)) if block.role == "table" else (block.text,)
        for text in elements:
            for match in REFERENCE.finditer(text):
                kind = "figure" if match[1].casefold().startswith("рис") else "table"
                number = int(match[2])
                prefix = "рис." if kind == "figure" else "табл."
                expected = f"({prefix} {number})"
                surrounding = text[max(0, match.start() - 1):match.end() + 1]
                surrounding = surrounding.replace("\xa0", " ")
                if surrounding != expected:
                    findings.append(issue("reference_format", expected, surrounding.strip(), block.location))
                else:
                    references.add((kind, number))
                if number not in object_numbers[kind]:
                    findings.append(issue("reference_target", "Ссылка на существующий объект", expected, block.location))

    for kind, numbers in object_numbers.items():
        for number, location in numbers.items():
            if (kind, number) not in references:
                prefix = "рис." if kind == "figure" else "табл."
                findings.append(issue("reference_missing", f"({prefix} {number})", "Ссылка отсутствует", location))
    return findings


def check_findings(document, blocks, rule, cover):
    findings = check_document_formatting(document, blocks, rule, skip_cover_section=bool(cover and cover.section_break))
    findings += check_headings(document, blocks) + check_objects(blocks)
    for key, section in required_sections(blocks).items():
        if not section.text:
            actual = "Текст раздела отсутствует" if section.heading else "Раздел отсутствует"
            location = section.heading.location if section.heading else "Структура отчета"
            findings.append(issue("required_section", REQUIRED_TITLES[key], actual, location))
    for left, right, blanks, expected in section_gaps(blocks):
        if len(blanks) != expected:
            location = f"После блока {left.number}"
            if right:
                location += f", перед блоком {right.number}"
            actual = str(len(blanks)) if blanks else "Пустой абзац отсутствует"
            expected_label = "Один пустой абзац" if expected else "Без пустого абзаца"
            findings.append(issue("section_spacing", expected_label, actual, location))
    return findings


def check_document(path: Path, rule: Rule, has_title_page: bool | None = None) -> list[dict]:
    document = open_document(path)
    cover = find_cover(document, has_title_page)
    blocks = read_blocks(document, cover.first_body_block if cover else 1)
    resolved = resolve_uncertain(blocks)
    findings = check_findings(document, resolved, rule, cover)
    if resolved is blocks:
        baseline = findings
    else:
        baseline = check_findings(document, blocks, rule, cover)
    # Compare complete findings because a role may affect numbering and references in other blocks.
    baseline_keys = {tuple(item.values()) for item in baseline}
    for item in findings:
        item["llm_assisted"] = tuple(item.values()) not in baseline_keys
    findings.extend({**item, "llm_assisted": False} for item in check_uniform_formatting(document, cover=cover))

    problem = page_number_problem(document, cover)
    if problem:
        expected = "По центру снизу, без номера на титульном листе, далее с 2" if cover else "По центру снизу, начиная с 1"
        findings.append({**issue("page_number", expected, problem, "Колонтитулы"), "llm_assisted": False})
    return findings


def format_document(path: Path, rule: Rule, has_title_page: bool | None = None) -> FormattedDocument:
    document = open_document(path)
    cover = find_cover(document, has_title_page)
    blocks = resolve_uncertain(read_blocks(document, cover.first_body_block if cover else 1))
    split_cover(document, cover)
    missing_sections = fill_required_sections(document, blocks)
    check_headings(document, blocks, fix=True)
    check_document_formatting(document, blocks, rule, fix=True, skip_cover_section=bool(cover))
    fix_section_gaps(blocks, rule.line_spacing)
    apply_page_numbers(document, cover)
    check_uniform_formatting(document, fix=True, cover=cover)
    with NamedTemporaryFile(prefix="formatted-", suffix=".docx", delete=False) as output:
        result = Path(output.name)
        try:
            document.save(output)
        except BaseException:
            result.unlink(missing_ok=True)
            raise
    return FormattedDocument(path=result, missing_sections=missing_sections)
