import io

import pytest

from atendimento_tecidos.ingest.extract import UnsupportedFile, extract, sniff, to_jpeg


def _png(size=(40, 20)) -> bytes:
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", size, "white").save(out, format="PNG")
    return out.getvalue()


def _xlsx() -> bytes:
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "Preços"
    sheet.append(["Produto", "Preço", "Unidade"])
    sheet.append(["Linho Listrado", 89, "kg"])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _docx() -> bytes:
    from docx import Document

    document = Document()
    document.add_paragraph("Política de troca: 7 dias.")
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def _pdf_with_text() -> bytes:
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=200)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)}),
    })
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 20 100 Td (Frete gratis acima de 300 reais na loja do Bras) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


@pytest.mark.parametrize("data, name, kind", [
    (b"%PDF-1.7 ...", "x.pdf", "pdf"),
    (b"\xff\xd8\xff\xe0 jpeg", "foto.jpg", "jpeg"),
    (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "a.webp", "webp"),
    (b"\x00\x00\x00\x18ftypheic\x00\x00", "IMG_1.HEIC", "heic"),
    ("produto;preço\nlinho;89".encode(), "tabela.csv", "csv"),
    ("Frete grátis acima de 300".encode(), "aviso.txt", "text"),
])
def test_sniff_by_content(data, name, kind):
    assert sniff(data, name) == kind


def test_sniff_office_files_and_png():
    assert sniff(_xlsx(), "planilha.xlsx") == "xlsx"
    assert sniff(_docx(), "doc.docx") == "docx"
    assert sniff(_png(), "a.png") == "png"


def test_fake_pdf_is_refused():
    """Um executável renomeado para .pdf não passa."""
    with pytest.raises(UnsupportedFile):
        sniff(b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00\xff\xff" * 50, "tabela.pdf")


def test_extract_spreadsheet_csv_and_docx():
    text = extract(_xlsx(), "xlsx").text
    assert "Planilha: Preços" in text and "Linho Listrado | 89 | kg" in text
    assert extract("produto;preço\nlinho;89".encode(), "csv").text == "produto | preço\nlinho | 89"
    assert "7 dias" in extract(_docx(), "docx").text


def test_extract_pdf_text_and_scanned():
    """PDF com texto devolve texto; sem texto, as páginas viram imagens."""
    assert "Frete gratis" in extract(_pdf_with_text(), "pdf").text
    from pypdf import PdfWriter

    blank = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.write(blank)
    scanned = extract(blank.getvalue(), "pdf")
    assert len(scanned.images) == 1 and scanned.images[0].startswith(b"\xff\xd8")


def test_images_become_small_jpegs():
    jpeg = to_jpeg(_png((4000, 1000)))
    from PIL import Image

    image = Image.open(io.BytesIO(jpeg))
    assert image.format == "JPEG" and max(image.size) == 1600
    assert extract(_png(), "png").images
