import copy
import json
import os
import threading
import time
from typing import Any, Dict, List

from loguru import logger

DEFAULTS_PATH = 'config/config.json'
# Everything changed on the page goes here, it's git-ignored so updates never clash with it
SETTINGS_PATH = 'config/settings.json'
# OneDrive or an antivirus can hold a file for a moment, this waits about a second
SAVE_TRIES = 5
SAVE_WAIT = 0.25
# Two saves at the same moment would take each other's .tmp file
SAVE_LOCK = threading.RLock()

class Config:
    def __init__(self, defaults_path: str = DEFAULTS_PATH, settings_path: str = SETTINGS_PATH):
        self.settings_path = settings_path
        self.defaults = read_json(defaults_path)
        self.settings = self._read_settings(settings_path)

    def _read_settings(self, path: str) -> Dict[str, Any]:
        if not os.path.exists(path):
            return {}
        try:
            return read_json(path)
        except ValueError as e:
            broken_path = f"{path}.broken-{time.strftime('%Y%m%d-%H%M%S')}"
            logger.error(f"Failed to read {path}, starting on the defaults, the old file is now {broken_path}: {e}")
            replace_file(path, broken_path)
            return {}

    def get(self, key: str) -> Any:
        default = _find(self.defaults, key)
        try:
            return _merge(default, _find(self.settings, key))
        except KeyError:
            return default

    def set(self, key: str, value: Any) -> None:
        *parents, last = key.split('.')
        with SAVE_LOCK:
            settings = copy.deepcopy(self.settings)
            section = settings
            for part in parents:
                section = section.setdefault(part, {})
            section[last] = value
            write_json(self.settings_path, settings)
            # Only now, or trying again after a failed save would find nothing to save
            self.settings = settings

    def reset(self, keys: List[str]) -> None:
        with SAVE_LOCK:
            settings = copy.deepcopy(self.settings)
            for key in keys:
                section, last = key.rsplit('.', 1)
                try:
                    _find(settings, section).pop(last, None)
                # Never changed, so there is nothing to take back
                except KeyError:
                    continue
            write_json(self.settings_path, settings)
            self.settings = settings

def read_json(path: str) -> Dict[str, Any]:
    # Notepad can add a BOM when the file is edited by hand
    with open(path, 'r', encoding='utf-8-sig') as f:
        return json.load(f)

def write_json(path: str, data: Dict[str, Any]) -> None:
    with SAVE_LOCK:
        with open(f"{path}.tmp", 'w', encoding='utf-8', errors='replace') as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
            # On disk before the swap, or a power cut can leave the new file empty
            f.flush()
            os.fsync(f.fileno())
        # Swapped in only when it's whole, so a crash never leaves half a file
        replace_file(f"{path}.tmp", path)

def replace_file(path: str, new_path: str) -> None:
    for _ in range(SAVE_TRIES - 1):
        try:
            os.replace(path, new_path)
            return
        except PermissionError:
            time.sleep(SAVE_WAIT)
    os.replace(path, new_path)

def _merge(default: Any, saved: Any) -> Any:
    if not isinstance(default, dict):
        return saved
    # Settings only have what was changed, the rest of the section is still in the defaults
    return {**default, **{key: _merge(default.get(key), value) for key, value in saved.items()}}

def _find(data: Dict[str, Any], key: str) -> Any:
    for part in key.split('.'):
        data = data[part]
    return data
