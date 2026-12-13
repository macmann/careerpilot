"""Bounded local validation and extraction. Executed in a disposable subprocess."""

import json
import os
import resource
import subprocess
import sys
import warnings
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from PIL import Image
from pypdf import PdfReader

from app.cv_text import DOCX, MAX_TEXT, PDF, extract, validate_pdf_actions

PNG = "image/png"
JPEG = "image/jpeg"
FORMATS = {".pdf": PDF, ".docx": DOCX, ".png": PNG, ".jpg": JPEG, ".jpeg": JPEG}
MAX_PAGES = 30
MAX_PIXELS = 18_000_000
MAX_OCR_PAGES = 10
IMAGE_FORMATS = {PNG: "PNG", JPEG: "JPEG"}
Image.MAX_IMAGE_PIXELS = MAX_PIXELS


def parse_image(path, mime):
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(path) as image:
            if (
                image.format != IMAGE_FORMATS[mime]
                or image.width * image.height > MAX_PIXELS
                or getattr(image, "n_frames", 1) != 1
            ):
                raise ValueError("Unsupported image format or dimensions")
            image.verify()
        with Image.open(path) as image:
            image.load()


def parse(
    path,
    mime,
    *,
    local=False,
    pages_limit=MAX_PAGES,
    ocr_limit=MAX_OCR_PAGES,
    languages="eng+deu",
    pixel_limit=MAX_PIXELS,
):
    if mime in IMAGE_FORMATS:
        parse_image(path, mime)
        with Image.open(path) as image:
            if image.width * image.height > pixel_limit:
                raise ValueError("Image exceeds the configured resolution limit")
        if not local:
            return {}
        with TemporaryDirectory() as work:
            clean = str(Path(work) / "image.png")
            with Image.open(path) as image:
                image.convert("RGB").save(clean)
            text = ocr(clean, languages) if ocr_limit else ""
        return {
            "pages": [{"page": 1, "text": text, "method": "ocr"}],
            "quality": "review" if text else "unreadable",
        }
    if mime == DOCX:
        with ZipFile(path) as archive:
            entries = archive.infolist()
            if any(
                entry.flag_bits & 1
                or "\\" in entry.filename
                or entry.filename.startswith("/")
                or ".." in Path(entry.filename).parts
                or entry.filename.lower().startswith(("word/embeddings/", "word/activex/"))
                for entry in entries
            ):
                raise ValueError("The DOCX contains unsupported embedded or encrypted files")
        # Validate even when structured extraction is not requested.
        with open(path, "rb") as source:
            from app.cv_text import docx_root

            docx_root(source)
            if not local:
                return {}
            source.seek(0)
            try:
                text = extract(source, DOCX)
            except ValueError as error:
                if not str(error).startswith("Insufficient text"):
                    raise
                text = ""
        return {
            "pages": [{"page": 1, "text": text, "method": "section"}],
            "quality": "digital" if text else "unreadable",
        }
    if mime != PDF or not Path(path).is_file():
        raise ValueError("Unsupported document type")
    with open(path, "rb") as source:
        if source.read(5) != b"%PDF-":
            raise ValueError("Invalid PDF signature")
        source.seek(0)
        reader = PdfReader(source)
        if reader.is_encrypted or not 1 <= len(reader.pages) <= pages_limit:
            raise ValueError("Use an unlocked PDF within the page limit")
        validate_pdf_actions(reader)
        if not local:
            return {}
        pages = []
        used = 0
        remaining = MAX_TEXT
        incomplete = False
        with TemporaryDirectory() as work:
            for index, page in enumerate(reader.pages, start=1):
                text = (page.extract_text() or "").replace("\x00", "").strip()
                method = "digital"
                if len(text) < 20:
                    if used < ocr_limit:
                        prefix = str(Path(work) / "page")
                        command(
                            [
                                "pdftoppm",
                                "-f",
                                str(index),
                                "-l",
                                str(index),
                                "-scale-to",
                                str(min(1600, int(pixel_limit**0.5))),
                                "-singlefile",
                                "-png",
                                path,
                                prefix,
                            ],
                            timeout=6,
                        )
                        text = ocr(f"{prefix}.png", languages) or text
                        used += 1
                        method = "ocr"
                    else:
                        incomplete = True
                if len(text) > remaining:
                    raise ValueError("Extracted text exceeds the document limit")
                remaining -= len(text)
                pages.append({"page": index, "text": text, "method": method})
        quality = (
            "unreadable"
            if not any(item["text"] for item in pages)
            else (
                "review"
                if used or incomplete or any(not item["text"] for item in pages)
                else "digital"
            )
        )
        return {"pages": pages, "quality": quality}


def command(args, *, timeout):
    return subprocess.run(
        args,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=timeout,
        env={**os.environ, "OMP_THREAD_LIMIT": "1"},
    ).stdout


def ocr(path, languages):
    return (
        command(["tesseract", path, "stdout", "-l", languages], timeout=10)
        .decode("utf-8", errors="replace")
        .replace("\x00", "")
        .strip()
    )


def main():
    resource.setrlimit(resource.RLIMIT_AS, (384 * 1024**2, 384 * 1024**2))
    resource.setrlimit(resource.RLIMIT_FSIZE, (64 * 1024**2, 64 * 1024**2))
    resource.setrlimit(resource.RLIMIT_CPU, (32, 34))
    try:
        path, mime, options = sys.argv[1:]
        print(json.dumps(parse(path, mime, **json.loads(options)), ensure_ascii=True))
    except FileNotFoundError:
        print(json.dumps({"error": "The local OCR or PDF renderer is unavailable"}))
        return 2
    except subprocess.TimeoutExpired:
        print(json.dumps({"error": "A document page exceeded its local processing timeout"}))
        return 2
    except subprocess.CalledProcessError:
        print(
            json.dumps(
                {"error": "Local OCR failed. Check the document and installed language data"}
            )
        )
        return 2
    except Exception:  # noqa: BLE001 - malformed documents may yield parser-specific errors
        print(
            json.dumps(
                {
                    "error": "The document is malformed, unsupported, or exceeds local processing limits"
                }
            )
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
