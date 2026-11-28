"""Cover-page boundaries and page-number fields in Word documents."""

import re
from copy import deepcopy
from dataclasses import dataclass

from docx.enum.section import WD_SECTION_START
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph

from .word_structure import heading_name, style_chain


COVER_MARKERS = re.compile(
    r"министерство|университет|\bгуап\b|кафедра|работу выполнил|"
    r"преподаватель|руководитель|факультет|пояснительная записка|проверил",
    re.I,
)
BODY_START = re.compile(r"^(?:содержание|оглавление|введение|цель работы|цели и задачи)\s*$", re.I)
CITY_YEAR = re.compile(r"^[А-Яа-яЁё][А-Яа-яЁё. –-]+[, ]+\s*20\d{2}\s*(?:г\.?)?$")
PAGE_FIELD = re.compile(r"^\s*PAGE(?:\s|$)", re.I)


class CoverBoundaryNotFound(ValueError):
    pass


@dataclass
class Cover:
    first_body_block: int
    section_break: bool = False
    page_break: object | None = None
    break_paragraph: Paragraph | None = None
    before_heading: bool = False


def has_page_break_before(paragraph):
    formats = (paragraph.paragraph_format, *(style.paragraph_format for style in style_chain(paragraph.style)))
    return next((fmt.page_break_before for fmt in formats if fmt.page_break_before is not None), False)


def cover_at_explicit_page_break(paragraph: Paragraph, block_number: int) -> tuple[Cover | None, bool]:
    page_breaks = paragraph._p.xpath(".//w:br[@w:type='page']")
    if not page_breaks:
        return None, True
    page_break = page_breaks[0]
    content = paragraph._p.xpath(".//w:t | .//w:br[@w:type='page'] | .//w:drawing | .//w:pict")
    break_index = content.index(page_break)
    if break_index == 0 and block_number > 1:
        first_body_block = block_number if len(content) > 1 else block_number + 1
    elif break_index > 0 and break_index == len(content) - 1:
        first_body_block = block_number + 1
    else:
        return None, True
    return Cover(first_body_block, page_break=page_break, break_paragraph=paragraph), break_index > 0


def find_cover(document, override=None):
    if override is False:
        return None

    elements = list(document.iter_inner_content())
    markers = set()
    title_style = False
    city_end = None
    boundary = None
    first_section_found = False
    for index, element in enumerate(elements, 1):
        if not isinstance(element, Paragraph):
            for text in element._tbl.xpath(".//w:t/text()"):
                markers.update(match.casefold() for match in COVER_MARKERS.findall(text))
            continue
        if index > 1 and has_page_break_before(element):
            boundary = Cover(index, before_heading=True)
            break
        text = element.text.strip()
        if BODY_START.fullmatch(heading_name(text)):
            if index > 1 and (override or len(markers) >= 2):
                boundary = Cover(index)
                break
            if override is None:
                return None

        explicit_boundary, include_cover_markers = cover_at_explicit_page_break(element, index)
        if include_cover_markers:
            markers.update(match.casefold() for match in COVER_MARKERS.findall(text))
            title_style |= element.style.name.casefold() in {"title", "название"}
        if explicit_boundary is not None:
            boundary = explicit_boundary
            break
        if CITY_YEAR.fullmatch(text):
            city_end = index + 1
        section_end = element._p.xpath("./w:pPr/w:sectPr")
        if section_end and not first_section_found:
            first_section_found = True
            if len(document.sections) > 1 and document.sections[1].start_type != WD_SECTION_START.CONTINUOUS:
                boundary = Cover(index + 1, section_break=True)
                break

    if override is None and len(markers) < 2 and not (title_style and (boundary or city_end)):
        return None
    if boundary is not None:
        return boundary
    if city_end is not None and city_end <= len(elements):
        return Cover(city_end)
    raise CoverBoundaryNotFound("Title page boundary not found")


def split_cover(document, cover):
    if cover is None or cover.section_break:
        return
    elements = list(document.iter_inner_content())
    if cover.first_body_block == len(elements) + 1 and cover.page_break is not None:
        elements.append(document.add_paragraph())
    if cover.first_body_block > len(elements):
        raise CoverBoundaryNotFound("Title page boundary not found")
    first_body = elements[cover.first_body_block - 1]
    node = first_body._p if isinstance(first_body, Paragraph) else first_body._tbl
    section = document.sections[0]._sectPr
    cover_section = deepcopy(section)
    marker = cover.break_paragraph
    if cover.page_break is not None:
        cover.page_break.getparent().remove(cover.page_break)
    if marker is None or marker._p is node:
        paragraph = OxmlElement("w:p")
        node.addprevious(paragraph)
        marker = Paragraph(paragraph, document)
        cover.first_body_block += 1
    if cover.before_heading:
        first_body.paragraph_format.page_break_before = False
    marker._p.get_or_add_pPr().append(cover_section)
    section.start_type = WD_SECTION_START.NEW_PAGE
    cover.section_break = True


def story_part(story):
    while story is not None and story.is_linked_to_previous:
        story = story._prior_headerfooter
    return story._definition if story is not None else None


def cover_story_parts(document, cover):
    if cover is None:
        return set()
    section = document.sections[0]
    names = active_stories(section, odd_even=True)
    parts = {story_part(getattr(section, name)) for name in names}
    parts.discard(None)
    return parts


def page_fields(root):
    for paragraph in root.xpath(".//w:p"):
        for field in paragraph.xpath(".//w:fldSimple"):
            if PAGE_FIELD.match(field.get(qn("w:instr"), "")):
                yield paragraph, [field]
        stack = []
        for node in paragraph.xpath(".//w:r/*"):
            if node.tag == qn("w:rPr"):
                continue
            field_type = node.get(qn("w:fldCharType")) if node.tag == qn("w:fldChar") else None
            if field_type == "begin":
                stack.append(([], []))
            for _, nodes in stack:
                nodes.append(node)
            if stack and node.tag == qn("w:instrText"):
                stack[-1][0].append(node.text or "")
            if stack and field_type == "end":
                instruction, nodes = stack.pop()
                if PAGE_FIELD.match("".join(instruction)):
                    yield paragraph, nodes


def active_stories(section, odd_even, first=True):
    names = ("header", "footer")
    if odd_even:
        names += ("even_page_header", "even_page_footer")
    if first and section.different_first_page_header_footer:
        names += ("first_page_header", "first_page_footer")
    return names


def page_number_problem(document, cover):
    odd_even = document.settings.odd_and_even_pages_header_footer
    for index, section in enumerate(document.sections):
        if cover and cover.section_break and index == 0:
            continue
        page_type = section._sectPr.find(qn("w:pgNumType"))
        start = page_type.get(qn("w:start")) if page_type is not None else None
        fmt = page_type.get(qn("w:fmt")) if page_type is not None else None
        allowed_start = {None, "1"} if index == 0 else {None}
        if cover and cover.section_break and index == 1:
            allowed_start.add("2")
        if start not in allowed_start or fmt not in {None, "decimal"}:
            return "Нумерация сбрасывается или использует другой формат"
        names = active_stories(section, odd_even)
        for name in names:
            part = story_part(getattr(section, name))
            fields = list(page_fields(part.element)) if part is not None else []
            if cover and index == 0 and name.startswith("first_page_"):
                continue
            if cover and index == 0 and not section.different_first_page_header_footer:
                return "Первая страница не выделена для скрытия номера"
            if name.endswith("header") and fields:
                return "Номер страницы находится в верхнем колонтитуле"
            if name.endswith("footer"):
                if len(fields) != 1:
                    return "В нижнем колонтитуле должен быть один номер страницы"
                paragraph = Paragraph(fields[0][0], getattr(section, name))
                alignment = paragraph.alignment
                if alignment is None:
                    alignment = next((style.paragraph_format.alignment for style in style_chain(paragraph.style)
                                      if style.paragraph_format.alignment is not None), None)
                if alignment != WD_ALIGN_PARAGRAPH.CENTER:
                    return "Номер страницы не расположен по центру"
    return None


def clone_story(story, source, *, header=False):
    if header:
        target, relationship_id = story._document_part.add_header_part()
        reference = story._sectPr.get_headerReference(story._hdrftr_index)
        add_reference = story._sectPr.add_headerReference
    else:
        target, relationship_id = story._document_part.add_footer_part()
        reference = story._sectPr.get_footerReference(story._hdrftr_index)
        add_reference = story._sectPr.add_footerReference
    if reference is None:
        add_reference(story._hdrftr_index, relationship_id)
    else:
        reference.rId = relationship_id
    if source is not None:
        relationships = {
            rel.rId: target.relate_to(
                rel.target_ref if rel.is_external else rel.target_part, rel.reltype, rel.is_external,
            )
            for rel in source.rels.values()
        }
        for element in list(target.element):
            target.element.remove(element)
        for element in source.element:
            copy = deepcopy(element)
            for child in copy.iter():
                for key, value in list(child.attrib.items()):
                    if key.startswith("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}") and value in relationships:
                        child.set(key, relationships[value])
            target.element.append(copy)
    return target


def append_page_number(footer, part):
    paragraph = next((p for p in part.element.xpath("./w:p") if not p.xpath(".//w:t | .//w:drawing | .//w:pict | .//w:fldSimple | .//w:fldChar")), None)
    paragraph = Paragraph(paragraph, footer) if paragraph is not None else footer.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    formatting = paragraph.paragraph_format
    formatting.first_line_indent = formatting.left_indent = formatting.right_indent = 0
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), " PAGE ")
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "1"
    run.append(text)
    field.append(run)
    paragraph._p.append(field)


def apply_page_numbers(document, cover):
    odd_even = document.settings.odd_and_even_pages_header_footer
    protected = cover_story_parts(document, cover)
    for rel in document.part.rels.values():
        if rel.is_external or rel.reltype.rsplit("/", 1)[-1] not in {"header", "footer"} or rel.target_part in protected:
            continue
        remove_page_fields(rel.target_part)

    sections = document.sections
    for section in sections[1 if cover else 0:]:
        for numbering in section._sectPr.findall(qn("w:pgNumType")):
            section._sectPr.remove(numbering)
    if cover:
        cover_numbers = sections[0]._sectPr.find(qn("w:pgNumType"))
        if len(sections) > 1 and cover_numbers is not None and cover_numbers.get(qn("w:start")) not in (None, "1"):
            numbering = OxmlElement("w:pgNumType")
            numbering.set(qn("w:start"), "2")
            sections[1]._sectPr.insert_element_before(numbering, "w:cols", "w:formProt", "w:vAlign",
                                                      "w:noEndnote", "w:titlePg", "w:textDirection",
                                                      "w:bidi", "w:rtlGutter", "w:docGrid", "w:sectPrChange")

    numbered = set()
    for index, section in enumerate(sections):
        if cover and index == 0:
            continue
        for name in active_stories(section, odd_even):
            story = getattr(section, name)
            part = story_part(story)
            if name.endswith("header"):
                if part in protected and any(page_fields(part.element)):
                    remove_page_fields(clone_story(story, part, header=True))
                continue
            if part is None or part in protected:
                part = clone_story(story, part)
                remove_page_fields(part)
            if part not in numbered:
                append_page_number(story, part)
                numbered.add(part)


def remove_page_fields(part):
    for _, nodes in page_fields(part.element):
        for node in nodes:
            if node.getparent() is not None:
                node.getparent().remove(node)
