"""Render fixed single-column templates and validate their text layer."""

import re
import unicodedata
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree
from xml.sax.saxutils import escape
from zipfile import ZipFile

from docx import Document
from docx.shared import Inches, Pt
from pypdf import PdfReader
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, LETTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from app.cv_text import DOCX, PDF, extract

TEMPLATES = {
    "classic": {"name": "Classic", "version": 1, "margin": 50, "font": 10.5, "color": "#182C3C"},
    "compact": {"name": "Compact", "version": 1, "margin": 38, "font": 9.5, "color": "#253C34"},
}
FONT = "CareerPilotDejaVu"


def register_font():
    if FONT not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(
            TTFont(FONT, str(Path(__file__).with_name("fonts") / "DejaVuSans.ttf"))
        )


def check_characters(blocks):
    register_font()
    glyphs = pdfmetrics.getFont(FONT).face.charToGlyph
    for _style, value in blocks:
        if any(unicodedata.bidirectional(char) in {"R", "AL"} for char in value):
            raise ValueError("This template requires left-to-right text")
        if any(ord(char) not in glyphs for char in value if not char.isspace()):
            raise ValueError("The PDF template font does not support one or more characters")


def render_pdf(blocks, template, language):
    check_characters(blocks)
    buffer = BytesIO()
    styles = {
        "title": ParagraphStyle(
            "title",
            fontName=FONT,
            fontSize=20,
            leading=24,
            spaceAfter=8,
            textColor=colors.HexColor(template["color"]),
        ),
        "section": ParagraphStyle(
            "section",
            fontName=FONT,
            fontSize=13,
            leading=17,
            spaceBefore=8,
            spaceAfter=4,
            keepWithNext=True,
            textColor=colors.HexColor(template["color"]),
        ),
        "body": ParagraphStyle(
            "body",
            fontName=FONT,
            fontSize=template["font"],
            leading=14,
            spaceAfter=5,
            splitLongWords=True,
        ),
    }
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4 if language == "de" else LETTER,
        title="JobRovo document",
        leftMargin=template["margin"],
        rightMargin=template["margin"],
        topMargin=42,
        bottomMargin=42,
    )
    story = [
        Paragraph(escape(text).replace("\n", "<br/>"), styles[style]) for style, text in blocks
    ]
    doc.build([*story, Spacer(1, 1)])
    return buffer.getvalue()


def render_docx(blocks, template, language):
    output = Document()
    output.core_properties.title = "JobRovo document"
    section = output.sections[0]
    if language == "de":
        section.page_width = Inches(8.27)
        section.page_height = Inches(11.69)
    section.left_margin = section.right_margin = Pt(template["margin"])
    normal = output.styles["Normal"]
    normal.font.name = "Arial"
    normal.font.size = Pt(template["font"])
    for style, text in blocks:
        if style in {"title", "section"}:
            output.add_heading(text, level=0 if style == "title" else 1)
        else:
            output.add_paragraph(text)
    target = BytesIO()
    output.save(target)
    return target.getvalue()


def pdf_safety(data):
    reader = PdfReader(BytesIO(data), strict=True)
    if reader.is_encrypted:
        raise ValueError("Encrypted PDF requires an unlocked original")
    if len(reader.pages) > 25:
        raise ValueError("Document exceeds the 25-page validation bound")
    root = reader.root_object
    names = root.get("/Names")
    if names:
        names = names.get_object()
    if any(field in root for field in ("/OpenAction", "/AA", "/AcroForm", "/AF")) or (
        names and any(field in names for field in ("/JavaScript", "/EmbeddedFiles"))
    ):
        raise ValueError("PDF contains active content or attachments")
    for page in reader.pages:
        if "/AA" in page or "/AF" in page:
            raise ValueError("PDF page contains an active action or attachment")
        annotations = page.get("/Annots", [])
        for reference in (
            annotations.get_object() if hasattr(annotations, "get_object") else annotations
        ):
            entry = reference.get_object()
            action = entry.get("/A")
            if action:
                action = action.get_object()
                if action.get("/S") != "/URI" or not str(action.get("/URI", "")).startswith(
                    ("https://", "http://", "mailto:")
                ):
                    raise ValueError("PDF contains an unsupported action")
            if "/AA" in entry or entry.get("/Subtype") in {
                "/FileAttachment",
                "/RichMedia",
                "/Sound",
                "/Movie",
            }:
                raise ValueError("PDF contains an unsafe annotation")
    return len(reader.pages)


def docx_safety(data):
    with ZipFile(BytesIO(data)) as archive:
        entries = archive.infolist()
        if len(entries) > 600 or sum(entry.file_size for entry in entries) > 32 * 1024**2:
            raise ValueError("DOCX archive exceeds validation limits")
        for entry in entries:
            path = entry.filename.casefold()
            if "vbaproject" in path or "/embeddings/" in path or "/activex/" in path:
                raise ValueError("DOCX contains active or embedded content")
            if path.endswith((".rels", ".xml")):
                if entry.file_size > 4 * 1024**2:
                    raise ValueError("DOCX XML exceeds validation limits")
                xml = archive.read(entry)
                if b"\x00" in xml or b"<!DOCTYPE" in xml.upper() or b"<!ENTITY" in xml.upper():
                    raise ValueError("DOCX XML contains unsupported declarations")
                root = ElementTree.fromstring(xml)
                if path.endswith(".rels"):
                    for node in root:
                        if node.attrib.get("TargetMode") == "External" and (
                            not node.attrib.get("Type", "").endswith("/hyperlink")
                            or not node.attrib.get("Target", "").startswith(
                                ("https://", "http://", "mailto:")
                            )
                        ):
                            raise ValueError("DOCX references an external resource")
                elif any(
                    node.tag.rsplit("}", 1)[-1] in {"altChunk", "object", "fldSimple", "instrText"}
                    for node in root.iter()
                ):
                    raise ValueError("DOCX contains active fields or embedded objects")


def inspect(data, media_type, expected=None, max_pages=None):
    if not data or len(data) > 20 * 1024**2:
        raise ValueError("Document file size is outside validation bounds")
    if media_type == PDF:
        pages = pdf_safety(data)
        if max_pages and pages > max_pages:
            raise ValueError("PDF exceeds the configured page preference")
    elif media_type == DOCX:
        docx_safety(data)
        pages = None
    else:
        raise ValueError("Unsupported document file type")
    content = extract(BytesIO(data), media_type)
    normalized = " ".join(content.split())
    if not re.search(r"[\w]{3}", normalized):
        raise ValueError("Document has no readable text layer")
    for _style, text in expected or []:
        if " ".join(text.split()) not in normalized:
            raise ValueError("Rendered content diverges from the approved text model")
    return {"readable": True, "pages": pages, "characters": len(normalized)}
