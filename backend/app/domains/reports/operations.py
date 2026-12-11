"""Document operations shared by HTTP and MCP. The caller locks the report row."""

import asyncio
import shutil
from uuid import uuid4

from fastapi import HTTPException

from app.models import Issue, ReportStatus
from . import service
from .fixes import manual_requirement


def source_path(report):
    path = service.upload_path(report.id)
    if not path.is_file():
        raise HTTPException(404, 'File not found')
    return path


async def check_contents(db, report):
    items = await asyncio.to_thread(service.check_document, source_path(report), report.rule, report.has_title_page)
    manual = [issue for issue in report.issues if not issue.automatic]
    report.excluded_fixes = None
    report.formatted_version = None
    report.issues = manual + [Issue(automatic=True, **item) for item in items]
    report.status = ReportStatus.CHECKED
    await db.commit()
    return report


async def format_contents(db, report):
    manual = []
    for issue in sorted(report.issues, key=lambda row: row.id):
        if not issue.automatic:
            try:
                manual.append((manual_requirement(issue.parameter, issue.expected), issue.location))
            except ValueError as exc:
                raise HTTPException(422, f'{issue.parameter} – {exc}') from exc
    result = await asyncio.to_thread(
        service.format_document, source_path(report), report.rule, report.has_title_page,
        excluded=report.excluded_fixes, manual=manual,
    )
    version = uuid4().hex
    target = service.formatted_path(report.id, version)
    try:
        await asyncio.to_thread(shutil.copyfile, result.path, target)
        report.formatted_version = version
        report.status = ReportStatus.FIXED
        await db.commit()
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    finally:
        result.path.unlink(missing_ok=True)
    # Keep only the committed artifact. Clients download it without rerunning fixes.
    for old in target.parent.glob(f'{report.id}.*.formatted.docx'):
        if old != target:
            try:
                old.unlink(missing_ok=True)
                for preview in old.parent.glob(f'{old.stem}.*.preview.pdf'):
                    service.discard_cached_preview(preview)
            except OSError:
                service.logger.warning('Unable to remove an old formatted artifact')
    return service.FormattedDocument(path=target, missing_sections=result.missing_sections)
