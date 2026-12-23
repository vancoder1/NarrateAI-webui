import os
from typing import Any

import gradio as gr

from narrateai.config import Config
from narrateai.errors import NarrateError
from narrateai.narrator import Narrator
from narrateai.reader import READERS, read_book

from loguru import logger

DEVICES = [('Pick for me', 'auto'), ('Processor', 'cpu'), ('Graphics card', 'cuda')]

def build_ui(config: Config, narrator: Narrator) -> gr.Blocks:
    languages = config.get('languages')

    def make_audiobook(path: str, progress: gr.Progress = gr.Progress()) -> str:
        if not path:
            raise gr.Error('Pick a book first.')
        try:
            progress(0, desc='Reading the book')
            text = read_book(path)
            name = os.path.splitext(os.path.basename(path))[0]
            return narrator.narrate(text, name, lambda done: progress(done, desc='Reading it out loud'))
        except (NarrateError, OSError) as e:
            logger.error(f"Failed to make the audiobook: {e}")
            raise gr.Error(str(e))

    def show_voices(language: str) -> Any:
        voices = languages[language]['voices']
        return gr.Dropdown(choices=voices, value=voices[0])

    def save_settings(language: str, voice: str, speed: float, device: str) -> None:
        config.set('narration', {'language': language, 'voice': voice, 'speed': speed, 'device': device})
        narrator.forget()
        gr.Info('Settings saved.')

    # No usage reports to Gradio
    with gr.Blocks(title='NarrateAI', analytics_enabled=False) as ui:
        gr.Markdown('# NarrateAI')
        with gr.Tab('Audiobook'):
            book = gr.File(label='Your book', file_types=list(READERS), type='filepath')
            make_button = gr.Button('Make the audiobook', variant='primary')
            audio = gr.Audio(label='Audiobook', type='filepath')
        with gr.Tab('Settings'):
            narration = config.get('narration')
            language = gr.Dropdown([(languages[code]['name'], code) for code in languages], value=narration['language'], label='Language')
            voice = gr.Dropdown(languages[narration['language']]['voices'], value=narration['voice'], label='Voice')
            speed = gr.Slider(0.5, 2.0, value=narration['speed'], step=0.05, label='Speed')
            device = gr.Radio(DEVICES, value=narration['device'], label='Run on')
            save_button = gr.Button('Save settings', variant='primary')

        make_button.click(make_audiobook, book, audio)
        language.input(show_voices, language, voice)
        save_button.click(save_settings, [language, voice, speed, device])
    return ui

def launch(config: Config) -> None:
    build_ui(config, Narrator(config)).launch(inbrowser=True, footer_links=[], allowed_paths=[config.get('paths.outputs')])
