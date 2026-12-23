import functools
import html
import os
from typing import Any, Callable, Dict, List, Optional

import gradio as gr

from narrateai.config import Config
from narrateai.errors import NarrateError
from narrateai.narrator import Narrator
from narrateai.script import Words

from loguru import logger

DEVICES = [('Pick for me', 'auto'), ('Processor', 'cpu'), ('NVIDIA graphics card', 'cuda')]
PAGES = [('Like my computer', 'auto'), ('Light', 'light'), ('Paper', 'paper'), ('Dark', 'dark')]
ACCENTS = [(name.title(), name) for name in ('stone', 'blue', 'green', 'red', 'purple', 'orange')]
FONTS = [('Plain', 'plain'), ('Like a book', 'book'), ('Wide and clear', 'clear')]
LOUDNESS = [('Quiet', 0.06), ('Normal', 0.1), ('Loud', 0.14)]
QUALITIES = [('Small', 48000), ('Normal', 64000), ('Better', 96000), ('Best', 128000)]
FILE_NAMES = [('Title', '{title}'), ('Author - Title', '{author} - {title}'), ('Title - Author', '{title} - {author}')]

class SettingsTab:
    def __init__(self, config: Config, narrator: Narrator):
        self.config = config
        self.narrator = narrator
        self.fields: Dict[str, gr.components.Component] = {}
        # The parts of the page that change with their settings
        self.shown: Dict[str, gr.HTML] = {}
        # What the boxes had in them when they were filled or saved
        self.filled: Dict[str, gr.State] = {}

    def build(self, ui: gr.Blocks, look: gr.HTML, player: gr.HTML) -> None:
        self.shown = {'look': look, 'player': player}
        gr.Markdown('Everything here is saved as you change it. What changes the sound counts for the next books you make.', elem_classes='hint')
        with gr.Tabs(elem_id='sections'):
            for name, build in [('Look', self._build_look), ('Reading', self._build_reading), ('Sound', self._build_sound),
                                ('Files', self._build_files), ('Player', self._build_player), ('Computer', self._build_computer)]:
                with gr.Tab(name):
                    build()
        reset_button = gr.Button('Put all settings back', size='sm')
        gr.Markdown('Your names and words, and the folder for your audiobooks stay.', elem_classes='hint')

        everything = [*self.fields.values(), *self.filled.values(), *self.shown.values()]
        ui.load(self.values, None, everything, show_progress='hidden')
        reset_button.click(show_errors(self.reset), None, None).then(self.values, None, everything)

    def _build_look(self) -> None:
        self._add('look.page', gr.Radio(PAGES, label='Page'))
        self._add('look.accent', gr.Radio(ACCENTS, label='Colour', elem_id='accents'))
        self._add('look.font', gr.Radio(FONTS, label='Letters'))
        self._add('look.size', gr.Slider(80, 150, step=5, label='Size of everything, %'))
        self._add('look.width', gr.Slider(600, 1400, step=20, label='Width of the page'))
        self._add('look.covers', gr.Slider(80, 240, step=10, label='Size of the covers in the library'))

    def _build_reading(self) -> None:
        self._add('reading.titles', gr.Checkbox(label='Say the names of the chapters'))
        self._add('reading.round_brackets', gr.Checkbox(label='Read what is in (round brackets)'))
        self._add('reading.square_brackets', gr.Checkbox(label='Read what is in [square brackets]', info='Often notes from the editor.'))
        gr.Markdown('How to say names and words in every book. A word in small letters also counts with a capital.', elem_classes='hint')
        words = words_box()
        # Pasting and deleting don't count as input in Gradio
        self._add_box('words', words, self.save_words, [words.input, words.blur])

    def _build_sound(self) -> None:
        self._add('narration.loudness', gr.Radio(LOUDNESS, label='Loudness'))
        gr.Markdown('Seconds of silence', elem_classes='hint')
        with gr.Row():
            self._add('narration.pauses.sentence', gr.Slider(0, 2, step=0.1, label='Inside long paragraphs'))
            self._add('narration.pauses.paragraph', gr.Slider(0, 3, step=0.1, label='Between paragraphs'))
        with gr.Row():
            self._add('narration.pauses.title', gr.Slider(0, 5, step=0.1, label="After a chapter's name"))
            self._add('narration.pauses.scene', gr.Slider(0, 5, step=0.1, label='Between scenes'))
        self._add('narration.pauses.chapter', gr.Slider(0, 10, step=0.5, label='Between chapters'))

    def _build_files(self) -> None:
        self._add('files.quality', gr.Radio(QUALITIES, label='Quality', info='Normal is about 30 MB an hour, Best twice that. FLAC is always the best.'))
        self._add('files.name', gr.Radio(FILE_NAMES, label='Name of the file'))
        folder = gr.Textbox(label='Folder for your audiobooks', info='Files that are already made stay where they are.', max_lines=1)
        self._add_box('paths.outputs', folder, self.save_folder, [folder.blur, folder.submit])

    def _build_player(self) -> None:
        with gr.Row():
            self._add('player.back', gr.Slider(5, 60, step=5, label='Back button, seconds'))
            self._add('player.forward', gr.Slider(5, 120, step=5, label='Forward button, seconds'))
        self._add('player.rewind', gr.Slider(0, 30, step=1, label='Go back a little after a pause, seconds'))
        self._add('player.next_chapter', gr.Checkbox(label='Play the next chapter by itself'))
        gr.Markdown('On the keyboard, Space plays and pauses, ← and → go back and forward.', elem_classes='hint')

    def _build_computer(self) -> None:
        self._add('narration.device', gr.Radio(DEVICES, label='Run on'), self.save_device)
        self._add('narration.free_card', gr.Checkbox(label='Free the memory when a book is done', info='Good when games or other programs need the graphics card. The next book takes a few seconds longer to start.'))
        self._add('start.browser', gr.Checkbox(label='Open this page when NarrateAI starts'))

    def _add(self, key: str, field: gr.components.Component, save: Optional[Callable[[Any], None]] = None) -> None:
        self.fields[key] = field
        section = key.split('.')[0]
        is_slider = isinstance(field, gr.Slider)

        def change(value: Any) -> Optional[gr.HTML]:
            # Typing 1000 sends 1, 10 and 100 on the way
            if not is_slider or value is not None and field.minimum <= value <= field.maximum:
                (save or (lambda value: self.config.set(key, value)))(value)
            return self._options(section) if section in self.shown else None

        # A slider sends every step on the way, only the last one matters
        field.input(show_errors(change), field, self.shown.get(section), show_progress='hidden', trigger_mode='always_last', preprocess=not is_slider)

    def _add_box(self, key: str, box: gr.Textbox, save: Callable[[str], None], events: List[Callable]) -> None:
        self.fields[key], self.filled[key] = box, gr.State()

        def change(text: str, filled: str) -> str:
            # Clicking in and out would undo what another tab saved
            if text != filled:
                save(text)
            return text

        gr.on(events, show_errors(change), [box, self.filled[key]], self.filled[key], show_progress='hidden', trigger_mode='always_last')

    def values(self) -> List[Any]:
        return [self._value(key) for key in [*self.fields, *self.filled]] + [self._options(section) for section in self.shown]

    def _value(self, key: str) -> Any:
        return write_words(self.config.get(key)) if key == 'words' else self.config.get(key)

    def _options(self, section: str) -> gr.HTML:
        return gr.HTML(options=self.config.get(section))

    def save_words(self, lines: str) -> None:
        self.config.set('words', read_words(lines))

    def save_device(self, device: str) -> None:
        self.config.set('narration.device', device)
        self.narrator.forget()

    def save_folder(self, path: str) -> None:
        # Windows puts quotes around a copied path
        path = path.strip(' "')
        if not path or path == self.config.get('paths.outputs'):
            return
        try:
            os.makedirs(path, exist_ok=True)
        except OSError as e:
            raise NarrateError(f"Can't use this folder: {e}")
        self.config.set('paths.outputs', path)
        gr.Info('New audiobooks go there now.')

    def reset(self) -> None:
        device = self.config.get('narration.device')
        self.config.reset([key for key in self.fields if key not in ('words', 'paths.outputs')])
        if self.config.get('narration.device') != device:
            self.narrator.forget()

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

def words_box() -> gr.Textbox:
    return gr.Textbox('', label='One on a line', placeholder='Hermione = Her my oh nee', lines=4)

def write_words(words: Words) -> str:
    return '\n'.join(f'{word} = {sound}' for word, sound in words)

def read_words(lines: str) -> Words:
    pairs = [[bit.strip() for bit in line.split('=', 1)] for line in lines.split('\n')]
    # A line that's not finished yet is left out
    return [pair for pair in pairs if len(pair) == 2 and all(pair)]
