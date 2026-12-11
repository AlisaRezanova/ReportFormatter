import asyncio

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.deps import get_current_user, get_download_user
from .fixes import manual_requirement
from .word_structure import read_blocks, paragraphs_in_table
from .operations import check_contents, format_contents
from app.domains.reports import service
from app.domains.rules.router import get_visible_rule
from app.domains.folders.router import lock_folder_tree, owned_folder
from app.models import Issue, Report, ReportStatus, User
from app.schemas import IssueRead, IssueWrite, ReportRead, ReportUpdate


router = APIRouter(prefix='/reports', tags=['reports'])
DOCX_TYPE = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'


async def get_owned_report(
    db: AsyncSession, report_id: int, user: User, *, lock: bool = False
) -> Report:
    query = select(Report).where(Report.id == report_id, Report.owner_id == user.id)
    if lock:
        query = query.with_for_update()
    report = await db.scalar(query)
    if report is None:
        raise HTTPException(status_code=404, detail='Report not found')
    return report


def get_source(report: Report):
    path = service.upload_path(report.id)
    if not path.is_file():
        raise HTTPException(status_code=404, detail='File not found')
    return path


def pdf_response(data: bytes) -> Response:
    return Response(data, media_type='application/pdf', headers={'Cache-Control': 'no-store'})


@router.post('/preview', response_class=Response)
async def preview_document(file: UploadFile, user: User = Depends(get_current_user)):
    if not (file.filename or '').lower().endswith('.docx'):
        raise HTTPException(status_code=400, detail='Only .docx files are supported')
    try:
        return pdf_response(await service.preview_upload(file, user.id))
    except service.InvalidDocument as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except service.PreviewUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get('', response_model=list[ReportRead])
async def list_reports(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    query = (
        select(Report)
        .where(Report.owner_id == user.id)
        .order_by(Report.created_at.desc(), Report.id.desc())
    )
    return (await db.scalars(query)).all()


@router.post('', response_model=ReportRead, status_code=201)
async def create_report(
    file: UploadFile,
    rule_id: int = Form(...),
    has_title_page: bool | None = Form(None),
    folder_id: int | None = Form(None),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    filename = (file.filename or '').replace(chr(92), '/').rsplit('/', 1)[-1].strip()
    if not filename.lower().endswith('.docx'):
        raise HTTPException(status_code=400, detail='Only .docx files are supported')

    await lock_folder_tree(db, user)
    await owned_folder(db, folder_id, user)
    rule = await get_visible_rule(db, rule_id, user)
    report = Report(
        owner_id=user.id, rule=rule, filename=filename, has_title_page=has_title_page, folder_id=folder_id, issues=[],
    )
    db.add(report)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail='The rule or account no longer exists')

    report_id = report.id
    try:
        await service.save_upload(report_id, file, user.id)
        await db.commit()
    except service.InvalidDocument as exc:
        service.delete_upload(report_id)
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except BaseException:
        service.delete_upload(report_id)
        raise
    return report


@router.get('/{report_id}', response_model=ReportRead)
async def get_report(
    report_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return await get_owned_report(db, report_id, user)


@router.patch('/{report_id}', response_model=ReportRead)
async def update_report(
    report_id: int,
    data: ReportUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if 'folder_id' in data.model_fields_set:
        await lock_folder_tree(db, user)
        await owned_folder(db, data.folder_id, user)
    report = await get_owned_report(db, report_id, user, lock=True)
    if 'folder_id' in data.model_fields_set:
        report.folder_id = data.folder_id
    if data.filename is not None:
        report.filename = data.filename
    if 'has_title_page' in data.model_fields_set and report.has_title_page != data.has_title_page:
        report.has_title_page = data.has_title_page
        report.issues = [issue for issue in report.issues if not issue.automatic]
        report.status = ReportStatus.UPLOADED
        report.formatted_version = None
        report.excluded_fixes = None
    await db.commit()
    return report


@router.get('/{report_id}/file')
async def get_report_file(
    report_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    report = await get_owned_report(db, report_id, user)
    return FileResponse(get_source(report), filename=report.filename, media_type=DOCX_TYPE)


@router.get('/{report_id}/preview', response_class=Response)
async def get_report_preview(
    report_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    report = await get_owned_report(db, report_id, user, lock=True)
    source = get_source(report)
    try:
        return pdf_response(await asyncio.to_thread(service.get_report_pdf, source, user.id))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail='File not found') from exc
    except service.InvalidDocument as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except service.PreviewUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post('/{report_id}/check', response_model=ReportRead)
async def check_report(
    report_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    report = await get_owned_report(db, report_id, user, lock=True)
    try:
        await check_contents(db, report)
    except (service.InvalidDocument, service.CoverBoundaryNotFound) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return report


@router.post('/{report_id}/format')
async def format_report(
    report_id: int,
    metadata_only: bool = False,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    report = await get_owned_report(db, report_id, user, lock=True)
    try:
        result = await format_contents(db, report)
    except (service.InvalidDocument, service.CoverBoundaryNotFound) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if metadata_only:
        return {"missingSections": result.missing_sections}
    return FileResponse(
        result.path, filename=report.filename, media_type=DOCX_TYPE,
        headers={'X-Report-Missing-Sections': ','.join(result.missing_sections)} if result.missing_sections else None,
    )


@router.get('/{report_id}/formatted')
async def download_formatted(report_id: int, pdf: bool = False, db: AsyncSession = Depends(get_db), user: User = Depends(get_download_user)):
    report = await get_owned_report(db, report_id, user, lock=True)
    path = service.formatted_path(report.id, report.formatted_version) if report.formatted_version else None
    if path is None or not path.is_file():
        raise HTTPException(404, 'Исправленная копия не найдена. Сформируйте ее заново')
    if pdf:
        try:
            data = await asyncio.to_thread(service.get_report_pdf, path, user.id)
        except (service.InvalidDocument, service.PreviewUnavailable) as exc:
            raise HTTPException(503, 'Не удалось создать PDF. Исправленный DOCX доступен для скачивания') from exc
        return pdf_response(data)
    return FileResponse(path, filename='formatted_' + report.filename, media_type=DOCX_TYPE, headers={'Cache-Control': 'no-store'})


@router.delete('/{report_id}', status_code=204)
async def delete_report(
    report_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    report = await get_owned_report(db, report_id, user, lock=True)
    await db.delete(report)
    await db.commit()
    service.delete_upload(report_id)


async def get_report_issue(
    db: AsyncSession, report_id: int, issue_id: int, user: User
) -> Issue:
    query = (
        select(Issue)
        .join(Issue.report)
        .where(Issue.id == issue_id, Issue.report_id == report_id, Report.owner_id == user.id)
    )
    issue = await db.scalar(query)
    if issue is None:
        raise HTTPException(status_code=404, detail='Issue not found')
    return issue


@router.get('/{report_id}/issues', response_model=list[IssueRead])
async def list_issues(
    report_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    report = await get_owned_report(db, report_id, user)
    return report.issues


@router.get('/{report_id}/issues/{issue_id}', response_model=IssueRead)
async def get_issue(
    report_id: int,
    issue_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return await get_report_issue(db, report_id, issue_id, user)


def block_texts(path):
    texts = {}
    for block in read_blocks(service.open_document(path)):
        if block.role == 'table':
            for index, paragraph in enumerate(paragraphs_in_table(block.element), 1):
                if paragraph.text.strip():
                    texts[f'{block.location}, абзац таблицы {index}'] = paragraph.text.strip()[:120]
                    texts.setdefault(block.location, paragraph.text.strip()[:120])
        elif block.text:
            texts[block.location] = block.text[:120]
    return texts


@router.get('/{report_id}/blocks')
async def report_blocks(report_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    report = await get_owned_report(db, report_id, user)
    return await asyncio.to_thread(block_texts, get_source(report))


def change_fixes(report, issue=None):
    report.formatted_version = None
    if report.status == ReportStatus.FIXED:
        report.status = ReportStatus.CHECKED
    if issue and issue.automatic:
        expected = issue.expected if issue.parameter == 'required_section' else None
        report.excluded_fixes = [*(report.excluded_fixes or []), [issue.parameter, issue.location, expected]]


def validate_manual(data):
    try:
        manual_requirement(data.parameter, data.expected)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post('/{report_id}/issues', response_model=IssueRead, status_code=201)
async def create_issue(
    report_id: int,
    data: IssueWrite,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    report = await get_owned_report(db, report_id, user, lock=True)
    validate_manual(data)
    change_fixes(report)
    issue = Issue(report_id=report.id, **data.model_dump())
    db.add(issue)
    await db.commit()
    return issue


@router.put('/{report_id}/issues/{issue_id}', response_model=IssueRead)
async def update_issue(
    report_id: int,
    issue_id: int,
    data: IssueWrite,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    report = await get_owned_report(db, report_id, user, lock=True)
    issue = await get_report_issue(db, report_id, issue_id, user)
    validate_manual(data)
    change_fixes(report, issue)
    issue.automatic = False
    issue.llm_assisted = None
    issue.related = None
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(issue, field, value)
    await db.commit()
    return issue


@router.delete('/{report_id}/issues/{issue_id}', status_code=204)
async def delete_issue(
    report_id: int,
    issue_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    report = await get_owned_report(db, report_id, user, lock=True)
    issue = await get_report_issue(db, report_id, issue_id, user)
    change_fixes(report, issue)
    await db.delete(issue)
    await db.commit()


@router.get('/{report_id}/comparison')
async def compare_versions(report_id: int, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    """Read both artifacts without replacing the user's reviewed issue list."""
    report = await get_owned_report(db, report_id, user, lock=True)
    if not report.formatted_version:
        raise HTTPException(404, 'Сначала сформируйте исправленную копию')
    result = service.formatted_path(report.id, report.formatted_version)
    if not result.is_file():
        raise HTTPException(404, 'Исправленная копия не найдена')
    try:
        return await asyncio.to_thread(service.compare_documents, get_source(report), result,
                                       report.rule, report.has_title_page)
    except (service.InvalidDocument, service.CoverBoundaryNotFound) as exc:
        raise HTTPException(422, str(exc)) from exc
