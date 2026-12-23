# NarrateAI-webui: Audiobook Generator 🎧📚

NarrateAI-webui is a user-friendly tool that leverages the power of **Kokoro TTS** to convert your documents and books into high-quality audiobooks. With its intuitive Gradio web interface, you can effortlessly upload files in various formats and receive a polished audiobook ready for listening.

<img width="1280" alt="NarrateAI Web UI Screenshot" src="https://github.com/user-attachments/assets/bfa24f3a-50f5-4a19-ba6e-a63cd9aa40d4">

## ✨ What's New in this Major Update?

*   **🚀 Upgraded TTS Engine**: Now powered by **Kokoro TTS** (`hexgrad/Kokoro-82M`) for diverse voice options and high-quality audio synthesis.
*   **📄 Expanded File Format Support**: Convert a wider range of documents! We now support:
    *   Plain Text (`.txt`)
    *   PDF (`.pdf`)
    *   EPUB (`.epub`)
    *   Microsoft Word (`.docx`)
    *   HTML (`.html`, `.htm`)
*   **⚙️ Enhanced Customization via UI**:
    *   A dedicated "Settings" tab in the web UI allows you to easily select language, voice, speaking speed, and processing device (CPU/CUDA).
    *   Changes are saved to `config/config.json` and the TTS engine re-initializes on the fly.
*   **🔧 Flexible Configuration**: The `config/config.json` file provides advanced control over Kokoro TTS defaults and available voice mappings.
*   **🔄 Easy Updates**: The update script gets the latest version.

## 🌟 Core Features

*   **Multi-Format Upload**: Seamlessly upload your documents in TXT, PDF, EPUB, DOCX, and HTML formats.
*   **High-Quality Local TTS**: Utilizes Kokoro TTS for efficient and excellent text-to-speech conversion directly on your machine.
*   **Intuitive Web Interface**: A clean and simple Gradio UI for easy operation.
    *   **Audiobook Generator Tab**: Upload your document and start the generation process.
    *   **Settings Tab**: Fine-tune TTS parameters like language, specific voice, speech rate, and choose between CPU or GPU (CUDA) for processing.
*   **Customizable Audio Output**:
    *   Select preferred language and voice from available options.
    *   Adjust speaking speed (0.1x to 2.0x).
*   **Automatic Output**: Generated audiobooks are saved in `.wav` format directly into the `outputs/` directory (e.g., `outputs/your-file-name.wav`).
*   **Detailed Logging**: Comprehensive logs are stored in the `logs/` directory for monitoring and troubleshooting.

## 🖥️ System Requirements

### Minimum Requirements:
*   **RAM**: 8GB
*   **Free Disk Space**: 1GB (plus space for generated audiobooks and TTS models)

### Recommended Requirements:
*   **RAM**: 16GB
*   **Free Disk Space**: 2GB+

#### Notes:
*   **GPU Support**: An NVIDIA GPU with CUDA support is recommended for optimal performance and faster processing. CPU-only mode is also available.
*   **OS**: Windows, Linux and macOS on Apple silicon. Mostly tried on Windows.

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

An older install made with Conda isn't used anymore, `conda env remove -n narrate` gets its space back.

## 📖 Usage

1. Run the start script. NarrateAI opens in your browser.
2. Pick the language, voice and speed in **Settings**.
3. Drop a book in **Audiobook** and press **Make the audiobook**. It's saved in `outputs/`.

## 🔧 Configuration

`config/config.json` has the defaults. What you change on the page is saved in `config/settings.json`, so updates never touch it.

NarrateAI picks PyTorch for your graphics card by itself. To pick it yourself, set `NARRATE_TORCH` to `cpu`, `cu126` or `cu132` before you run the start script.

## 🔄 Updating

Run `update_windows.bat`, `update_macos.command` or `bash update.sh`. It uses git if you cloned, or downloads the latest version if you didn't. Your audiobooks and settings are kept.

## 🤝 Contributing

Contributions are highly welcome! If you have ideas, suggestions, feature requests, or find bugs, please:
1.  Open an issue on the GitHub repository to discuss the change.
2.  Fork the repository, make your changes, and submit a pull request.

Please ensure your code follows the existing style.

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
