import os
import re
import shutil
import threading
import time
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import soundfile as sf

from narrateai.book import Book
from narrateai.config import Config, read_json, replace_file, write_json
from narrateai.errors import NarrateError
from narrateai.narrator import SAMPLE_RATE
from narrateai.script import Words, leave_out, write_script

from loguru import logger

# Chapter and part, both from 0
PartId = Tuple[int, int]
START = {'chapter': 0, 'part': 0, 'seconds': 0}

class Audiobook:
    def __init__(self, folder: str):
        self.folder = folder
        self.id = os.path.basename(folder)
        self.details = read_json(os.path.join(folder, 'book.json'))
        self.title: str = self.details['title']
        self.author: str = self.details['author']
        self.chapters: List[Dict[str, Any]] = self.details['chapters']
        self.parts: List[PartId] = [(i, j) for i, chapter in enumerate(self.chapters) for j in range(len(chapter['parts']))]

    def part_path(self, part: PartId) -> str:
        return os.path.join(self.folder, 'parts', f'{part[0] + 1:04d}-{part[1] + 1:04d}.flac')

    def cover_path(self) -> Optional[str]:
        path = os.path.join(self.folder, 'cover.jpg')
        return path if os.path.exists(path) else None

    def missing_parts(self) -> List[PartId]:
        made = set(os.listdir(os.path.join(self.folder, 'parts')))
        return [part for part in self.parts if os.path.basename(self.part_path(part)) not in made]

    def text_length(self, parts: List[PartId]) -> int:
        return sum(len(text) for i, j in parts for text, _ in self.chapters[i]['parts'][j])

    def save_part(self, part: PartId, audio: np.ndarray) -> None:
        path = self.part_path(part)
        sf.write(f'{path}.tmp', audio, SAMPLE_RATE, format='FLAC')
        # A part with its real name is always whole, that's how carrying on knows what's left
        replace_file(f'{path}.tmp', path)

    def save_format(self, kind: str) -> None:
        self.details['format'] = kind
        write_json(os.path.join(self.folder, 'book.json'), self.details)

    def seconds(self, part: PartId) -> float:
        return _seconds(self.part_path(part))

class Library:
    def __init__(self, config: Config):
        self.config = config
        self.folder = config.get('paths.library')
        os.makedirs(self.folder, exist_ok=True)
        self.lock = threading.Lock()

    def books(self) -> List[Audiobook]:
        books = []
        # A .tmp folder is a book that never got fully added
        for name in [name for name in os.listdir(self.folder) if not name.endswith('.tmp')]:
            try:
                books.append(Audiobook(os.path.join(self.folder, name)))
            # One broken book shouldn't hide the others
            except (OSError, ValueError, KeyError) as e:
                logger.error(f"Failed to open {name} in the library: {e}")
        return sorted(books, key=lambda book: book.details['added'], reverse=True)

    def get(self, book_id: str) -> Audiobook:
        # The page sends the id back, so it has to be a folder that is really here
        if book_id not in os.listdir(self.folder):
            raise NarrateError("This book isn't in the library anymore.")
        return Audiobook(os.path.join(self.folder, book_id))

    def add(self, book: Book, language: str, voice: str, speed: float, words: Words, kind: str) -> Audiobook:
        # The book's own words win over the ones for all books
        words = self.config.get('words') + words
        narration, reading = self.config.get('narration'), self.config.get('reading')
        chapters = [{'title': chapter.title, 'parts': write_script(leave_out(chapter.text, chapter.title if chapter.is_named else '', reading), language, narration['pauses'], words)}
                    for chapter in book.chapters if chapter.picked]
        chapters = [chapter for chapter in chapters if chapter['parts']]
        if not chapters:
            raise NarrateError('Pick at least one chapter with some text.')
        folder = free_path(os.path.join(self.folder, safe_name(book.title)))
        # Shows up in the library only once everything is in it
        with_parts = os.path.join(f'{folder}.tmp', 'parts')
        shutil.rmtree(f'{folder}.tmp', ignore_errors=True)
        os.makedirs(with_parts)
        if book.cover:
            with open(os.path.join(f'{folder}.tmp', 'cover.jpg'), 'wb') as f:
                f.write(book.cover)
        write_json(os.path.join(f'{folder}.tmp', 'book.json'), {
            'title': book.title, 'author': book.author, 'added': time.time(),
            'language': language, 'voice': voice, 'speed': speed, 'loudness': narration['loudness'],
            'format': kind, 'chapters': chapters})
        replace_file(f'{folder}.tmp', folder)
        return Audiobook(folder)

    def delete(self, book_id: str) -> None:
        shutil.rmtree(self.get(book_id).folder)
        # The next book can get the same folder
        _seconds.cache_clear()

    def place(self, book_id: str) -> Dict[str, float]:
        return self._state(book_id).get('place', START)

    def save_place(self, book_id: str, chapter: int, part: int, seconds: float) -> None:
        self._save_state(book_id, 'place', {'chapter': int(chapter), 'part': int(part), 'seconds': float(seconds)})

    def files(self, book_id: str) -> List[str]:
        return [path for path in self._state(book_id).get('files', []) if os.path.exists(path)]

    def save_files(self, book_id: str, paths: List[str]) -> None:
        self._save_state(book_id, 'files', paths)

    def _state(self, book_id: str) -> Dict[str, Any]:
        path = os.path.join(self.get(book_id).folder, 'state.json')
        try:
            return read_json(path)
        except (FileNotFoundError, ValueError):
            return {}

    def _save_state(self, book_id: str, key: str, value: Any) -> None:
        with self.lock:
            state = self._state(book_id)
            write_json(os.path.join(self.folder, book_id, 'state.json'), {**state, key: value})

# A finished part never changes
@lru_cache(maxsize=100000)
def _seconds(path: str) -> float:
    return sf.info(path).duration

def safe_name(title: str) -> str:
    name = re.sub(r'[<>:"/\\|?*.\x00-\x1f\x7f]+', ' ', title)
    # Windows drops dots and spaces at the end by itself
    name = ' '.join(name.split())[:60].strip(' .') or 'Book'
    is_reserved = re.fullmatch(r'(?i)con|prn|aux|nul|com\d|lpt\d', name)
    return f'{name} book' if is_reserved else name

def free_path(path: str, extension: str = '') -> str:
    free, number = f'{path}{extension}', 2
    while os.path.exists(free):
        free = f'{path} {number}{extension}'
        number += 1
    return free
