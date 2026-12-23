import os
from typing import Callable, Dict

import pypdfium2 as pdfium
from bs4 import BeautifulSoup
from docx import Document
from ebooklib import epub

from narrateai.errors import NarrateError

from loguru import logger

BLOCK_TAGS = ['p', 'div', 'li', 'tr', 'blockquote', 'section', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6']

def read_book(path: str) -> str:
    extension = os.path.splitext(path)[1].lower()
    if extension not in READERS:
        raise NarrateError(f"Can't read {extension or 'this'} files, only {', '.join(READERS)}.")
    logger.info(f"Reading a {extension} book...")
    try:
        text = READERS[extension](path)
    # Every library fails its own way on a damaged file
    except Exception as e:
        logger.error(f"Failed to read the book: {e}")
        raise NarrateError(f"This file can't be read, it may be damaged or locked: {e}")
    if not text.strip():
        raise NarrateError('There is no text in this file. A scanned book is only pictures of pages.')
    return text

def _read_txt(path: str) -> str:
    with open(path, 'rb') as f:
        data = f.read()
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        return data.decode('utf-16')
    try:
        return data.decode('utf-8-sig')
    except UnicodeDecodeError:
        # Older Windows programs save text files like this
        return data.decode('cp1252', errors='replace')

def _read_pdf(path: str) -> str:
    with pdfium.PdfDocument(path) as pdf:
        pages = [page.get_textpage().get_text_range() for page in pdf]
    return '\n'.join(pages).replace('\r\n', '\n')

def _read_epub(path: str) -> str:
    book = epub.read_epub(path)
    parts = []
    # The spine is the reading order, the file list can be in any order
    for item_id, _ in book.spine:
        item = book.get_item_with_id(item_id)
        if item is not None and not isinstance(item, epub.EpubNav):
            parts.append(_html_text(item.get_content()))
    return '\n'.join(parts)

def _read_docx(path: str) -> str:
    return '\n'.join(paragraph.text for paragraph in Document(path).paragraphs)

def _read_html(path: str) -> str:
    with open(path, 'rb') as f:
        return _html_text(f.read())

def _html_text(html: bytes) -> str:
    soup = BeautifulSoup(html, 'html.parser')
    # Only blocks end a line, a bold word stays inside its sentence
    for tag in soup.find_all(BLOCK_TAGS):
        tag.append('\n')
    for tag in soup.find_all('br'):
        tag.replace_with('\n')
    return (soup.body or soup).get_text()

READERS: Dict[str, Callable[[str], str]] = {
    '.epub': _read_epub,
    '.pdf': _read_pdf,
    '.docx': _read_docx,
    '.txt': _read_txt,
    '.html': _read_html,
    '.htm': _read_html,
}
