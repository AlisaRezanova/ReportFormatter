import asyncio
import logging
import subprocess
from collections import OrderedDict
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from threading import BoundedSemaphore, Lock

from fastapi import UploadFile

from .word_format import MAX_DOCX_EXPANDED_BYTES, FormattedDocument, InvalidDocument, check_document, format_document, open_document
from .word_pages import CoverBoundaryNotFound


UPLOAD_DIR = Path('uploads')
CHUNK_SIZE = 1024 * 1024
PDF_WORKERS = BoundedSemaphore(2)
UPLOAD_PREVIEW_LIMIT = 4
UPLOAD_PREVIEW_MAX_BYTES = 8 * 1024 * 1024
upload_previews: OrderedDict[tuple[int, str], bytes] = OrderedDict()
upload_previews_lock = Lock()
logger = logging.getLogger(__name__)


class PreviewUnavailable(RuntimeError):
    pass


def upload_path(report_id: int) -> Path:
    return UPLOAD_DIR / f'{report_id}.docx'


async def save_upload(report_id: int, file: UploadFile, owner_id: int) -> Path:
    UPLOAD_DIR.mkdir(exist_ok=True)
    path = upload_path(report_id)
    digest = await write_upload(path, file)
    with upload_previews_lock:
        preview = upload_previews.get((owner_id, digest))
    if preview is not None:
        await asyncio.to_thread(save_preview, preview_path(path), preview)
    return path


async def write_upload(path: Path, file: UploadFile) -> str:
    written = 0
    digest = sha256()
    with path.open('wb') as out:
        while chunk := await file.read(CHUNK_SIZE):
            written += len(chunk)
            if written > MAX_DOCX_EXPANDED_BYTES:
                raise InvalidDocument("Document exceeds the processing limit")
            await asyncio.to_thread(out.write, chunk)
            digest.update(chunk)
    return digest.hexdigest()


def delete_upload(report_id: int) -> None:
    source = upload_path(report_id)
    source.unlink(missing_ok=True)
    for path in source.parent.glob(f'{source.stem}.*.preview.pdf'):
        path.unlink(missing_ok=True)
    for path in source.parent.glob(f'{report_id}.*.formatted.docx'):
        path.unlink(missing_ok=True)


def formatted_path(report_id: int, version: str) -> Path:
    return UPLOAD_DIR / f'{report_id}.{version}.formatted.docx'


def preview_path(source: Path) -> Path:
    stat = source.stat()
    version = f'{stat.st_ino:x}-{stat.st_size:x}-{stat.st_mtime_ns:x}-{stat.st_ctime_ns:x}'
    return source.with_name(f'{source.stem}.{version}.preview.pdf')


def discard_cached_preview(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logger.warning("Unable to remove cached report preview", exc_info=True)


def save_preview(path: Path, data: bytes) -> bool:
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, prefix='.preview-', delete=False) as file:
            temporary = Path(file.name)
            file.write(data)
        temporary.replace(path)
        return True
    except OSError:
        logger.warning("Unable to store cached report preview", exc_info=True)
        return False
    finally:
        if temporary is not None:
            discard_cached_preview(temporary)


def get_report_pdf(source: Path, owner_id: int) -> bytes:
    cached = preview_path(source)
    try:
        data = cached.read_bytes()
        if data.startswith(b'%PDF-'):
            return data
    except FileNotFoundError:
        pass
    except OSError:
        logger.warning("Unable to read cached report preview", exc_info=True)

    data = None
    with upload_previews_lock:
        has_uploaded_previews = bool(upload_previews)
    if has_uploaded_previews:
        with source.open('rb') as file:
            digest = sha256()
            while chunk := file.read(CHUNK_SIZE):
                digest.update(chunk)
        with upload_previews_lock:
            data = upload_previews.get((owner_id, digest.hexdigest()))
    if data is None:
        data = get_pdf_from_docx(source)
    if preview_path(source) == cached and save_preview(cached, data):
        for old in source.parent.glob(f'{source.stem}.*.preview.pdf'):
            # The original and corrected copies share a numeric report prefix.
            if old != cached and old.name.rsplit('.', 3)[0] == source.stem:
                discard_cached_preview(old)
    return data


def get_pdf_from_docx(path: Path) -> bytes:
    with PDF_WORKERS, TemporaryDirectory(prefix="reportformatter-preview-") as directory:
        open_document(path)
        workspace = Path(directory)
        pdf = workspace / f"{path.stem}.pdf"
        try:
            subprocess.run(
                [
                    'libreoffice', f"-env:UserInstallation={(workspace / 'profile').as_uri()}",
                    '--headless', '--norestore', '--convert-to', 'pdf:writer_pdf_Export',
                    '--outdir', directory, str(path.resolve()),
                ],
                check=True,
                capture_output=True,
                timeout=45,
            )
            data = pdf.read_bytes()
        except (OSError, subprocess.SubprocessError) as exc:
            raise PreviewUnavailable("PDF preview is unavailable") from exc
        if not data.startswith(b"%PDF-"):
            raise PreviewUnavailable("PDF preview is unavailable")
        return data


async def preview_upload(file: UploadFile, owner_id: int) -> bytes:
    with TemporaryDirectory(prefix="reportformatter-upload-") as directory:
        path = Path(directory) / "document.docx"
        digest = await write_upload(path, file)
        key = (owner_id, digest)
        with upload_previews_lock:
            cached = upload_previews.get(key)
            if cached is not None:
                upload_previews.move_to_end(key)
                return cached
        data = await asyncio.to_thread(get_pdf_from_docx, path)
        if len(data) <= UPLOAD_PREVIEW_MAX_BYTES:
            with upload_previews_lock:
                upload_previews[key] = data
                upload_previews.move_to_end(key)
                if len(upload_previews) > UPLOAD_PREVIEW_LIMIT:
                    upload_previews.popitem(last=False)
        return data


def compare_documents(source, result, rule, has_title_page):
    from collections import Counter

    def inspect(path):
        issues = check_document(path, rule, has_title_page, use_llm=False)
        return [item for item in issues if item.get('kind') != 'limitation']

    original = inspect(source)
    corrected = inspect(result)
    before = Counter(item['parameter'] for item in original)
    after = Counter(item['parameter'] for item in corrected)
    return {
        'before': len(original), 'after': len(corrected),
        'groups': [
            {'parameter': key, 'before': before[key], 'after': after[key],
             'examples': [item for item in corrected if item['parameter'] == key][:5]}
            for key in sorted(before.keys() | after.keys(), key=lambda key: (after[key] <= before[key], -after[key], key))
        ],
    }
