"""Builds synthetic PDF and DOCX files in memory for tests. No real documents in the repo."""

import io
import zipfile

import docx
from pypdf import PdfWriter


def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(lines: list[str]) -> bytes:
    """A minimal, valid single-page PDF with one line of Helvetica text per entry."""
    ops = ["BT", "/F1 11 Tf", "14 TL", "50 760 Td"]
    for line in lines:
        ops += [f"({_pdf_escape(line)}) Tj", "T*"]
    ops.append("ET")
    stream = "\n".join(ops).encode("latin-1")

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + obj + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def make_encrypted_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.encrypt("synthetic-user-password")
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def make_docx(paragraphs: list[str]) -> bytes:
    document = docx.Document()
    for p in paragraphs:
        document.add_paragraph(p)
    buf = io.BytesIO()
    document.save(buf)
    return buf.getvalue()


def make_macro_docx() -> bytes:
    """A DOCX container that claims macros (vbaProject.bin), like a renamed .docm."""
    src = zipfile.ZipFile(io.BytesIO(make_docx(["Hello"])))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as dst:
        for item in src.infolist():
            dst.writestr(item, src.read(item.filename))
        dst.writestr("word/vbaProject.bin", b"\x00fake-macro")
    return buf.getvalue()


def make_plain_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("notes.txt", "not a word document")
    return buf.getvalue()


SAMPLE_RESUME_LINES = [
    "Ada Testperson",
    "Springfield, IL | ada@example.com | (555) 010-1234 | linkedin.com/in/ada-test | github.com/ada-test",
    "EDUCATION",
    "Example State University, Springfield, IL",
    "Bachelor of Science in Computer Science, Expected May 2028",
    "GPA: 3.85/4.00",
    "EXPERIENCE",
    "Example Corp - Software Engineering Intern, June 2026 - August 2026",
    "Built REST APIs with FastAPI and PostgreSQL during the Spring 2027 term.",
    "TECHNICAL SKILLS",
    "Languages: Python, Java, C, SQL, TypeScript",
    "Tools: Git, Docker, React",
]
