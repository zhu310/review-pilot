"""Document parsing service with type-specific readers and OCR fallback."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class ParsedDocument:
    text: str
    parser: str
    status: str = "success"
    error_code: str = ""
    pages: list[dict[str, Any]] = field(default_factory=list)
    tables: list[list[list[str]]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _read_text(path: Path) -> ParsedDocument:
    return ParsedDocument(text=path.read_text(encoding="utf-8", errors="ignore"), parser="plain_text")


def _read_docx(path: Path) -> ParsedDocument:
    from docx import Document

    document = Document(str(path))
    parts = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
    tables: list[list[list[str]]] = []
    for table in document.tables:
        parsed_table = []
        for row in table.rows:
            values = [cell.text.strip() for cell in row.cells]
            parsed_table.append(values)
            parts.append(" ".join(value for value in values if value))
        tables.append(parsed_table)
    return ParsedDocument(text="\n".join(parts), parser="python-docx", tables=tables)


def _read_excel(path: Path) -> ParsedDocument:
    from openpyxl import load_workbook

    workbook = load_workbook(str(path), data_only=True, read_only=True)
    parts: list[str] = []
    tables: list[list[list[str]]] = []
    for sheet in workbook.worksheets:
        sheet_rows: list[list[str]] = []
        parts.append(f"Sheet: {sheet.title}")
        for row in sheet.iter_rows(values_only=True):
            values = [str(value).strip() for value in row if value not in {None, ""}]
            if values:
                sheet_rows.append(values)
                parts.append(" ".join(values))
        tables.append(sheet_rows)
    return ParsedDocument(text="\n".join(parts), parser="openpyxl", tables=tables)


def _read_pdf(path: Path) -> ParsedDocument:
    warnings: list[str] = []
    pages: list[dict[str, Any]] = []
    parts: list[str] = []
    try:
        import pdfplumber

        with pdfplumber.open(str(path)) as pdf:
            for index, page in enumerate(pdf.pages, start=1):
                text = page.extract_text() or ""
                pages.append({"page": index, "text": text})
                if text:
                    parts.append(f"[page {index}]\n{text}")
        if parts:
            status = "partial" if warnings else "success"
            return ParsedDocument(text="\n".join(parts), parser="pdfplumber", status=status, pages=pages, warnings=warnings)
    except Exception as exc:
        warnings.append(f"pdfplumber 解析失败：{exc}")

    try:
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        for index, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            pages.append({"page": index, "text": text})
            if text:
                parts.append(f"[page {index}]\n{text}")
        if parts:
            return ParsedDocument(text="\n".join(parts), parser="pypdf", status="partial" if warnings else "success", pages=pages, warnings=warnings)
        warnings.append("PDF 未提取到可审核文本。")
        return ParsedDocument(text="", parser="pypdf", status="partial", error_code="pdf_no_text", pages=pages, warnings=warnings)
    except Exception as exc:
        warnings.append(f"pypdf 解析失败：{exc}")
        return ParsedDocument(text="", parser="pdf_failed", status="file_corrupt", error_code="pdf_parse_failed", warnings=warnings)


def _read_image(path: Path) -> ParsedDocument:
    warnings: list[str] = []
    try:
        from paddleocr import PaddleOCR

        ocr = PaddleOCR(use_angle_cls=True, lang="ch", show_log=False)
        result = ocr.ocr(str(path), cls=True)
        lines: list[str] = []
        for page in result or []:
            for item in page or []:
                if len(item) >= 2 and item[1]:
                    lines.append(str(item[1][0]))
        text = "\n".join(lines)
        if text.strip():
            return ParsedDocument(text=text, parser="paddleocr", pages=[{"page": 1, "text": text}])
        warnings.append("OCR 未识别到可审核文本。")
        return ParsedDocument(text="", parser="paddleocr", status="ocr_failed", error_code="ocr_no_text", pages=[{"page": 1, "text": ""}], warnings=warnings)
    except Exception as exc:
        warnings.append(f"OCR 解析失败：{exc}")
    return ParsedDocument(text="", parser="image_failed", status="ocr_failed", error_code="ocr_failed", warnings=warnings)


def parse_document(path: Path, extension: str = "") -> ParsedDocument:
    extension = (extension or path.suffix).lower().lstrip(".")
    try:
        if extension in {"txt", "md", "csv"}:
            return _read_text(path)
        if extension == "docx":
            return _read_docx(path)
        if extension in {"xlsx", "xlsm"}:
            return _read_excel(path)
        if extension == "pdf":
            return _read_pdf(path)
        if extension in {"jpg", "jpeg", "png", "webp"}:
            return _read_image(path)
        return ParsedDocument(text="", parser="unsupported", status="unsupported_format", error_code=f"unsupported_{extension or 'unknown'}", warnings=[f"不支持的文件格式：{extension or 'unknown'}"])
    except Exception as exc:
        return ParsedDocument(text="", parser="failed", status="parser_exception", error_code="parser_exception", warnings=[f"文档解析失败：{exc}"])
