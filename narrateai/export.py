import os
import shutil
from fractions import Fraction
from typing import Any, Callable, Dict, Iterator, List, Optional

import av
import soundfile as sf

from narrateai.config import replace_file
from narrateai.library import Audiobook, PartId, free_path, safe_name
from narrateai.narrator import SAMPLE_RATE

from loguru import logger

FORMATS = {
    'm4b': 'One M4B with chapters',
    'mp3': 'One MP3',
    'mp3_chapters': 'An MP3 for every chapter',
    'opus': 'One Opus, the smallest',
    'flac': 'One FLAC, the best sound',
}
CODECS = {'.m4b': ('mp4', 'aac'), '.mp3': ('mp3', 'libmp3lame'), '.opus': ('ogg', 'libopus'), '.flac': ('flac', 'flac')}
# Opus sounds as good with half of it
BIT_RATE_SHARES = {'libopus': 0.5}
# There is no place for a picture in them
NO_COVERS = ['ogg']

def export_book(book: Audiobook, kind: str, folder: str, settings: Dict[str, Any], progress: Callable[[float], None]) -> List[str]:
    os.makedirs(folder, exist_ok=True)
    logger.info(f"Putting the {kind} together...")
    name = settings['name'].format(title=book.title, author=book.author) if book.author else book.title
    path = os.path.join(folder, safe_name(name))
    writer = _Writer(book, settings['quality'], progress)
    if kind != 'mp3_chapters':
        return [writer.write_file(free_path(path, f'.{kind}'), book.parts, {'title': book.title})]
    target = free_path(path)
    shutil.rmtree(f'{target}.tmp', ignore_errors=True)
    os.makedirs(f'{target}.tmp')
    names = []
    for number, chapter in enumerate(book.chapters):
        names.append(f"{number + 1:02d} {safe_name(chapter['title'])}.mp3")
        parts = [part for part in book.parts if part[0] == number]
        writer.write_file(os.path.join(f'{target}.tmp', names[-1]), parts, {'title': chapter['title'], 'track': f'{number + 1}/{len(book.chapters)}'})
    replace_file(f'{target}.tmp', target)
    return [os.path.join(target, name) for name in names]

class _Writer:
    def __init__(self, book: Audiobook, quality: int, progress: Callable[[float], None]):
        self.book = book
        self.quality = quality
        self.progress = progress
        self.written = 0

    def write_file(self, path: str, parts: List[PartId], tags: Dict[str, str]) -> str:
        container, codec = CODECS[os.path.splitext(path)[1]]
        with av.open(f'{path}.tmp', 'w', format=container) as out:
            out.metadata.update({'artist': self.book.author, 'album': self.book.title, 'genre': 'Audiobook', **tags})
            if len({chapter for chapter, _ in parts}) > 1:
                out.set_chapters(self._chapter_marks(parts))
            stream = out.add_stream(codec, rate=SAMPLE_RATE, layout='mono')
            stream.codec_context.bit_rate = int(self.quality * BIT_RATE_SHARES.get(codec, 1))
            cover = self._cover_packet(out) if container not in NO_COVERS else None
            if cover:
                out.mux(cover)
            for frame in self._frames(parts):
                out.mux(stream.encode(frame))
            out.mux(stream.encode(None))
        replace_file(f'{path}.tmp', path)
        return path

    def _chapter_marks(self, parts: List[PartId]) -> List[dict]:
        marks, position = [], 0
        for chapter, part in parts:
            if not marks or marks[-1]['id'] != chapter:
                marks.append({'id': chapter, 'start': position, 'end': position, 'time_base': Fraction(1, SAMPLE_RATE),
                              'metadata': {'title': self.book.chapters[chapter]['title']}})
            position += sf.info(self.book.part_path((chapter, part))).frames
            marks[-1]['end'] = position
        return marks

    def _cover_packet(self, out: av.container.OutputContainer) -> Optional[av.Packet]:
        path = self.book.cover_path()
        if path is None:
            return None
        with av.open(path) as picture:
            source = picture.streams.video[0]
            stream = out.add_stream_from_template(source)
            stream.disposition = av.stream.Disposition.attached_pic
            packet = next(picture.demux(source))
        packet.stream = stream
        packet.pts = packet.dts = 0
        return packet

    def _frames(self, parts: List[PartId]) -> Iterator[av.AudioFrame]:
        position = 0
        for part in parts:
            audio, _ = sf.read(self.book.part_path(part), dtype='float32')
            frame = av.AudioFrame.from_ndarray(audio[None, :], format='fltp', layout='mono')
            frame.sample_rate = SAMPLE_RATE
            frame.pts = position
            position += len(audio)
            yield frame
            self.written += 1
            self.progress(self.written / len(self.book.parts))
