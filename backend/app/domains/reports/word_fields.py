"""Read cached results of simple and complex Word fields without evaluating them."""

from dataclasses import dataclass, field

from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph

from .word_structure import paragraphs_in_table


@dataclass
class WordField:
    instruction: str = ''
    result: str = ''
    location: str = ''
    separated: bool = False
    paragraphs: list = field(default_factory=list)

    @property
    def command(self):
        parts = self.instruction.strip().split()
        return parts[0].upper() if parts else ''


def read_fields(blocks):
    fields, stack = [], []
    toc_paragraphs = set()
    bookmarks = {}
    locations = {}
    def visit(node, location, paragraph):
        if node.tag == qn('w:bookmarkStart'):
            name = node.get(qn('w:name'))
            if name:
                bookmarks[name] = location
        if node.tag == qn('w:fldSimple'):
            simple = WordField(instruction=node.get(qn('w:instr'), ''), location=location, separated=True)
            stack.append(simple)
            for child in node:
                visit(child, location, paragraph)
            if stack and stack[-1] is simple:
                stack.pop()
                fields.append(simple)
            return
        if node.tag == qn('w:fldChar'):
            kind = node.get(qn('w:fldCharType'))
            if kind == 'begin':
                stack.append(WordField(location=location))
            elif kind == 'separate' and stack:
                stack[-1].separated = True
            elif kind == 'end' and stack:
                fields.append(stack.pop())
        elif node.tag == qn('w:instrText') and stack:
            stack[-1].instruction += node.text or ''
        elif node.tag == qn('w:t'):
            for current in stack:
                if current.separated:
                    current.result += node.text or ''
        for current in stack:
            if paragraph not in current.paragraphs:
                current.paragraphs.append(paragraph)
            if current.command == 'TOC':
                toc_paragraphs.add(paragraph)
        for child in node:
            visit(child, location, paragraph)

    for block in blocks:
        paragraphs = [(block.element, block.location)] if isinstance(block.element, Paragraph) else [
            (p, f'{block.location}, абзац таблицы {i}') for i, p in enumerate(paragraphs_in_table(block.element), 1)]
        for paragraph, location in paragraphs:
            locations[paragraph._p] = location
            visit(paragraph._p, location, paragraph._p)
    for current in stack:
        fields.append(current)
    return fields, toc_paragraphs, bookmarks, locations
