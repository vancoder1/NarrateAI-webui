import base64
import io
import os
import re
import zipfile
from typing import Callable, Container, Dict, List, Optional, Tuple

import pypdfium2 as pdfium
from bs4 import BeautifulSoup, Tag
from bs4.element import PreformattedString
from docx import Document
from ebooklib import epub
from markdown_it import MarkdownIt
from PIL import Image
from striprtf.striprtf import rtf_to_text

from narrateai.book import SCENE_BREAK, Book, Chapter, guess_language, is_small_print, is_worth_reading
from narrateai.cleaner import HEADING_LINE, PAGE_NUMBER, clean_text, drop_headers, join_lines
from narrateai.errors import NarrateError
from narrateai.kindle import KindleBook

from loguru import logger

BLOCK_TAGS = ['p', 'div', 'li', 'tr', 'blockquote', 'section', 'article', 'figcaption', 'dt', 'dd', 'subtitle', 'v', 'text-author', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6']
# Code out loud is noise, and notes break the sentence they hang on
UNREAD_TAGS = ('pre, script, style, nav, #pg-header, #pg-footer, [role=doc-noteref], [role=doc-footnote], [role=doc-endnotes], [role=doc-pagebreak], '
               r'[epub\:type~=noteref], [epub\:type~=footnote], [epub\:type~=endnotes], [epub\:type~=pagebreak]')
# A list of headings with nothing under them is the contents page
CONTENTS_HEADINGS = 3
# A name in the contents and its page number
ENTRY_LENGTH = 120
# Shorter pages, like a picture with its caption, belong to the chapter before
SHORT_PAGE = 200
CHAPTER_MARK = '\ue000{}\ue001'
CHAPTER_MARKS = re.compile('\ue000(\\d+)\ue001')
GUTENBERG_START = re.compile(r'\*\*\* ?START OF TH(?:E|IS) PROJECT GUTENBERG[^*]*\*\*\*')
GUTENBERG_END = re.compile(r'\*\*\* ?END OF TH(?:E|IS) PROJECT GUTENBERG')
# Letters no book in these goes without
OLD_ENCODINGS = [('cp932', '[\u3041-\u3096]'), ('gb18030', '[的，。]'), ('cp950', '[的，。]')]
# Settings some programs keep at the top of a Markdown file
MARKDOWN_SETTINGS = re.compile(r'\A---\n(?=[\w-]+ *:).*?\n(?:---|\.\.\.)\n', re.DOTALL)
# Notes, comments and pictures the way Obsidian and others write them
MARKDOWN_NOTES = re.compile(r'%%[\s\S]*?%%|!\[\[.*?\]\]|^\[\^[^\]\n]+\]:.*(?:\n(?: {4}|\t).*)*|\[\^[^\]\n]+\]', re.MULTILINE)
MARKDOWN_LINK = re.compile(r'\[\[(?:[^\]|\n]*\|)?([^\]\n]*)\]\]')
COVER_SIZE = (1000, 1500)

def read_book(path: str) -> Book:
    name, extension = os.path.splitext(os.path.basename(path))
    extension = extension.lower()
    if extension not in READERS:
        raise NarrateError(f"Can't read {extension or 'this'} files, only {', '.join(READERS)}.")
    logger.info(f"Reading a {extension} book...")
    try:
        book = READERS[extension](path)
    except NarrateError:
        raise
    # Every library fails its own way on a damaged file
    except Exception as e:
        logger.error(f"Failed to read the book: {e}")
        raise NarrateError(f"This file can't be read, it may be damaged or locked: {e}")
    book.title = ' '.join(book.title.split()) or name
    book.chapters = _finish_chapters(book.chapters)
    if not book.chapters:
        raise NarrateError('There is no text in this file. A scanned book is only pictures of pages.')
    book.language = guess_language('\n'.join(chapter.text for chapter in book.chapters), book.language)
    return book

def _finish_chapters(chapters: List[Chapter]) -> List[Chapter]:
    finished = []
    for number, chapter in enumerate(chapters, 1):
        # Project Gutenberg wraps every book in its license
        text = GUTENBERG_START.split(GUTENBERG_END.split(clean_text(chapter.text))[0])[-1].strip()
        name = ' '.join(clean_text(chapter.title).split())[:100]
        title = name or _first_words(text) or f'Part {number}'
        if text:
            finished.append(Chapter(title, text, is_worth_reading(title) and not is_small_print(text), bool(name)))
    # Never a book with nothing ticked
    if finished and not any(chapter.picked for chapter in finished):
        for chapter in finished:
            chapter.picked = True
    return finished

def _first_words(text: str) -> str:
    line = next((line for line in text.split('\n') if line and line != SCENE_BREAK), '')
    return line if len(line) <= 60 else line[:60].rsplit(' ', 1)[0] + '...'

def _read_txt(path: str) -> Book:
    with open(path, 'rb') as f:
        text = _decode(f.read()).replace('\r\n', '\n').replace('\r', '\n')
    return Book('', chapters=_split_at_headings(join_lines(text).split('\n')))

def _decode(data: bytes) -> str:
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        return data.decode('utf-16')
    try:
        return data.decode('utf-8-sig')
    except UnicodeDecodeError:
        return data.decode(_old_encoding(data), errors='replace')

def _old_encoding(data: bytes) -> str:
    # Older programs save every language its own way and don't say which one it was
    for encoding, common in OLD_ENCODINGS:
        text = data.decode(encoding, errors='ignore')
        if len(re.findall(common, text)) > len(text) / 50:
            return encoding
    letters = len(re.findall(rb'[\x80-\xffA-Za-z]', data))
    return 'cp1251' if len(re.findall(rb'[\x80-\xff]', data)) > letters / 2 else 'cp1252'

def _split_at_headings(lines: List[str]) -> List[Chapter]:
    chapters = [Chapter('', '')]
    for line in lines:
        if HEADING_LINE.match(line.strip()):
            chapters.append(Chapter(line.strip(), line))
        else:
            chapters[-1].text += f'\n{line}'
    return _drop_empty_headings(chapters)

def _drop_contents(chapters: List[Chapter]) -> List[Chapter]:
    # Entries of the contents page look like tiny chapters, and the real ones come later
    entries = 0
    for number, chapter in enumerate(chapters[1:], 1):
        is_entry = len(chapter.text) < len(chapter.title) + ENTRY_LENGTH and chapter.title in [later.title for later in chapters[number + 1:]]
        if not is_entry:
            break
        entries += 1
    return chapters if entries < CONTENTS_HEADINGS else chapters[:1] + chapters[entries + 1:]

def _drop_empty_headings(chapters: List[Chapter]) -> List[Chapter]:
    kept, waiting = [], []
    for chapter in _drop_contents(chapters):
        if not chapter.text.strip():
            continue
        if ' '.join(chapter.text.split()) == ' '.join(chapter.title.split()):
            waiting.append(chapter)
            continue
        # One or two are a part's name before its first chapter
        if len(waiting) < CONTENTS_HEADINGS:
            chapter.text = '\n'.join([heading.title for heading in waiting] + [chapter.text])
        waiting = []
        kept.append(chapter)
    return kept

def _read_pdf(path: str) -> Book:
    with pdfium.PdfDocument(path) as pdf:
        pages = drop_headers([_page_lines(page) for page in pdf])
        details = pdf.get_metadata_dict()
        # Two levels are parts and chapters, below that it's every little section
        contents = [(mark.get_title(), mark.get_dest().get_index()) for mark in pdf.get_toc(max_depth=2) if mark.get_dest()]
        cover = _picture(pdf[0].render(scale=2).to_pil())
    book = Book(details['Title'], details['Author'], cover=cover)
    if len(contents) > 1:
        book.chapters = _split_at_pages(pages, contents)
    else:
        book.chapters = _split_at_headings(join_lines('\n'.join(line for page in pages for line in page)).split('\n'))
    return book

def _page_lines(page: pdfium.PdfPage) -> List[str]:
    text = page.get_textpage().get_text_range().replace('\r\n', '\n')
    # pdfium puts this mark where it joined a word cut at the end of a line
    text = re.sub('\ufffe(?=[a-zß-öø-ÿ])', '', text).replace('\ufffe', '-')
    return [line for line in text.split('\n') if line.strip()]

def _split_at_pages(pages: List[List[str]], contents: List[Tuple[str, int]]) -> List[Chapter]:
    starts = [(page, _title_line(pages[page], title), title) for title, page in contents if page is not None and page < len(pages)]
    starts = sorted([(0, 0, '')] + starts, key=lambda start: start[:2])
    chapters = []
    for (page, line, title), (next_page, next_line, _) in zip(starts, starts[1:] + [(len(pages), 0, '')]):
        lines = [text for number in range(page, min(next_page + 1, len(pages)))
                 for text in pages[number][line if number == page else 0:next_line if number == next_page else None]]
        chapters.append(Chapter(title, join_lines('\n'.join(lines))))
    return chapters

def _title_line(lines: List[str], title: str) -> int:
    # Two chapters can share a page
    wanted = _bare(title)
    for number, line in enumerate(lines):
        found = _bare(line)
        # Long names go on in the next line
        if found and (found == wanted or len(found) > 10 and wanted.startswith(found)):
            return number
    return 0

def _bare(title: str) -> str:
    # The contents say "Results", the page says "4.1 Results"
    return re.sub(r'^[\d\W]+|\W', '', title).lower()

def _read_epub(path: str) -> Book:
    source = epub.read_epub(path)
    contents = _epub_contents(source.toc)
    chapters: List[Chapter] = []
    # The spine is the reading order, the file list can be in any order
    for item_id, _ in source.spine:
        item = source.get_item_with_id(item_id)
        if item is None or isinstance(item, epub.EpubNav):
            continue
        pages = _epub_pages(item, contents.get(os.path.basename(item.file_name), []))
        for title, text in pages:
            # Long chapters come in several files, only the first is in the contents
            is_more = not title and (contents or len(text) < SHORT_PAGE) and not is_small_print(text)
            if is_more and chapters and not is_small_print(chapters[-1].text):
                chapters[-1].text += f'\n{text}'
            else:
                chapters.append(Chapter(title, text))
    return Book(_epub_detail(source, 'title'), _epub_detail(source, 'creator'), _epub_detail(source, 'language'), _epub_cover(source), chapters)

def _epub_contents(toc: list, depth: int = 0) -> Dict[str, List[Tuple[str, str]]]:
    # File name to the titles in it, each with the spot on the page it starts at
    contents: Dict[str, List[Tuple[str, str]]] = {}
    for entry in toc:
        link, children = entry if isinstance(entry, tuple) else (entry, [])
        if link.href:
            file, _, spot = link.href.partition('#')
            contents.setdefault(os.path.basename(file), []).append((link.title or '', spot))
        if depth == 0:
            for file, titles in _epub_contents(children, depth + 1).items():
                contents.setdefault(file, []).extend(titles)
    return contents

def _epub_pages(item: epub.EpubItem, titles: List[Tuple[str, str]]) -> List[Tuple[str, str]]:
    soup = BeautifulSoup(item.get_content(), 'html.parser')
    marked: List[int] = []
    for number, (_, spot) in enumerate(titles):
        tag = soup.find(id=spot) if spot else None
        if tag is not None:
            tag.insert_before(CHAPTER_MARK.format(number))
            marked.append(number)
    first, *rest = CHAPTER_MARKS.split(_html_text(soup))
    # What comes before the first title is the end of the chapter in the last file
    title = titles[0][0] if titles and 0 not in marked else ''
    if not titles:
        heading = soup.find(['h1', 'h2'])
        title = heading.get_text(' ') if heading else ''
    pages = [(title, first)] + [(titles[int(number)][0], text) for number, text in zip(rest[::2], rest[1::2])]
    return [(title, text) for title, text in _move_numbers(pages) if text.strip()]

def _move_numbers(pages: List[Tuple[str, str]]) -> List[Tuple[str, str]]:
    # The contents can point at the name of a chapter with its number standing above it
    moved = pages[:1]
    for title, text in pages[1:]:
        before, lines = moved[-1], moved[-1][1].strip().split('\n')
        is_number = HEADING_LINE.match(lines[-1].strip()) or len(lines) == 1 and PAGE_NUMBER.match(lines[0])
        # A few in a row are a list of chapters
        if is_number and not (len(lines) > 1 and HEADING_LINE.match(lines[-2].strip())):
            moved[-1] = (before[0], '\n'.join(lines[:-1]))
            text = f'{lines[-1]}\n{text}'
        moved.append((title, text))
    return moved

def _epub_detail(source: epub.EpubBook, name: str) -> str:
    found = source.get_metadata('DC', name)
    return (found[0][0] or '').strip() if found else ''

def _epub_cover(source: epub.EpubBook) -> Optional[bytes]:
    named = [details.get('content') for _, details in source.get_metadata('OPF', 'cover')]
    for item in source.get_items():
        is_named = item.id in named or 'cover-image' in (getattr(item, 'properties', None) or [])
        if isinstance(item, epub.EpubCover) or is_named and item.media_type.startswith('image/'):
            return _open_picture(item.get_content())
    return None

def _open_picture(data: bytes) -> Optional[bytes]:
    try:
        return _picture(Image.open(io.BytesIO(data)))
    # A book reads fine without its cover
    except (OSError, ValueError, Image.DecompressionBombError) as e:
        logger.error(f"Failed to read the cover: {e}")
        return None

def _picture(image: Image.Image) -> bytes:
    image = image.convert('RGB')
    image.thumbnail(COVER_SIZE)
    data = io.BytesIO()
    image.save(data, 'JPEG', quality=88)
    return data.getvalue()

def _read_docx(path: str) -> Book:
    document = Document(path)
    details = document.core_properties
    chapters = _split_at_styles([(paragraph.style.name, paragraph.text) for paragraph in document.paragraphs])
    return Book(details.title or '', details.author or '', chapters=chapters)

def _split_at_styles(paragraphs: List[Tuple[str, str]]) -> List[Chapter]:
    if not any(style == 'Heading 1' and text.strip() for style, text in paragraphs):
        return _split_at_headings('\n'.join(text for _, text in paragraphs).split('\n'))
    starts = ['Title', 'Heading 1']
    # One big heading is the book's name, its chapters are the next size
    if len([style for style, text in paragraphs if style == 'Heading 1' and text.strip()]) == 1:
        starts.append('Heading 2')
    chapters = [Chapter('', '')]
    for style, text in paragraphs:
        if style in starts and text.strip():
            chapters.append(Chapter(text, text))
        else:
            chapters[-1].text += f'\n{text}'
    return _drop_empty_headings(chapters)

def _read_odt(path: str) -> Book:
    with zipfile.ZipFile(path) as file:
        content = BeautifulSoup(file.read('content.xml'), 'xml')
        details = BeautifulSoup(file.read('meta.xml') if 'meta.xml' in file.namelist() else b'', 'xml')
    # Deleted text stays in the file when changes are tracked
    for tag in content.find_all(['note', 'annotation', 'tracked-changes', 'table-of-content', 'svg:title', 'svg:desc']):
        tag.decompose()
    for tag in content.find_all(['s', 'tab', 'line-break']):
        tag.replace_with('\n' if tag.name == 'line-break' else ' ')
    # The caption of a picture is a paragraph inside a paragraph
    for tag in reversed(content.find_all(['h', 'p'])):
        around = tag.find_parents(['h', 'p'])
        if around:
            around[-1].insert_after(tag)
    paragraphs = [(_odt_style(tag), tag.get_text()) for tag in content.find_all(['h', 'p'])]
    # The other creator is whoever saved it last
    author = _tag_text(details.find('initial-creator') or details.find('creator'))
    title, language = [_tag_text(details.find(name)) for name in ('title', 'language')]
    return Book(title, author, language, chapters=_split_at_styles(paragraphs))

def _odt_style(tag: Tag) -> str:
    return f"Heading {tag.get('text:outline-level', 1)}" if tag.name == 'h' else ''

def _tag_text(tag: Optional[Tag]) -> str:
    return ' '.join(tag.get_text(' ').split()) if tag else ''

def _read_rtf(path: str) -> Book:
    with open(path, 'rb') as f:
        # RTF itself is plain ASCII, other letters are written as codes
        source = f.read().decode('cp1252', errors='replace')
    # Table cells come out with a line between them
    text = rtf_to_text(source, errors='replace').replace('|', ' ')
    # Emoji come out as two halves
    text = text.encode('utf-16', 'surrogatepass').decode('utf-16', 'replace')
    title, author = [next(iter(re.findall(rf'{{\\{name} ([^{{}}\\]+)}}', source)), '') for name in ('title', 'author')]
    return Book(title, author, chapters=_split_at_headings(text.split('\n')))

def _read_fb2(path: str) -> Book:
    with open(path, 'rb') as f:
        return _fb2_book(f.read())

def _read_zip(path: str) -> Book:
    with zipfile.ZipFile(path) as file:
        names = [name for name in file.namelist() if name.lower().endswith('.fb2')]
        if len(names) != 1:
            raise NarrateError('Only a ZIP with one FB2 book in it can be read. Unzip it and pick the book.')
        return _fb2_book(file.read(names[0]))

def _fb2_book(data: bytes) -> Book:
    soup = BeautifulSoup(data, 'xml')
    # The other bodies are notes, sometimes the book goes on in one without a name
    body, *others = [body for body in soup.find_all('body') if body.get('name') not in ('notes', 'comments', 'footnotes')]
    for other in others:
        body.extend(list(other.contents))
    details = soup.find('title-info')
    author = details.find('author')
    names = [_tag_text(author.find(name)) for name in ('first-name', 'middle-name', 'last-name')] if author else []
    cover = _fb2_cover(soup, details)
    for link in body.find_all('a', type='note'):
        link.decompose()
    # Here it's a name for some words, not a style sheet
    for tag in body.find_all('style'):
        tag.unwrap()
    titles = []
    for section in body.find_all('section'):
        title = section.find('title', recursive=False)
        # Parts and their chapters, below that it's every little section
        if title and len([parent for parent in section.find_parents('section') if parent.find('title', recursive=False)]) < 2:
            section.insert_before(CHAPTER_MARK.format(len(titles)))
            titles.append(_tag_text(title))
    chapters = _split_at_marks(_html_text(body), titles)
    return Book(_tag_text(details.find('book-title')), ' '.join(name for name in names if name), _tag_text(details.find('lang')), cover, chapters)

def _fb2_cover(soup: BeautifulSoup, details: Tag) -> Optional[bytes]:
    page = details.find('coverpage')
    image = page.find('image') if page else None
    link = next((value for name, value in image.attrs.items() if name.endswith('href')), '') if image else ''
    data = soup.find('binary', id=link.lstrip('#')) if link else None
    try:
        return _open_picture(base64.b64decode(data.get_text())) if data else None
    except ValueError as e:
        logger.error(f"Failed to read the cover: {e}")
        return None

def _read_markdown(path: str) -> Book:
    with open(path, 'rb') as f:
        text = _decode(f.read()).replace('\r\n', '\n')
    settings = MARKDOWN_SETTINGS.match(text)
    text = MARKDOWN_LINK.sub(r'\1', MARKDOWN_NOTES.sub('', MARKDOWN_SETTINGS.sub('', text)))
    book = _html_book(BeautifulSoup(MarkdownIt().enable('table').render(text), 'html.parser'))
    if settings:
        book.title, book.author = [next(iter(re.findall(rf'^{name}: *["\']?(.*?)["\']?$', settings.group(), re.MULTILINE)), '') for name in ('title', 'author')]
    return book

def _read_kindle(path: str) -> Book:
    source = KindleBook(path)
    soup = BeautifulSoup(source.html(), 'html.parser')
    for tag in soup.select('[data-chapter]'):
        tag.insert_before(CHAPTER_MARK.format(tag['data-chapter']))
    # Some books have their chapters in smaller headings, the contents page knows which
    names = {_tag_text(link) for link in soup.select('a[href^="kindle:pos"]')}
    chapters = _split_at_marks(_html_text(soup), source.chapter_titles) if source.chapter_titles else _html_book(soup, names).chapters
    cover = source.cover()
    return Book(source.title, source.author, source.language, _open_picture(cover) if cover else None, chapters)

def _read_html(path: str) -> Book:
    with open(path, 'rb') as f:
        return _html_book(BeautifulSoup(f.read(), 'html.parser'))

def _html_book(soup: BeautifulSoup, names: Container[str] = ()) -> Book:
    title = soup.title.get_text() if soup.title else ''
    headings = [tag for tag in soup.find_all(['h1', 'h2', 'h3', 'h4', 'h5', 'h6']) if tag.name in ('h1', 'h2') or _tag_text(tag) in names]
    if not headings:
        return Book(title, chapters=_split_at_headings(_html_text(soup).split('\n')))
    titles = [_tag_text(heading) for heading in headings]
    for number, heading in enumerate(headings):
        heading.insert_before(CHAPTER_MARK.format(number))
    return Book(title, chapters=_split_at_marks(_html_text(soup), titles))

def _split_at_marks(text: str, titles: List[str]) -> List[Chapter]:
    first, *rest = CHAPTER_MARKS.split(text)
    chapters = [Chapter('', first)] + [Chapter(titles[int(number)], text) for number, text in zip(rest[::2], rest[1::2])]
    return _drop_empty_headings(chapters)

def _html_text(soup: Tag) -> str:
    for tag in soup.select(UNREAD_TAGS):
        tag.decompose()
    for tag in soup.find_all('sup'):
        if re.fullmatch(r'\W*\d*\W*', tag.get_text()):
            tag.decompose()
    # Comments and the like count as text for BeautifulSoup
    for note in soup.find_all(string=lambda text: isinstance(text, PreformattedString)):
        note.extract()
    page = soup.body or soup
    # The file's own line breaks mean nothing, a bold word stays inside its sentence
    for words in page.find_all(string=True):
        line = re.sub(r'\s+', ' ', words)
        # Replacing is slow in a long book
        if line != words:
            words.replace_with(line)
    for tag in page.find_all('hr'):
        tag.replace_with(f'\n{SCENE_BREAK}\n')
    for tag in page.find_all('br'):
        tag.replace_with('\n')
    for tag in page.find_all(['td', 'th']):
        tag.append(' ')
    for tag in page.find_all(BLOCK_TAGS):
        tag.insert(0, '\n')
        tag.append('\n')
    return page.get_text()

READERS: Dict[str, Callable[[str], Book]] = {
    '.epub': _read_epub,
    '.pdf': _read_pdf,
    '.fb2': _read_fb2,
    '.zip': _read_zip,
    '.mobi': _read_kindle,
    '.azw3': _read_kindle,
    '.azw': _read_kindle,
    '.prc': _read_kindle,
    '.docx': _read_docx,
    '.odt': _read_odt,
    '.rtf': _read_rtf,
    '.txt': _read_txt,
    '.md': _read_markdown,
    '.html': _read_html,
    '.htm': _read_html,
}
