import re
from typing import Dict, List, Tuple

from narrateai.book import SCENE_BREAK
from narrateai.cleaner import SENTENCE_END, UNSPACED

# Kokoro takes 510 sounds at once and drops the rest, these letters have more sounds each
PIECE_LENGTHS = {'z': 100, 'j': 150, 'h': 240}
PIECE_LENGTH = 300
# A part is about a minute, that's what gets lost when narrating stops
PIECES_IN_PART = 3
TITLE_LENGTH = 100
SENTENCE = re.compile(r'.+?(?:[.!?…।]+["”’»)\]]*(?=\s)|[。！？]+["”’」』）)]*|$)\s*', re.DOTALL)
SHORTENED = re.compile(r'(?:\b(?:Mr|Mrs|Ms|Dr|St|Prof|Sr|Jr|Capt|Col|Gen|Lt|Sgt|Rev|No|vs|cf|Sra|Mme|Mlle|Dott|[A-Z]))\.\s*$')
CLAUSE = re.compile(r'.+?(?:[,;:—–，、；：]+\s*|$)', re.DOTALL)
ROMAN = r'C{0,3}(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,4})'
NUMBERED = r'(?i:chapter|part|book|act|volume|capítulo|parte|libro|chapitre|partie|livre|capitolo)\s+'
# I only counts in a heading, "the book I read" isn't the book 1
ROMAN_NUMBER = re.compile(rf'(?:(?m:^)({NUMBERED})(?=[IVX]\b|[IVXLC]{{2}})({ROMAN})(?=\s*(?:[.,:(—–-]|(?m:$))|\s+[A-ZÀ-ÖØ-Þ])|\b({NUMBERED})(?=[VX]\b|[IVXLC]{{2}})({ROMAN})(?!\w))')
ROMAN_DIGITS = {'I': 1, 'V': 5, 'X': 10, 'L': 50, 'C': 100}
# Kokoro spells out names in capitals, real short forms are nearly all under five letters
ROUND_BRACKETS = re.compile(r'\s*[(（][^()（）\n]*[)）]')
SQUARE_BRACKETS = re.compile(r'\s*[\[【][^\[\]【】\n]*[\]】]')
CAPITALS = re.compile(r'\b(?=\w*[AEIOUY])[A-ZÀ-ÖØ-Þ]{5,}\b')

# What to say and the seconds of silence after it
Piece = Tuple[str, float]
Words = List[List[str]]

def write_script(text: str, language: str, pauses: Dict[str, float], words: Words) -> List[List[Piece]]:
    pieces = _split_text(_readable(say_it_like(text, words)), PIECE_LENGTHS.get(language, PIECE_LENGTH), pauses)
    parts, length = [], 0
    for piece in pieces:
        if not parts or length + len(piece[0]) > PIECE_LENGTHS.get(language, PIECE_LENGTH) * PIECES_IN_PART:
            parts.append([])
            length = 0
        parts[-1].append(piece)
        length += len(piece[0])
    return parts

def leave_out(text: str, reading: Dict[str, bool]) -> str:
    if not reading['round_brackets']:
        text = ROUND_BRACKETS.sub('', text)
    if not reading['square_brackets']:
        text = SQUARE_BRACKETS.sub('', text)
    if reading['titles']:
        return text
    lines = [line.strip() for line in text.split('\n') if line.strip()]
    first = next((number for number, line in enumerate(lines) if not _is_title(number, line)), len(lines))
    return '\n'.join(lines[first:])

def _is_title(number: int, line: str) -> bool:
    return number < 2 and len(line) <= TITLE_LENGTH and not SENTENCE_END.search(line)

def _readable(text: str) -> str:
    text = ROMAN_NUMBER.sub(lambda found: f'{found.group(1) or found.group(3)}{_roman_value(found.group(2) or found.group(4))}', text)
    return CAPITALS.sub(lambda found: found.group().capitalize(), text)

def _roman_value(number: str) -> int:
    values = [ROMAN_DIGITS[digit] for digit in number]
    return sum(-value if value < following else value for value, following in zip(values, values[1:] + [0]))

def say_it_like(text: str, words: Words) -> str:
    sounds = {word.strip(): sound.strip() for word, sound in words if word.strip() and sound.strip()}
    if not sounds:
        return text
    # Longest first, so "Ann Lee" wins over "Ann"
    pattern = '|'.join(_word_pattern(word) for word in sorted(sounds, key=len, reverse=True))
    return re.sub(pattern, lambda found: sounds.get(found.group()) or sounds[found.group().lower()], text)

def _word_pattern(word: str) -> str:
    # "gaol" also finds "Gaol", but "US" never finds "us"
    pattern = f'(?i:{re.escape(word)})' if word == word.lower() else re.escape(word)
    return pattern if UNSPACED.search(word) else rf'(?<!\w){pattern}(?!\w)'

def _split_text(text: str, limit: int, pauses: Dict[str, float]) -> List[Piece]:
    pieces: List[Piece] = []
    paragraphs = [paragraph.strip() for paragraph in text.split('\n') if paragraph.strip()]
    for number, paragraph in enumerate(paragraphs):
        if paragraph == SCENE_BREAK:
            if pieces:
                pieces[-1] = (pieces[-1][0], pauses['scene'])
            continue
        # Dashes and stars alone make Kokoro mumble
        if not re.search(r'\w', paragraph):
            continue
        said = _pack(_sentences(paragraph), limit)
        pieces += [(words, pauses['sentence']) for words in said[:-1]]
        pieces.append((said[-1], pauses['title' if _is_title(number, paragraph) else 'paragraph']))
    if pieces:
        pieces[-1] = (pieces[-1][0], pauses['chapter'])
    return pieces

def _sentences(paragraph: str) -> List[str]:
    sentences: List[str] = []
    for sentence in SENTENCE.findall(paragraph):
        if sentences and SHORTENED.search(sentences[-1]):
            sentences[-1] += sentence
        else:
            sentences.append(sentence)
    return sentences

def _pack(sentences: List[str], limit: int) -> List[str]:
    packed = ['']
    for sentence in sentences:
        for bit in _cut(sentence, limit):
            if packed[-1] and len(packed[-1]) + len(bit.strip()) > limit:
                packed.append('')
            packed[-1] += bit
    return [words.strip() for words in packed if words.strip()]

def _cut(sentence: str, limit: int) -> List[str]:
    if len(sentence.strip()) <= limit:
        return [sentence]
    bits = CLAUSE.findall(sentence)
    if len(bits) == 1:
        bits = re.findall(r'\S+\s*', sentence)
    if len(bits) == 1:
        return [sentence[i:i + limit] for i in range(0, len(sentence), limit)]
    return [small for bit in bits for small in _cut(bit, limit)]
