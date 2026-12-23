import threading
import time
from dataclasses import dataclass
from typing import Optional, Tuple

from narrateai.config import Config
from narrateai.errors import NarrateError
from narrateai.export import export_book
from narrateai.library import Audiobook, Library
from narrateai.narrator import Narrator

from loguru import logger

# Seconds of audio, less than this says little about the speed
MEASURED_AUDIO = 300

@dataclass
class Job:
    book_id: str
    title: str
    kind: str
    # Letters, because parts are not all as long
    total: int
    done: int = 0
    exported: float = 0
    is_exporting: bool = False
    # Only what was made since the start tells how fast it goes
    made: int = 0
    audio: float = 0
    spent: float = 0

class Studio:
    def __init__(self, config: Config, library: Library, narrator: Narrator):
        self.config = config
        self.library = library
        self.narrator = narrator
        self.job: Optional[Job] = None
        self.finished_jobs = 0
        self.error = ''
        self.failed_id = ''
        self.lock = threading.Lock()
        self.stopping = threading.Event()
        self.thread: Optional[threading.Thread] = None

    def start(self, book_id: str, kind: str) -> None:
        with self.lock:
            if self.job:
                raise NarrateError(f'"{self.job.title}" is being made now. Stop it first, or wait until it\'s done.')
            book = self.library.get(book_id)
            total = book.text_length(book.parts)
            self.job = Job(book_id, book.title, kind, total, total - book.text_length(book.missing_parts()))
            self.error = ''
            self.stopping.clear()
            # Closing the program doesn't wait for the book, it carries on next time
            self.thread = threading.Thread(target=self._work, args=(book, self.job), daemon=True)
            self.thread.start()

    def stop(self) -> None:
        self.stopping.set()

    def wait(self) -> None:
        if self.thread:
            self.thread.join()

    def _work(self, book: Audiobook, job: Job) -> None:
        try:
            self._narrate(book, job)
            if not self.stopping.is_set():
                job.is_exporting = True
                self.library.save_files(book.id, export_book(book, job.kind, self.config.get('paths.outputs'), self.config.get('files'), self._show_export))
                logger.info('The audiobook is done')
        except _Stopped:
            pass
        # Nobody sees an error in a thread, so the page shows it
        except Exception as e:
            logger.exception('Failed to make the audiobook')
            self.error, self.failed_id = str(e), book.id
        finally:
            if self.config.get('narration.free_card'):
                self.narrator.forget()
            self.finished_jobs += 1
            self.job = None

    def _narrate(self, book: Audiobook, job: Job) -> None:
        details = book.details
        # Books from before this was a setting don't have it
        loudness = details.get('loudness', self.config.get('narration.loudness'))
        missing = book.missing_parts()
        first = missing[0] if missing else None
        for part in missing:
            if self.stopping.is_set():
                return
            started = time.monotonic()
            pieces = book.chapters[part[0]]['parts'][part[1]]
            book.save_part(part, self.narrator.narrate(pieces, details['language'], details['voice'], details['speed'], loudness))
            length = book.text_length([part])
            job.done += length
            # The first part waits for the model to load, so it doesn't count
            if part != first:
                job.made += length
                job.audio += book.seconds(part)
                job.spent += time.monotonic() - started
        if job.audio > MEASURED_AUDIO:
            self.config.set(f'pace.{self.narrator.device()}', round(job.audio / job.spent, 1))

    def _show_export(self, done: float) -> None:
        self.job.exported = done
        if self.stopping.is_set():
            raise _Stopped

    def guess_seconds(self, letters: int, language: str, speed: float) -> Tuple[float, float]:
        # How long the audiobook gets, and how long making it takes
        length = letters / self.config.get(f'languages.{language}.letters_per_second') / speed
        return length, length / self.config.get(f'pace.{self.narrator.device()}')

    def seconds_left(self) -> Optional[float]:
        job = self.job
        if not job or not job.made or job.is_exporting:
            return None
        return job.spent / job.made * (job.total - job.done)

class _Stopped(Exception):
    pass
