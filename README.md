# NarrateAI-webui: Audiobook Generator 🎧📚

NarrateAI turns your books into audiobooks with **Kokoro TTS**. It runs on your own PC, your books never leave it.

<p>
    <img width="32%" alt="A book opened in NarrateAI, with its cover, voice and chapters" src="docs/new_audiobook.png">
    <img width="32%" alt="The library with a player" src="docs/library.png">
    <img width="32%" alt="Settings for the look of the page" src="docs/settings.png">
</p>

## 🌟 Features

*   **📄 Your books**: EPUB, PDF, FB2, Kindle (MOBI and AZW3), DOCX, ODT, RTF, Markdown, TXT and HTML. The title, author, cover, language and chapters are found by themselves.
*   **✂️ Only what you want to hear**: Pick the chapters. Contents, copyright pages and indexes are left out until you tick them. Page numbers, repeated headers, footnote marks, links and code aren't read.
*   **📝 Your changes**: Look through the text and fix it first, and tell NarrateAI how to say names and words.
*   **🗣️ 54 voices**: English, Spanish, French, Hindi, Italian, Japanese, Portuguese and Chinese. Hear any of them before you start, or mix two into a new one.
*   **🎵 Sounds like an audiobook**: Even volume, and pauses between paragraphs, scenes and chapters, as long as you like them.
*   **▶️ Listen right away**: The first minutes play while the rest is being made. The library remembers your place in every book, and the player has a sleep timer.
*   **⏸️ Stop any time**: Close the page and it goes on. Turn the PC off and **Carry on** later, only the last minute is made again.
*   **📱 Files for any player**: One M4B with chapters and a cover, one MP3, an MP3 for every chapter, Opus or FLAC.
*   **🎨 Your settings**: Light, paper or dark, colours, letters and sizes, what to skip, the quality and names of the files, and more.

## 🖥️ System Requirements

*   **OS**: Windows, Linux or macOS on Apple silicon. Mostly tried on Windows.
*   **RAM**: 8 GB, 16 GB is better.
*   **Disk**: About 5 GB with an NVIDIA card, less without. An hour of audio takes about 85 MB in the library and 30 MB as a file.
*   **Graphics card**: Not needed. A 10 hour book takes about 20 minutes on an RTX 4060 laptop and 2.5 hours on its processor.

## 🚀 Installation

You don't need Python, Conda, Git or FFmpeg. The start script installs what is missing the first time you run it.

1. **Get NarrateAI**: press **Code** > **Download ZIP** and unzip it, or clone it:
    ```sh
    git clone https://github.com/vancoder1/NarrateAI-webui.git
    cd NarrateAI-webui
    ```

2. **Run the start script** from the NarrateAI folder:
    - **Windows**: double-click `start_windows.bat`. If SmartScreen stops it, press **More info** > **Run anyway**.
    - **macOS**: right-click `start_macos.command` > **Open** the first time. Or run `xattr -dr com.apple.quarantine .` once in Terminal from the NarrateAI folder.
    - **Linux**: run `bash start.sh`.

3. **Wait for the first start to finish**. It installs [uv](https://docs.astral.sh/uv/), Python 3.12 and PyTorch for your graphics card, a few GB. Next starts take a few seconds.

**Coming from an older version?** If you cloned it, run `git checkout config/config.json` and then `git pull`, your old settings were saved in that file and would stop the update. The Conda install isn't used anymore, `conda env remove -n narrate` gets its space back.

## 📖 Usage

1. Run the start script. NarrateAI opens in your browser.
2. Drop a book in **New audiobook**. Check the title, voice and chapters.
3. Press **Make the audiobook**. It opens in **Library**, where you can listen while it's being made.
4. The finished file is in `outputs/`, or the folder you pick in **Settings**. For another format, open the book in **Library** and press **Make this file**.

Deleting a book in **Library** keeps its finished files.

### Names and words

Write one on a line under **How to say names and words**, like `Hermione = Her my oh nee`, and press **Hear them**. The ones in **Settings** are for every book.

## 🔧 Configuration

Everything is in **Settings** on the page. What you change is saved in `config/settings.json`, so updates never touch it. The defaults are in `config/config.json`.

NarrateAI picks PyTorch for your graphics card by itself. To pick it yourself, set `NARRATE_TORCH` to `cpu`, `cu126` or `cu132` before you run the start script.

## 🔄 Updating

Run `update_windows.bat`, `update_macos.command` or `bash update.sh`. It uses git if you cloned, or downloads the latest version if you didn't. Your audiobooks and settings are kept.

## ❓ When something goes wrong

*   **There is no text in this file**: The PDF is made of pictures of pages. It has to go through a text recognition program first.
*   **This Kindle book is copy-protected**: Books bought from Amazon usually are, and NarrateAI doesn't open those.
*   **The wrong chapters**: Books without real headings come as one chapter. Look through the text and delete what you don't want.
*   **It's slow**: The start script says when it doesn't find a new enough NVIDIA driver. Update the driver and start again.
*   **Anything else**: The log is in `logs/narrateai.log`.

## 🤝 Contributing

Bug reports, ideas and pull requests are welcome, see [CONTRIBUTING.md](CONTRIBUTING.md).

## 📜 License

This project is licensed under the **Apache License 2.0**. See the [LICENSE](LICENSE) file for full details.

## 🙏 Acknowledgements

*   **Gradio**: For the easy-to-use Python library that helps build the web UI ([Gradio GitHub](https://github.com/gradio-app/gradio)).
*   **Kokoro TTS**: The powerful text-to-speech engine used for audio generation ([hexgrad/Kokoro-82M on Hugging Face](https://huggingface.co/hexgrad/Kokoro-82M)).
*   All the creators and maintainers of the various Python libraries used in this project (see `pyproject.toml`).

## 📬 Contact

For any questions, feedback, or issues, please open an issue on this GitHub repository. You can also reach out to `ivanzaporozhets25@gmail.com`.

---

Made with ❤️ by vancoder1
