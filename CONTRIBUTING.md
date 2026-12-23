# Contributing

Thanks for wanting to help with NarrateAI. Bug reports and ideas go in [issues](https://github.com/vancoder1/NarrateAI-webui/issues).

## Setting it up

1. Install it like the [README](README.md#-installation) says. That gives you a `.venv` with everything in it.
2. Start it with `.venv/bin/python -m narrateai`, or `.venv\Scripts\python.exe -m narrateai` on Windows.

## Where things are

- `reader.py` opens the file with `kindle.py` for Kindle books, `cleaner.py` cleans the text and `book.py` is what comes out
- `script.py` cuts the text into pieces with pauses, `narrator.py` says them with Kokoro
- `library.py` keeps the books in `data/library/`, `studio.py` makes them in the background, `export.py` writes the M4B and MP3 files
- `ui.py` is the page and `settings.py` its settings tab, the styles and the player are in `page/`

## Pull requests

- Branch off `main` and send the pull request against `main`, one topic per pull request.
- Commit messages are one short line starting with a verb, like `Add pdf file support`.
- Follow the code around what you change. A new setting goes into `config/config.json`.
- Comments only where the reason isn't clear from the code, one short line.
- A new dependency goes into `pyproject.toml`, then run `uv lock` and commit `uv.lock` with it.
- Say in the pull request what you tried it on: your OS, and with or without a graphics card.
