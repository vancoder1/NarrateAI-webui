import base64
import dataclasses
import functools
import html
import os
from typing import Any, Callable, Dict, List, Optional, Tuple, Union
from urllib.parse import quote

import gradio as gr
import numpy as np

from narrateai.book import Book, Chapter
from narrateai.cleaner import clean_text
from narrateai.config import Config
from narrateai.errors import NarrateError
from narrateai.export import FORMATS
from narrateai.library import Audiobook, Library
from narrateai.narrator import SAMPLE_RATE, Narrator, even_volume
from narrateai.reader import READERS, read_book
from narrateai.script import Words, say_it_like
from narrateai.studio import Studio

from loguru import logger

PAGE_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'page')
THEME = gr.themes.Base(
    primary_hue=gr.themes.colors.stone,
    neutral_hue=gr.themes.colors.stone,
    radius_size=gr.themes.sizes.radius_sm,
    font=[gr.themes.Font(name) for name in ['Segoe UI', 'Helvetica Neue', 'Arial', 'sans-serif']],
).set(
    # The default greys are too faint to read on white
    body_text_color_subdued='*neutral_500',
    body_text_color_subdued_dark='*neutral_400',
    input_placeholder_color='*neutral_500',
    input_placeholder_color_dark='*neutral_400',
    body_background_fill_dark='*neutral_950',
    block_background_fill_dark='*neutral_900',
    input_background_fill_dark='*neutral_800',
    button_primary_background_fill='*neutral_800',
    button_primary_background_fill_hover='*neutral_700',
    button_primary_background_fill_dark='*neutral_200',
    button_primary_background_fill_hover_dark='*neutral_50',
    button_primary_text_color='white',
    button_primary_text_color_dark='*neutral_900',
    button_secondary_background_fill_dark='*neutral_800',
)
DEVICES = [('Pick for me', 'auto'), ('Processor', 'cpu'), ('NVIDIA graphics card', 'cuda')]
NO_VOICE_YET = {'ru': 'Russian', 'de': 'German', 'ko': 'Korean', 'ar': 'Arabic', 'el': 'Greek', 'he': 'Hebrew'}
NEW_TAB, LIBRARY_TAB = 'new', 'library'
STATUS_SECONDS = 2

class App:
    def __init__(self, config: Config, library: Library, narrator: Narrator, studio: Studio):
        self.config = config
        self.library = library
        self.narrator = narrator
        self.studio = studio
        self.languages: Dict[str, Dict[str, Any]] = config.get('languages')

    def build(self) -> gr.Blocks:
        # No usage reports to Gradio
        with gr.Blocks(title='NarrateAI', analytics_enabled=False) as ui:
            gr.Markdown('# NarrateAI', elem_id='logo')
            open_id = gr.State('')
            with gr.Tabs() as tabs:
                with gr.Tab('New audiobook', id=NEW_TAB):
                    make_button, make_inputs = self._build_new_tab(ui)
                with gr.Tab('Library', id=LIBRARY_TAB) as library_tab:
                    shown = self._build_library_tab(ui, open_id, library_tab)
                with gr.Tab('Settings'):
                    self._build_settings_tab()
            make_button.click(show_errors(self.make), make_inputs, [tabs, open_id]).success(show_errors(self.show_library), open_id, shown)
        return ui

    def _build_new_tab(self, ui: gr.Blocks) -> Tuple[gr.Button, List[gr.components.Component]]:
        narration = self.config.get('narration')
        file = gr.File(label='Your book', file_types=list(READERS), type='filepath', height=140)
        book, fixing = gr.State(), gr.State(0)
        with gr.Column(visible=False) as form:
            with gr.Row():
                cover = gr.HTML(elem_id='cover', min_width=120)
                with gr.Column(scale=4):
                    title = gr.Textbox(label='Title', max_lines=1)
                    author = gr.Textbox(label='Author', max_lines=1)
            with gr.Row(equal_height=True):
                language = gr.Dropdown([(self.languages[code]['name'], code) for code in self.languages], value=narration['language'], label='Language')
                voice = gr.Dropdown(self._voices(narration['language']), value=narration['voice'], label='Voice')
                hear_button = gr.Button('Hear it', scale=0, min_width=110, elem_classes='beside')
            speed = gr.Slider(0.5, 2.0, value=narration['speed'], step=0.05, label='Speed')
            # Without its buttons, one of them would share the sample online
            sample = gr.Audio(label='Sample', autoplay=True, interactive=False, visible=False, buttons=[])
            chapters = gr.CheckboxGroup(label='Chapters to read', show_select_all=True, elem_id='chapters')
            with gr.Accordion('Look through the text', open=False):
                chapter = gr.Dropdown(label='Chapter', type='value')
                text = gr.Textbox(label='What gets read', info=r'Fix or delete anything. A line with \*\*\* is a long pause.', lines=12, max_lines=12)
            with gr.Accordion('How to say names and words', open=False):
                gr.Markdown('Only for this book. The ones for every book are in Settings.', elem_classes='hint')
                words = _words_box('')
                hear_words_button = gr.Button('Hear them')
            kind = gr.Radio([(FORMATS[name], name) for name in FORMATS], value=narration['format'], label='File')
            guess = gr.Markdown(elem_classes='hint')
            make_button = gr.Button('Make the audiobook', variant='primary')

        # The page can be opened again long after the program started
        ui.load(self.last_choices, None, [language, voice, speed, kind], show_progress='hidden')
        opened = [book, fixing, form, cover, title, author, language, voice, chapters, chapter, text, words, sample]
        file.upload(show_errors(self.open_file), [file, language, voice], opened)
        file.clear(lambda: gr.Column(visible=False), None, form)
        language.input(lambda code: gr.Dropdown(choices=self._voices(code), value=self._pick_voice(code, '')), language, voice)
        hear_button.click(show_errors(self.hear_voice), [language, voice, speed], sample)
        hear_words_button.click(show_errors(self.hear_words), [words, language, voice, speed], sample)
        chapter.input(self.switch_chapter, [book, fixing, text, chapter], [book, fixing, text])
        gr.on([chapters.change, language.change, speed.change], self.guess, [book, chapters, language, speed], guess, show_progress='hidden')
        return make_button, [book, fixing, text, title, author, language, voice, speed, chapters, words, kind]

    def _build_library_tab(self, ui: gr.Blocks, open_id: gr.State, tab: gr.Tab) -> List[gr.components.Component]:
        seen = gr.State()
        shelf = gr.HTML(js_on_load=_page('shelf.js'), elem_id='shelf')

        # Gradio marks these, and a method can't be marked
        def playlist(book_id: str) -> Optional[Dict[str, Any]]:
            return self.playlist(book_id)

        def save_place(place: List[Any]) -> None:
            self.save_place(*place)

        player = gr.HTML('', html_template=_page('player.html'), js_on_load=_page('player.js'), server_functions=[playlist, save_place])
        status = gr.Markdown(elem_id='status')
        with gr.Row(visible=False) as making:
            stop_button = gr.Button('Stop')
        with gr.Row(visible=False) as unfinished:
            carry_on_button = gr.Button('Carry on', variant='primary')
        with gr.Column(visible=False) as details:
            files = gr.HTML()
            with gr.Row(equal_height=True):
                kind = gr.Dropdown([(FORMATS[name], name) for name in FORMATS], value=self.config.get('narration.format'), label='File', scale=2)
                file_button = gr.Button('Make this file', scale=1, elem_classes='beside')
            with gr.Row():
                delete_button = gr.Button('Delete this audiobook')
                sure_button = gr.Button('Yes, delete it for good', variant='stop', visible=False)
                keep_button = gr.Button('Keep it', visible=False)

        progress = [status, making, unfinished, details, file_button]
        shown = [shelf, player, files, kind] + progress
        asking = [delete_button, sure_button, keep_button]
        shelf.open(self.pick_book, None, open_id).then(show_errors(self.show_library), open_id, shown)
        # Or the yes would be for another book than the one it was asked about
        open_id.change(self.stop_asking, None, asking, show_progress='hidden')
        gr.on([ui.load, tab.select], show_errors(self.show_library), open_id, shown, show_progress='hidden')
        gr.on([carry_on_button.click, file_button.click], show_errors(self.carry_on), [open_id, kind], None).then(self.show_progress, open_id, progress)
        stop_button.click(self.stop, None, status)
        delete_button.click(lambda: (gr.Button(visible=False), gr.Button(visible=True), gr.Button(visible=True)), None, asking)
        keep_button.click(self.stop_asking, None, asking)
        sure_button.click(show_errors(self.delete), open_id, open_id).then(show_errors(self.show_library), open_id, shown)
        gr.Timer(STATUS_SECONDS).tick(self.keep_up, [open_id, seen], shown + [seen], show_progress='hidden')
        return shown

    def _build_settings_tab(self) -> None:
        gr.Markdown('How to say names and words in every book. A word in small letters also counts with a capital.', elem_classes='hint')
        words = _words_box(lambda: _write_words(self.config.get('words')))
        device = gr.Radio(DEVICES, value=lambda: self.config.get('narration.device'), label='Run on')
        gr.Button('Save settings', variant='primary').click(show_errors(self.save_settings), [words, device], None)

    def last_choices(self) -> Tuple[str, gr.Dropdown, float, str]:
        narration = self.config.get('narration')
        voice = gr.Dropdown(choices=self._voices(narration['language']), value=narration['voice'])
        return narration['language'], voice, narration['speed'], narration['format']

    def open_file(self, path: str, language: str, voice: str) -> List[Any]:
        book = read_book(path)
        code = self._pick_language(book.language, language)
        choices = [(f'{number}. {chapter.title}', number - 1) for number, chapter in enumerate(book.chapters, 1)]
        picked = [number for number, chapter in enumerate(book.chapters) if chapter.picked]
        cover = f'<img src="data:image/jpeg;base64,{base64.b64encode(book.cover).decode()}" alt="Cover">' if book.cover else ''
        return [
            book, picked[0], gr.Column(visible=True), cover, book.title, book.author, code,
            gr.Dropdown(choices=self._voices(code), value=self._pick_voice(code, voice)),
            gr.CheckboxGroup(choices=choices, value=picked), gr.Dropdown(choices=choices, value=picked[0]),
            book.chapters[picked[0]].text, '', gr.Audio(value=None, visible=False),
        ]

    def _pick_language(self, found: str, last: str) -> str:
        if self.languages[last]['code'].split('-')[0] == found:
            return last
        codes = {self.languages[code]['code']: code for code in self.languages}
        if found in codes or found[:2] in codes:
            return codes.get(found) or codes[found[:2]]
        name = NO_VOICE_YET.get(found[:2], f'"{found}"')
        gr.Warning(f'This book looks like {name}, and there is no voice for it yet. It would sound wrong with any other one.')
        return last

    def _voices(self, language: str) -> List[Tuple[str, str]]:
        return [(voice_name(voice), voice) for voice in self.languages[language]['voices']]

    def _pick_voice(self, language: str, last: str) -> str:
        voices = self.languages[language]['voices']
        return last if last in voices else voices[0]

    def hear_voice(self, language: str, voice: str, speed: float) -> gr.Audio:
        return self._hear(self.languages[language]['sample'], language, voice, speed)

    def hear_words(self, lines: str, language: str, voice: str, speed: float) -> gr.Audio:
        words = _read_words(lines)
        if not words:
            raise NarrateError('Write a word and how to say it first, like Hermione = Her my oh nee.')
        return self._hear('. '.join(say_it_like(word, words) for word, _ in words), language, voice, speed)

    def _hear(self, text: str, language: str, voice: str, speed: float) -> gr.Audio:
        audio = even_volume(self.narrator.speak(text, language, voice, speed))
        return gr.Audio(value=(SAMPLE_RATE, (audio * 32767).astype(np.int16)), visible=True)

    def switch_chapter(self, book: Book, fixing: int, text: str, chapter: int) -> Tuple[Book, int, str]:
        book = _with_text(book, fixing, text)
        return book, chapter, book.chapters[chapter].text

    def guess(self, book: Optional[Book], chapters: List[int], language: str, speed: float) -> str:
        if not book:
            return ''
        length, making = self.studio.guess_seconds(sum(len(book.chapters[number].text) for number in chapters), language, speed)
        return f'About {duration(length)} long. Making it takes about {duration(making)} on this computer.'

    def make(self, book: Book, fixing: int, text: str, title: str, author: str, language: str, voice: str, speed: float,
             chapters: List[int], words: str, kind: str) -> Tuple[gr.Tabs, str]:
        book = _with_text(book, fixing, text)
        picked = [dataclasses.replace(chapter, picked=number in chapters) for number, chapter in enumerate(book.chapters)]
        book = dataclasses.replace(book, title=title.strip() or book.title, author=author.strip(), chapters=picked)
        for key, value in {'language': language, 'voice': voice, 'speed': speed, 'format': kind}.items():
            self.config.set(f'narration.{key}', value)
        audiobook = self.library.add(book, language, voice, speed, _read_words(words), kind)
        if self.studio.job:
            gr.Info(f"It's in the library. Press Carry on there when {html.escape(self.studio.job.title)} is done.")
        else:
            self.studio.start(audiobook.id, kind)
        return gr.Tabs(selected=LIBRARY_TAB), audiobook.id

    def pick_book(self, event: gr.EventData) -> str:
        return event.book

    def show_library(self, book_id: str) -> List[Any]:
        books = self.library.books()
        if not books:
            return ['<p>Nothing here yet. Make your first audiobook in the other tab.</p>', '', '', gr.skip()] + self.show_progress('')
        cards = ''.join(self._card(book, book.id == book_id) for book in books)
        return [f'<div class="shelf">{cards}</div>', book_id, self._file_links(book_id), self._book_format(books, book_id)] + self.show_progress(book_id)

    def _book_format(self, books: List[Audiobook], book_id: str) -> Any:
        return next((book.details['format'] for book in books if book.id == book_id), gr.skip())

    def _file_links(self, book_id: str) -> str:
        # Links and not gr.File, it reads the whole audiobook every time it shows one
        try:
            files = self.library.files(book_id) if book_id else []
        except NarrateError:
            return ''
        links = ''.join(f'<li><a href="{file_url(path)}" download>{html.escape(os.path.basename(path))}</a></li>' for path in files)
        return f'<ul class="files">{links}</ul>' if links else ''
    def keep_up(self, book_id: str, seen: Any) -> List[Any]:
        now = [bool(self.studio.job), self.studio.finished_jobs]
        # Reading the whole library every time is slow, it only changes when a book starts or ends
        if now != seen:
            shelf, player, files, _, *progress = self.show_library(book_id)
            # The format stays as it is, it can be picked but not used yet
            return [shelf, player, files, gr.skip(), *progress, now]
        return [gr.skip()] * 4 + self.show_progress(book_id) + [now]

    def _card(self, book: Audiobook, is_open: bool) -> str:
        title = html.escape(book.title)
        cover = f'<img src="{_book_url(book, book.cover_path())}" alt="">' if book.cover_path() else f'<span class="no-cover">{title}</span>'
        missing = book.missing_parts()
        made = '<small>Not finished</small>' if missing else ''
        return (f'<button type="button" data-book="{html.escape(book.id)}" aria-current="{str(is_open).lower()}">'
                f'{cover}<span>{title}</span><small>{html.escape(book.author)}</small>{made}</button>')

    def show_progress(self, book_id: str) -> List[Any]:
        job = self.studio.job
        is_making = bool(job) and job.book_id == book_id
        try:
            book = self.library.get(book_id) if book_id else None
        except NarrateError:
            book = None
        if not book:
            return [self._status(None), gr.Row(visible=bool(job)), gr.Row(visible=False), gr.Column(visible=False), gr.Button()]
        is_finished = not book.missing_parts()
        return [
            self._status(book), gr.Row(visible=bool(job)), gr.Row(visible=not is_finished and not job), gr.Column(visible=not is_making),
            gr.Button(interactive=is_finished and not job),
        ]

    def _status(self, book: Optional[Audiobook]) -> str:
        job = self.studio.job
        if job and self.studio.stopping.is_set():
            return 'Stopping after this part...'
        if job and job.is_exporting:
            return f'Putting the file of {_plain(job.title)} together, {job.exported:.0%}'
        if job:
            left = self.studio.seconds_left()
            time_left = f', about {duration(left)} left' if left is not None else ''
            return f'Making {_plain(job.title)}, {job.done / job.total:.0%} done{time_left}. You can listen to what is ready or close this page.'
        if self.studio.error and book and self.studio.failed_id == book.id:
            return f'It stopped: {_plain(self.studio.error)}'
        files = self.library.files(book.id) if book else []
        if files:
            return f'Saved in {_plain(os.path.abspath(os.path.dirname(files[0])))}'
        return ''

    def carry_on(self, book_id: str, kind: str) -> None:
        self.studio.start(book_id, kind)
        self.library.get(book_id).save_format(kind)

    def stop(self) -> str:
        self.studio.stop()
        return 'Stopping after this part...'

    def delete(self, book_id: str) -> str:
        if self.studio.job and self.studio.job.book_id == book_id:
            raise NarrateError('Stop it first.')
        self.library.delete(book_id)
        return ''

    def stop_asking(self) -> Tuple[gr.Button, gr.Button, gr.Button]:
        return gr.Button(visible=True), gr.Button(visible=False), gr.Button(visible=False)

    def save_settings(self, words: str, device: str) -> None:
        self.config.set('words', _read_words(words))
        if device != self.config.get('narration.device'):
            self.config.set('narration.device', device)
            self.narrator.forget()
        gr.Info('Settings saved.')

    def playlist(self, book_id: str) -> Optional[Dict[str, Any]]:
        try:
            book = self.library.get(book_id)
        except NarrateError:
            return None
        missing = set(book.missing_parts())
        chapters = []
        for number, chapter in enumerate(book.chapters):
            made = [(number, part) for part in range(len(chapter['parts'])) if (number, part) not in missing]
            chapters.append({'title': chapter['title'], 'count': len(chapter['parts']),
                             'parts': [{'url': _book_url(book, book.part_path(part)), 'seconds': book.seconds(part)} for part in made]})
        cover = book.cover_path()
        return {'title': book.title, 'author': book.author, 'cover': _book_url(book, cover) if cover else '', 'chapters': chapters,
                'place': self.library.place(book_id)}

    def save_place(self, book_id: str, chapter: int, part: int, seconds: float) -> None:
        try:
            self.library.save_place(book_id, chapter, part, seconds)
        except NarrateError:
            # Deleted while it was playing
            pass

def show_errors(callback: Callable) -> Callable:
    # Only gr.Error shows its text on the page, anything else is a bare "Error"
    @functools.wraps(callback)
    def wrapper(*args: Any) -> Any:
        try:
            return callback(*args)
        except (NarrateError, OSError) as e:
            logger.error(f"Failed to {callback.__name__}: {e}")
            raise gr.Error(html.escape(str(e)))
    return wrapper

def _page(name: str) -> str:
    with open(os.path.join(PAGE_FOLDER, name), 'r', encoding='utf-8') as f:
        return f.read()

def _words_box(value: Union[str, Callable[[], str]]) -> gr.Textbox:
    return gr.Textbox(value, label='One on a line', placeholder='Hermione = Her my oh nee', lines=4)

def _write_words(words: Words) -> str:
    return '\n'.join(f'{word} = {sound}' for word, sound in words)

def _read_words(lines: str) -> Words:
    pairs = [[bit.strip() for bit in line.split('=', 1)] for line in lines.split('\n')]
    # A line that's not finished yet is left out
    return [pair for pair in pairs if len(pair) == 2 and all(pair)]

def _with_text(book: Book, number: int, text: str) -> Book:
    chapters = list(book.chapters)
    chapters[number] = Chapter(chapters[number].title, clean_text(text), chapters[number].picked)
    return dataclasses.replace(book, chapters=chapters)

def _plain(text: str) -> str:
    # Book titles go into Markdown, where * and _ would disappear
    return ''.join(f'\\{letter}' if letter in '\\`*_{}[]()#+-.!|~<>&$' else letter for letter in text)

def voice_name(voice: str) -> str:
    kind, name = voice.split('_')
    accents = {'a': 'American ', 'b': 'British '}
    return f"{name.title()}, {accents.get(kind[0], '')}{'woman' if kind[1] == 'f' else 'man'}"

def duration(seconds: float) -> str:
    minutes = round(seconds / 60)
    if minutes < 1:
        return 'a minute'
    hours, minutes = divmod(minutes, 60)
    return ' '.join(bit for bit in (f'{hours} h' if hours else '', f'{minutes} min' if minutes or not hours else '') if bit)

def file_url(path: str) -> str:
    return f"/gradio_api/file={quote(os.path.abspath(path).replace(os.sep, '/'))}"

def _book_url(book: Audiobook, path: str) -> str:
    # A deleted book made again has the same files, and the browser would play the old ones
    return f"{file_url(path)}?{book.details['added']}"

def launch(config: Config) -> None:
    library, narrator = Library(config), Narrator(config)
    ui = App(config, library, narrator, Studio(config, library, narrator)).build()
    ui.launch(inbrowser=True, **launch_options(config))

def launch_options(config: Config) -> Dict[str, Any]:
    return {'theme': THEME, 'css_paths': os.path.join(PAGE_FOLDER, 'style.css'), 'footer_links': [],
            'allowed_paths': [os.path.abspath(config.get(key)) for key in ('paths.library', 'paths.outputs')]}
