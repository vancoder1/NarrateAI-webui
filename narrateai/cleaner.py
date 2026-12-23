import re
from collections import Counter
from typing import List, Set

from narrateai.book import SCENE_BREAK

LINK = re.compile(r'(https?://|www\.)[^\s()<>\[\]]+|[^\s()<>\[\]]+@[^\s()<>\[\]]+\.\w+')
MARKDOWN_LINK = re.compile(r'!?\[([^\]\n]+)\]\([^)\n]*\)')
NOTE_MARK = re.compile(r'\[\d{1,3}\]|\[(?:Illustration|Ilustración|Image)[^\]]*\]|[⁰¹²³⁴-⁹]+|(?<=\w)[†‡]')
INVISIBLE = re.compile('[\u00ad\u200b-\u200f\u2060\ufeff\x00-\x08\x0b\x0c\x0e-\x1f\ufffe]')
LIGATURES = str.maketrans({'ﬀ': 'ff', 'ﬁ': 'fi', 'ﬂ': 'fl', 'ﬃ': 'ffi', 'ﬄ': 'ffl', '\u00a0': ' ', '\u2028': '\n', '\u2029': '\n'})
SCENE_LINE = re.compile(r'^[\s*#~•·⁂—–_=-]+$')
PAGE_NUMBER = re.compile(r'^\W*(page\s+)?(\d{1,4}|(?=[ivxl])(x[lc]|l?x{0,3})(ix|iv|v?i{0,3}))(\s*(of|/)\s*\d+)?\W*$', re.IGNORECASE)
NUMBER_WORDS = ('one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|'
                'twenty|thirty|forty|fifty|the first|the second|the third|first|second|third|primera|segunda|tercera|primero|segundo|tercero|premier|première|deuxième|primo|secondo|terzo')
# Needs a number or nothing after it, or "Part of me agreed" would start a chapter
HEADING_LINE = re.compile(
    r'^((?i:chapter|part|book|appendix|capítulo|parte|libro|chapitre|partie|livre|capitolo|अध्याय|भाग)\s+'
    rf'(\d+|[IVXLC]+|(?i:{NUMBER_WORDS})([ -](?i:{NUMBER_WORDS}))?|[A-D])'
    r'|(?i:prologue|epilogue|introduction|foreword|preface|afterword|prólogo|epílogo|introducción|introdução|épilogue|prologo|epilogo|introduzione))'
    r'([\s.:—–-]+[^\sa-zß-öø-ÿ].{0,200})?[.:]?$'
    r'|^第[\d一二三四五六七八九十百千〇零]+[章回節节話话部卷巻].{0,40}$')
SENTENCE_END = re.compile(r'[.!?…:。！？]["”’»)\]」』]*$')
# Chinese and Japanese don't put spaces between words
UNSPACED = re.compile(r'[\u3000-\u30ff\u4e00-\u9fff\uff00-\uffef]')
# How many lines at the top and bottom of a page can be a header
EDGE_LINES = 2
# The same line on this many pages is a header
HEADER_PAGES = 3
# A chapter's name can take a few lines, more than this is its text already
TITLE_LINES = 3
# Lines shorter than this were cut to fit a page, longer ones are whole paragraphs
WRAPPED_WIDTH = 120

def clean_text(text: str) -> str:
    text = INVISIBLE.sub('', text.translate(LIGATURES))
    text = NOTE_MARK.sub('', LINK.sub('', MARKDOWN_LINK.sub(r'\1', text)))
    paragraphs = [_clean_paragraph(line) for line in text.split('\n')]
    return '\n\n'.join(paragraph for paragraph in paragraphs if paragraph)

def _clean_paragraph(line: str) -> str:
    line = ' '.join(line.split())
    if line and SCENE_LINE.match(line):
        return SCENE_BREAK
    # What a removed link or note leaves behind
    line = ' '.join(re.sub(r'\(\s*\)|\[\s*\]|<\s*>', '', line).split())
    return re.sub(r'\s+([.,;:!?])(?=\s|$)', r'\1', line) if re.search(r'\w', line) else ''

def join_lines(text: str) -> str:
    # A line ends at the edge of the page there, not where the paragraph does
    lines = text.split('\n')
    widths = sorted(len(line.strip()) for line in lines if line.strip())
    if not widths or widths[int(len(widths) * 0.9)] > WRAPPED_WIDTH:
        return text
    full = widths[int(len(widths) * 0.8)]
    paragraphs = ['']
    title_left = 0
    for number, line in enumerate(lines):
        words, following = line.strip(), ''.join(lines[number + 1:number + 2])
        if not words:
            paragraphs.append('')
            continue
        if title_left and not HEADING_LINE.match(words):
            paragraphs[-1] = _join(paragraphs[-1], words)
            title_left -= 1
            continue
        if HEADING_LINE.match(words):
            paragraphs.append(words)
            title_left = _lines_to_blank(lines[number + 1:])
            if not title_left:
                paragraphs.append('')
            continue
        paragraphs[-1] = _join(paragraphs[-1], words)
        if len(words) < full * 0.8 and (SENTENCE_END.search(words) or _starts_new(following)):
            paragraphs.append('')
    return '\n'.join(paragraph for paragraph in paragraphs if paragraph)

def _lines_to_blank(lines: List[str]) -> int:
    for number, line in enumerate(lines[:TITLE_LINES]):
        if not line.strip():
            return number
        if HEADING_LINE.match(line.strip()):
            return 0
    return 0

def _join(start: str, words: str) -> str:
    if start.endswith('-') and start[-2:-1].isalpha() and words[:1].islower():
        return start[:-1] + words
    is_unspaced = start and UNSPACED.match(start[-1]) and UNSPACED.match(words)
    return f'{start} {words}' if start and not is_unspaced else start + words

def _starts_new(line: str) -> bool:
    return not line.strip()[:1].islower()

def drop_headers(pages: List[List[str]]) -> List[List[str]]:
    edges = Counter()
    for page in pages:
        edges.update({_header_key(line) for line in page[:EDGE_LINES] + page[-EDGE_LINES:]})
    seen: Set[str] = set()
    return [_drop_edges(page, edges, seen) for page in pages]

def _drop_edges(page: List[str], edges: Counter, seen: Set[str]) -> List[str]:
    def is_header(line: str) -> bool:
        key = _header_key(line)
        # The first "Chapter 3" starts the chapter, the ones on the next pages only repeat it
        is_first_heading = bool(HEADING_LINE.match(line.strip())) and key not in seen
        seen.add(key)
        return not is_first_heading and (bool(PAGE_NUMBER.match(line)) or edges[key] >= HEADER_PAGES)

    start, end = 0, len(page)
    while start < min(EDGE_LINES, end) and is_header(page[start]):
        start += 1
    while end > max(len(page) - EDGE_LINES, start) and is_header(page[end - 1]):
        end -= 1
    return page[start:end]

def _header_key(line: str) -> str:
    line = line.strip()
    # Page numbers change from page to page, chapter numbers tell chapters apart
    return line if HEADING_LINE.match(line) else re.sub(r'\d+', '#', line).lower()
