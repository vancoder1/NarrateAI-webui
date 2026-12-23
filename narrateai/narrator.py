import os
import re
from typing import Callable, Optional

import soundfile as sf
import torch
from kokoro import KPipeline

from narrateai.config import Config, replace_file
from narrateai.errors import NarrateError

from loguru import logger

SAMPLE_RATE = 24000
REPO_ID = 'hexgrad/Kokoro-82M'
SENTENCE_END = r'(?<!\w\.\w.)(?<![A-Z][a-z]\.)(?<=\.|\?|\!|։|۔|。)\s'

class Narrator:
    def __init__(self, config: Config):
        self.config = config
        self.pipeline: Optional[KPipeline] = None

    def _initialize_pipeline(self, language: str) -> KPipeline:
        device = self.config.get('narration.device')
        if device == 'auto':
            device = 'cuda' if torch.cuda.is_available() else 'cpu'
        logger.info(f"Loading Kokoro on {device}...")
        try:
            return KPipeline(repo_id=REPO_ID, lang_code=language, device=device)
        except (RuntimeError, OSError) as e:
            logger.error(f"Failed to load Kokoro: {e}")
            raise NarrateError(f"The voice model didn't load: {e}")

    def forget(self) -> None:
        self.pipeline = None

    def narrate(self, text: str, name: str, progress: Callable[[float], None]) -> str:
        if self.pipeline is None:
            self.pipeline = self._initialize_pipeline(self.config.get('narration.language'))
        path = self._free_path(name)
        sentences = [sentence for sentence in re.split(SENTENCE_END, text) if sentence.strip()]
        with sf.SoundFile(f'{path}.part', 'w', SAMPLE_RATE, 1, format='WAV') as file:
            speech = self.pipeline(sentences, voice=self.config.get('narration.voice'), speed=self.config.get('narration.speed'))
            for result in speech:
                file.write(result.audio.numpy())
                progress((result.text_index + 1) / len(sentences))
        replace_file(f'{path}.part', path)
        return path

    def _free_path(self, name: str) -> str:
        folder = self.config.get('paths.outputs')
        os.makedirs(folder, exist_ok=True)
        path, number = os.path.join(folder, f'{name}.wav'), 2
        while os.path.exists(path):
            path = os.path.join(folder, f'{name} {number}.wav')
            number += 1
        return path
