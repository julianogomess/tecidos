"""Extração: de um arquivo enviado no portal, o texto (e imagens, quando não há texto a ler).

O tipo é descoberto pelo conteúdo do arquivo (os primeiros bytes), não só pela extensão.
"""

import csv
import io
import zipfile
from dataclasses import dataclass, field

MAX_PDF_PAGES = 20
MAX_IMAGE_SIDE = 1600
# PDF com menos texto que isso por página é tratado como escaneado (vira imagem)
MIN_TEXT_PER_PAGE = 40
MAX_SHEET_ROWS = 2000

MIME = {
    "pdf": "application/pdf", "png": "image/png", "jpeg": "image/jpeg", "webp": "image/webp",
    "heic": "image/heic", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "csv": "text/csv", "text": "text/plain",
}
IMAGE_KINDS = ("png", "jpeg", "webp", "heic")


class UnsupportedFile(ValueError):
    """Arquivo que o portal não sabe ler; a mensagem vai para a dona da loja."""


@dataclass
class Extracted:
    text: str = ""
    images: list[bytes] = field(default_factory=list)  # JPEGs prontos para o modelo que lê imagem
    pages: int = 0


def sniff(data: bytes, filename: str) -> str:
    """pdf | png | jpeg | webp | heic | xlsx | docx | csv | text, pelo conteúdo do arquivo."""
    name = (filename or "").lower()
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[4:8] == b"ftyp" and data[8:12] in (b"heic", b"heix", b"mif1", b"msf1", b"hevc", b"heim", b"heis"):
        return "heic"
    if data.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                names = set(archive.namelist())
        except zipfile.BadZipFile:
            raise UnsupportedFile("Não consegui abrir esse arquivo compactado.") from None
        if "xl/workbook.xml" in names:
            return "xlsx"
        if "word/document.xml" in names:
            return "docx"
        raise UnsupportedFile("Esse tipo de arquivo não é aceito. Envie PDF, foto, planilha (.xlsx ou .csv), Word (.docx) ou texto.")
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        try:
            text = data.decode("latin-1")
        except UnicodeDecodeError:  # pragma: no cover - latin-1 decodifica qualquer byte
            text = ""
        # binário disfarçado (ex.: executável renomeado para .pdf) tem muitos caracteres de controle
        if not text or sum(c < " " and c not in "\r\n\t" for c in text[:2000]) > 10:
            raise UnsupportedFile(
                "Não reconheci esse arquivo. Envie PDF, foto, planilha (.xlsx ou .csv), Word (.docx) ou texto."
            ) from None
    if b"\x00" in data[:2000]:
        raise UnsupportedFile("Não reconheci esse arquivo. Envie PDF, foto, planilha (.xlsx ou .csv), Word (.docx) ou texto.")
    return "csv" if name.endswith(".csv") else "text"


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _table(rows: list[list[str]]) -> str:
    lines = []
    for row in rows[:MAX_SHEET_ROWS]:
        cells = [str(c).strip() if c is not None else "" for c in row]
        if any(cells):
            lines.append(" | ".join(cells))
    return "\n".join(lines)


def _csv(data: bytes) -> str:
    text = _decode(data)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    return _table(list(csv.reader(io.StringIO(text), dialect)))


def _xlsx(data: bytes) -> str:
    from openpyxl import load_workbook

    book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    parts = []
    for sheet in book.worksheets:
        rows = [list(r) for r in sheet.iter_rows(values_only=True)]
        table = _table(rows)
        if table:
            parts.append(f"## Planilha: {sheet.title}\n{table}")
    book.close()
    return "\n\n".join(parts)


def _docx(data: bytes) -> str:
    from docx import Document

    document = Document(io.BytesIO(data))
    parts = [p.text for p in document.paragraphs if p.text.strip()]
    for table in document.tables:
        parts.append(_table([[cell.text for cell in row.cells] for row in table.rows]))
    return "\n".join(parts)


def to_jpeg(data: bytes) -> bytes:
    """Imagem (inclusive HEIC de iPhone) em JPEG com no máximo MAX_IMAGE_SIDE px no maior lado."""
    from PIL import Image, ImageOps

    try:
        from pillow_heif import register_heif_opener

        register_heif_opener()
    except ImportError:  # pragma: no cover
        pass
    try:
        image = Image.open(io.BytesIO(data))
        image = ImageOps.exif_transpose(image)
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedFile("Não consegui abrir essa imagem.") from exc
    image = image.convert("RGB")
    image.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=85)
    return out.getvalue()


def _pdf(data: bytes) -> Extracted:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
        pages = len(reader.pages)
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedFile("Não consegui abrir esse PDF.") from exc
    if pages > MAX_PDF_PAGES:
        raise UnsupportedFile(f"O PDF tem {pages} páginas; o limite é {MAX_PDF_PAGES}. Divida em partes.")
    texts = []
    for page in reader.pages:
        try:
            texts.append(page.extract_text() or "")
        except Exception:  # noqa: BLE001
            texts.append("")
    text = "\n\n".join(t.strip() for t in texts if t.strip())
    if len(text) >= MIN_TEXT_PER_PAGE * pages:
        return Extracted(text=text, pages=pages)
    # escaneado: as páginas viram imagens para o modelo que lê imagem
    import pypdfium2 as pdfium

    images = []
    document = pdfium.PdfDocument(data)
    try:
        for index in range(len(document)):
            bitmap = document[index].render(scale=2).to_pil()
            out = io.BytesIO()
            bitmap.convert("RGB").save(out, format="PNG")
            images.append(to_jpeg(out.getvalue()))
    finally:
        document.close()
    return Extracted(text=text, images=images, pages=pages)


def extract(data: bytes, kind: str) -> Extracted:
    if kind == "pdf":
        return _pdf(data)
    if kind in IMAGE_KINDS:
        return Extracted(images=[to_jpeg(data)], pages=1)
    if kind == "xlsx":
        return Extracted(text=_xlsx(data), pages=1)
    if kind == "docx":
        return Extracted(text=_docx(data), pages=1)
    if kind == "csv":
        return Extracted(text=_csv(data), pages=1)
    return Extracted(text=_decode(data).strip(), pages=1)
