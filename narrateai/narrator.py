import gc
import threading
from typing import Dict, List

import numpy as np
import torch
from httpx import HTTPError
from kokoro import KPipeline

from narrateai.config import Config
from narrateai.errors import NarrateError
from narrateai.script import Piece

from loguru import logger

SAMPLE_RATE = 24000
REPO_ID = 'hexgrad/Kokoro-82M'
MAX_SOUNDS = 510
# Quieter than this is silence
SILENCE = 0.01
EDGE = int(0.03 * SAMPLE_RATE)
# Room left for the loudest word
PEAK = 0.9
# Only what is louder than this gets pressed down when a word goes over the peak
KNEE = 0.6

class Narrator:
    def __init__(self, config: Config):
        self.config = config
        self.pipelines: Dict[str, KPipeline] = {}
        # Hearing a voice while a book is being narrated uses the same model
        self.lock = threading.Lock()

    def _initialize_pipeline(self, language: str) -> KPipeline:
        logger.info(f"Loading Kokoro for language {language} on {self.device()}...")
        loaded = next(iter(self.pipelines.values()), None)
        if loaded:
            return KPipeline(repo_id=REPO_ID, lang_code=language, model=loaded.model)
        return KPipeline(repo_id=REPO_ID, lang_code=language, device=self.device())

    def device(self) -> str:
        device = self.config.get('narration.device')
        if device == 'auto':
            return 'cuda' if torch.cuda.is_available() else 'cpu'
        return device

    def forget(self) -> None:
        with self.lock:
            self.pipelines = {}
            gc.collect()
            # PyTorch keeps the memory for itself otherwise
            torch.cuda.empty_cache()

    def speak(self, text: str, language: str, voice: str, speed: float) -> np.ndarray:
        try:
            with self.lock:
                if language not in self.pipelines:
                    self.pipelines[language] = self._initialize_pipeline(language)
                pipeline = self.pipelines[language]
                audio = self._say(pipeline, text, _load_voice(pipeline, voice), speed)
        except (RuntimeError, OSError, HTTPError) as e:
            logger.error(f"Failed to speak: {e}")
            raise NarrateError(f"The voice didn't work: {e}")
        return _trim(audio)

    def _say(self, pipeline: KPipeline, text: str, voice: torch.Tensor, speed: float) -> np.ndarray:
        sounds = pipeline.g2p(text)[0]
        if not sounds:
            return np.zeros(0, np.float32)
        if len(sounds) > MAX_SOUNDS and len(text) > 1:
            middle = text.rfind(' ', 1, len(text) // 2 + 1)
            middle = middle if middle > 0 else len(text) // 2
            return np.concatenate([self._say(pipeline, half, voice, speed) for half in (text[:middle], text[middle:])])
        speech = pipeline.generate_from_tokens(sounds[:MAX_SOUNDS], voice=voice, speed=speed)
        return np.concatenate([result.audio.cpu().numpy() for result in speech])

    def narrate(self, pieces: List[Piece], language: str, voice: str, speed: float, loudness: float) -> np.ndarray:
        audio = []
        for text, pause in pieces:
            audio += [self.speak(text, language, voice, speed), np.zeros(int(pause * SAMPLE_RATE), np.float32)]
        # A file without any sound in it can't be opened
        return even_volume(np.concatenate(audio + [np.zeros(1, np.float32)]), loudness)

def mix_voices(voice: str, other: str, amount: int) -> str:
    return f'{voice}+{other}*{amount}' if other and other != voice else voice

def _load_voice(pipeline: KPipeline, voice: str) -> torch.Tensor:
    first, _, rest = voice.partition('+')
    if not rest:
        return pipeline.load_voice(first)
    other, amount = rest.split('*')
    return torch.lerp(pipeline.load_voice(first), pipeline.load_voice(other), float(amount) / 100)

def _trim(audio: np.ndarray) -> np.ndarray:
    loud = np.flatnonzero(np.abs(audio) > SILENCE)
    return audio[max(loud[0] - EDGE, 0):loud[-1] + EDGE] if len(loud) else audio[:0]

def even_volume(audio: np.ndarray, loudness: float) -> np.ndarray:
    # Pauses would make a part look quieter than it is
    loud = audio[np.abs(audio) > SILENCE]
    if not len(loud):
        return audio
    audio = audio * (loudness / np.sqrt(np.mean(loud ** 2)))
    level = np.abs(audio)
    if level.max() <= PEAK:
        return audio
    # Making the whole part quieter for one loud word would be heard
    pressed = KNEE + (PEAK - KNEE) * np.tanh((level - KNEE) / (PEAK - KNEE))
    return np.where(level > KNEE, np.sign(audio) * pressed, audio)
