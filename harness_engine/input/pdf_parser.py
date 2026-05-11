"""PDF parser for extracting text from contract documents."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class PDFParseResult:
    """Result of PDF parsing."""

    file_path: str
    full_text: str
    pages: list[str]
    page_count: int
    is_scanned: bool
    metadata: dict[str, Any]


class PDFParser:
    """Extract text from PDF files using pypdf."""

    def extract_text(self, file_path: str) -> str:
        result = self.extract_pages(file_path)
        return result.full_text

    def extract_pages(self, file_path: str) -> PDFParseResult:
        from pypdf import PdfReader

        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"PDF file not found: {file_path}")

        reader = PdfReader(str(path))
        pages: list[str] = []
        total_chars = 0

        for page in reader.pages:
            text = page.extract_text() or ""
            pages.append(text)
            total_chars += len(text)

        full_text = "\n\n".join(pages)
        is_scanned = total_chars < 100 and len(pages) > 0

        return PDFParseResult(
            file_path=str(path),
            full_text=full_text,
            pages=pages,
            page_count=len(pages),
            is_scanned=is_scanned,
            metadata={
                "filename": path.name,
                "filesize": path.stat().st_size,
            },
        )

    def is_scanned(self, file_path: str) -> bool:
        result = self.extract_pages(file_path)
        return result.is_scanned
