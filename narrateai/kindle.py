import re
import struct
from typing import Dict, Iterator, List, Tuple

from bs4 import BeautifulSoup

from narrateai.errors import NarrateError

# The layout is described at https://wiki.mobileread.com/wiki/MOBI
UNPACKED, PACKED = 1, 2
AUTHOR, COVER, TITLE, LANGUAGE = 100, 201, 503, 524
KF8 = 8
NONE = 0xffffffff
# Newer files are many small pages in a row, only the first would count as the book
PAGE_TAGS = re.compile(rb'<head\b.*?</head>|</?(?:html|body)\b[^>]*>|<\?xml[^>]*>|<!DOCTYPE[^>]*>', re.IGNORECASE | re.DOTALL)

# Older files have no headings, only links to a place in the text
LINK = re.compile(rb'<a\b[^>]*\bfilepos=["\']?(\d+)[^>]*>(.*?)</a>', re.IGNORECASE | re.DOTALL)
# Most files say where their contents page is
CONTENTS_PLACE = re.compile(rb'<reference\b(?=[^>]*\btype=["\']?toc\b)[^>]*\bfilepos=["\']?(\d+)', re.IGNORECASE)
# Links closer than this on one page are one list
LINK_GAP = 200
SHORTEST_CONTENTS = 3
CHAPTER_TAG = '<a data-chapter="{}"></a>'

class KindleBook:
    def __init__(self, path: str):
        with open(path, 'rb') as f:
            self.data = f.read()
        if self.data[60:68] != b'BOOKMOBI':
            raise NarrateError("This Kindle file is a kind NarrateAI can't read. Turn it into an EPUB with Calibre first.")
        self.starts = self._record_starts()
        self.header = self._record(0)
        self.encoding = 'cp1252' if self._number(28) == 1252 else 'utf-8'
        self.details = self._read_details()
        start, length = self._number(84), self._number(88)
        self.title = self._detail(TITLE) or self.header[start:start + length].decode(self.encoding, 'replace')
        self.author = self._detail(AUTHOR)
        self.language = self._detail(LANGUAGE)
        self.chapter_titles: List[str] = []

    def _record_starts(self) -> List[int]:
        count, = struct.unpack_from('>H', self.data, 76)
        return [struct.unpack_from('>I', self.data, 78 + 8 * number)[0] for number in range(count)] + [len(self.data)]

    def _record(self, number: int) -> bytes:
        return self.data[self.starts[number]:self.starts[number + 1]]

    def _number(self, position: int) -> int:
        return struct.unpack_from('>I', self.header, position)[0]

    def _read_details(self) -> Dict[int, bytes]:
        details: Dict[int, bytes] = {}
        position = 16 + self._number(20)
        if self.header[position:position + 4] != b'EXTH':
            return details
        count = self._number(position + 8)
        position += 12
        for _ in range(count):
            kind, length = struct.unpack_from('>II', self.header, position)
            details.setdefault(kind, self.header[position + 8:position + length])
            position += length
        return details

    def _detail(self, kind: int) -> str:
        return self.details.get(kind, b'').decode(self.encoding, 'replace')

    def cover(self) -> bytes:
        if COVER not in self.details:
            return b''
        number = self._number(108) + int.from_bytes(self.details[COVER], 'big')
        return self._record(number) if number < len(self.starts) - 1 else b''

    def html(self) -> str:
        compression, _, length, count, _, protection = struct.unpack_from('>HHIHHH', self.header)
        if protection:
            raise NarrateError("This Kindle book is copy-protected, so it can't be read here.")
        if compression not in (UNPACKED, PACKED):
            raise NarrateError("This Kindle file is packed in a way NarrateAI can't read. Turn it into an EPUB with Calibre first.")
        extras = struct.unpack_from('>H', self.header, 242)[0] if self._number(20) >= 228 else 0
        records = [_cut_extras(self._record(number), extras) for number in range(1, count + 1)]
        text = b''.join(_unpack(record) for record in records) if compression == PACKED else b''.join(records)
        text = self._mark_chapters(text[:min(length, self._text_end())])
        return re.sub(r'\s+', ' ', PAGE_TAGS.sub(b'', text).decode(self.encoding, 'replace'))

    def _mark_chapters(self, text: bytes) -> bytes:
        links = _contents_links(text)
        if not links:
            return text
        first = links[0].start()
        page = text.rfind(b'<mbp:pagebreak', max(0, first - 3 * LINK_GAP), first)
        titles = {first if page < 0 else page: 'Contents'}
        for link in links:
            title = BeautifulSoup(link.group(2).decode(self.encoding, 'replace'), 'html.parser').get_text()
            titles.setdefault(int(link.group(1)), title)
        starts = sorted(titles)
        self.chapter_titles = [titles[start] for start in starts]
        marked = text[:starts[0]]
        for number, (start, end) in enumerate(zip(starts, starts[1:] + [len(text)])):
            marked += CHAPTER_TAG.format(number).encode() + text[start:end]
        return marked

    def _text_end(self) -> int:
        # Styles and drawings come after the text in newer files
        if self._number(36) != KF8 or self._number(192) == NONE or self._number(196) < 2:
            return NONE
        flows = self._record(self._number(192))
        return struct.unpack_from('>I', flows, 16)[0] if flows[:4] == b'FDST' else NONE

def _contents_links(text: bytes) -> List[re.Match]:
    place = CONTENTS_PLACE.search(text)
    if place:
        return next(_link_lists(text, int(place.group(1))), [])
    longest = max(_link_lists(text, 0), key=_count_names, default=[])
    return longest if _count_names(longest) >= SHORTEST_CONTENTS else []

def _link_lists(text: bytes, start: int) -> Iterator[List[re.Match]]:
    links: List[re.Match] = []
    for link in LINK.finditer(text, start):
        between = text[links[-1].end():link.start()] if links else b''
        if len(between) > LINK_GAP or b'<mbp:pagebreak' in between:
            yield links
            links = []
        links.append(link)
    if links:
        yield links

def _count_names(links: List[re.Match]) -> int:
    # Links to notes are only a number or a star
    return sum(bool(re.search(rb'[^\W\d_]{2}|[\x80-\xff]{2}', re.sub(rb'<[^>]*>', b'', link.group(2)))) for link in links)

def _cut_extras(record: bytes, extras: int) -> bytes:
    # Every bit is one more thing after the text, its size is written backwards at the end
    for bit in range(15, 0, -1):
        if extras >> bit & 1:
            record = record[:-_size_at_end(record)]
    # The first bit is a letter cut in half, the next record has it whole
    return record[:-(record[-1] & 3) - 1] if extras & 1 and record else record

def _size_at_end(record: bytes) -> int:
    size = 0
    for shift, byte in enumerate(reversed(record[-4:])):
        size |= (byte & 0x7f) << 7 * shift
        if byte & 0x80:
            break
    return size

def _unpack(record: bytes) -> bytes:
    text = bytearray()
    position = 0
    while position < len(record):
        byte = record[position]
        position += 1
        if 1 <= byte <= 8:
            text += record[position:position + byte]
            position += byte
        elif byte < 0x80:
            text.append(byte)
        elif byte >= 0xc0:
            text += bytes((0x20, byte ^ 0x80))
        else:
            distance, length = _repeat(byte, record[position])
            position += 1
            # Can overlap with what it's adding, so one at a time
            for _ in range(length):
                text.append(text[-distance])
    return bytes(text)

def _repeat(first: int, second: int) -> Tuple[int, int]:
    pair = first << 8 | second
    return pair >> 3 & 0x7ff, (pair & 7) + 3
