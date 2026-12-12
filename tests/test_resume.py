import io

import pytest
from docx import Document

from jobfit.resume import ResumeError, clean_pasted, read_resume

TEXT = "Jane Doe. Software engineer with Python, Django and PostgreSQL experience."


def _pdf_bytes(text: str) -> bytes:
    """Build a minimal one-page PDF with a Helvetica text line."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(out.tell())
        out.write(f"{i} 0 obj\n".encode() + body + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode())
    return out.getvalue()


def test_reads_pdf():
    assert "Django" in read_resume("cv.pdf", _pdf_bytes(TEXT))


def test_reads_docx():
    doc = Document()
    doc.add_paragraph(TEXT)
    table = doc.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Skills"
    table.rows[0].cells[1].text = "Kubernetes"
    buf = io.BytesIO()
    doc.save(buf)
    text = read_resume("cv.docx", buf.getvalue())
    assert "PostgreSQL" in text and "Kubernetes" in text


def test_reads_txt():
    assert read_resume("cv.txt", TEXT.encode()) == TEXT


@pytest.mark.parametrize(
    "name,data,msg",
    [
        ("cv.exe", TEXT.encode(), "Unsupported"),
        ("cv.txt", b"", "empty"),
        ("cv.txt", b"hi", "Very little text"),
        ("cv.docx", b"not a zip at all, definitely not", "could not be read"),
        ("cv.txt", b"x" * (5 * 1024 * 1024 + 1), "larger than 5 MB"),
    ],
)
def test_rejects_bad_input(name, data, msg):
    with pytest.raises(ResumeError, match=msg):
        read_resume(name, data)


def test_clean_pasted():
    assert clean_pasted("  " + TEXT + "\n\n\n\n") == TEXT
    with pytest.raises(ResumeError):
        clean_pasted("too short")
