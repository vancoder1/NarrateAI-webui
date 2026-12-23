import re
from dataclasses import dataclass, field
from typing import List, Optional

SCENE_BREAK = '***'
# Pages of a book nobody wants to hear, still there to tick
SKIPPED_TITLES = re.compile(
    r'^\W*(cover|title page|half title|(table of )?contents|list of (illustrations|figures|tables|maps)|copyright.*|imprint|colophon|index|(foot|end)?notes|bibliography|references|'
    r'also by.*|(other )?books by.*|about the (author|publisher).*|praise for.*|newsletter.*|.*project gutenberg.*|'
    r'cubierta|portada|índice|créditos|couverture|sommaire|table des matières|copertina|indice|sommario|capa|sumário|目次|目录|目錄|奥付|版权.*)\W*$',
    re.IGNORECASE)
SMALL_PRINT = re.compile(r'all rights reserved|\bISBN\b|todos los derechos reservados|tous droits réservés|tutti i diritti riservati', re.IGNORECASE)
# A whole chapter can mention an ISBN too
SMALL_PRINT_LENGTH = 6000
SCRIPTS = [('ja', r'[\u3040-\u30ff]'), ('zh', r'[\u4e00-\u9fff]'), ('hi', r'[\u0900-\u097f]'), ('ru', r'[\u0400-\u04ff]'),
           ('ko', r'[\uac00-\ud7af]'), ('ar', r'[\u0600-\u06ff]'), ('el', r'[\u0370-\u03ff]'), ('he', r'[\u0590-\u05ff]')]
COMMON_WORDS = {
    'en': 'the and of to was that with his her had not she they',
    'es': 'el los las una que del con por para pero como más había',
    'fr': 'le les des une est dans qui pas pour vous avec elle était',
    'it': 'il gli della che non una per sono con più era nel anche',
    'pt': 'os uma não que com para mais ele ela como mas foi seu',
    'de': 'der die und das nicht ist ich ein sie mit sich den war',
}
# Enough to tell the language, the whole book would take a while
LANGUAGE_SAMPLE = 20000

@dataclass
class Chapter:
    title: str
    text: str
    picked: bool = True
    # Without a name of its own it's called like its first words, and those are part of the text
    is_named: bool = True

@dataclass
class Book:
    title: str
    author: str = ''
    # Two letters like en, or en-gb when the book says so
    language: str = ''
    cover: Optional[bytes] = None
    chapters: List[Chapter] = field(default_factory=list)

def is_worth_reading(title: str) -> bool:
    return not SKIPPED_TITLES.match(title)

def is_small_print(text: str) -> bool:
    return len(text) < SMALL_PRINT_LENGTH and bool(SMALL_PRINT.search(text))

def guess_language(text: str, declared: str) -> str:
    sample = text[:LANGUAGE_SAMPLE]
    letters = len(re.findall(r'[^\W\d_]', sample))
    for language, letter in SCRIPTS:
        # Japanese is mostly Chinese characters, a fifth of its own ones is plenty
        if letters and len(re.findall(letter, sample)) > letters / 5:
            return language
    # Books say English when nobody set it, so only trust the rest
    if declared and not declared.lower().startswith('en'):
        return declared.lower()
    words = re.findall(r'[^\W\d_]+', sample.lower())
    counts = {language: sum(words.count(word) for word in common.split()) for language, common in COMMON_WORDS.items()}
    best = max(counts, key=counts.get)
    if best == 'en' or not counts[best]:
        return declared.lower() or 'en'
    return best
