"""Extract bounded plain text from supported master CV formats."""

from xml.etree import ElementTree
from zipfile import ZipFile

from pypdf import PdfReader

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MAX_XML_BYTES = 4 * 1024 * 1024
MAX_TEXT = 60000


def docx_root(file):
    with ZipFile(file) as archive:
        entries = archive.infolist()
        if (
            len(entries) > 1024
            or sum(item.file_size for item in entries) > 64 * 1024**2
            or any(item.filename.lower().endswith("vbaproject.bin") for item in entries)
        ):
            raise ValueError("Unsupported or oversized DOCX archive")
        entry = archive.getinfo("word/document.xml")
        if entry.file_size > MAX_XML_BYTES or "[Content_Types].xml" not in archive.namelist():
            raise ValueError("Invalid DOCX document")
        with archive.open(entry) as document:
            xml = document.read(MAX_XML_BYTES + 1)
    if len(xml) > MAX_XML_BYTES or b"<!DOCTYPE" in xml.upper() or b"\x00" in xml:
        raise ValueError("Unsupported DOCX XML")
    root = ElementTree.fromstring(xml)
    if root.tag != WORD + "document":
        raise ValueError("Invalid DOCX document")
    return root


def extract(file, mime_type):
    if mime_type == DOCX:
        root = docx_root(file)
        text = "\n".join(
            "".join(node.text or "" for node in paragraph.iter(WORD + "t"))
            for paragraph in root.iter(WORD + "p")
        )
    else:
        reader = PdfReader(file)
        if reader.is_encrypted:
            raise ValueError("Upload an unlocked PDF")
        if len(reader.pages) > 100:
            raise ValueError("PDF exceeds the extraction page limit")
        pages = []
        size = 0
        for page in reader.pages:
            chunk = page.extract_text()
            size += len(chunk)
            if size > MAX_TEXT:
                raise ValueError("CV exceeds the extraction text limit")
            pages.append(chunk)
        text = "\n".join(pages)
    text = text.replace("\x00", "").strip()
    if len(text) > MAX_TEXT:
        raise ValueError("CV exceeds the extraction text limit")
    if len(text) < 20:
        raise ValueError("Insufficient text. Upload a text-based document or enter facts manually")
    return text


def validate_pdf_actions(reader):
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
