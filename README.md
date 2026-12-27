<div align="center">

  <a href="https://github.com/damsarachethiyaa-dev/Screen-Capture">
    <img src="app_preview.png" width="112" alt="ScreenToChatGPT icon" />
  </a>

  # ScreenToChatGPT

  ### Desktop App — Windows

  **Capture every monitor. Ask the AI in one keystroke.**  
  *Pick your screens, press one hotkey, and the pictures and your prompt are waiting in ChatGPT.*

  <br />

  <p>
    <a href="https://github.com/damsarachethiyaa-dev/Screen-Capture/releases/latest/download/ScreenToChatGPT.exe"><img src="https://img.shields.io/badge/DOWNLOAD-SCREENTOCHATGPT.EXE-00e676?style=for-the-badge&labelColor=23272e&logo=windows&logoColor=white" alt="DOWNLOAD SCREENTOCHATGPT.EXE" /></a>
    &nbsp;
    <a href="https://damsarachethiyaa-dev.github.io/github-portfolio/#projects"><img src="https://img.shields.io/badge/PORTFOLIO-CASE_STUDY-7c4dff?style=for-the-badge&labelColor=23272e&logo=googlechrome&logoColor=white" alt="PORTFOLIO CASE STUDY" /></a>
  </p>

  <p>
    <img src="https://img.shields.io/badge/PLATFORM-WINDOWS-0078D6?style=for-the-badge&labelColor=23272e&logo=windows&logoColor=white" alt="PLATFORM WINDOWS" />
    &nbsp;
    <img src="https://img.shields.io/badge/PYTHON-3.10+-3776AB?style=for-the-badge&labelColor=23272e&logo=python&logoColor=white" alt="PYTHON 3.10+" />
    &nbsp;
    <img src="https://img.shields.io/badge/AI-CHATGPT_%7C_OPENAI_API-412991?style=for-the-badge&labelColor=23272e&logo=openai&logoColor=white" alt="AI CHATGPT | OPENAI API" />
    &nbsp;
    <img src="https://img.shields.io/badge/HOTKEY-CTRL_+_ALT_+_G-FFB300?style=for-the-badge&labelColor=23272e" alt="HOTKEY CTRL + ALT + G" />
  </p>

  <p>
    <img src="docs/readme-stats.svg" width="606" alt="Global hotkey Ctrl Alt G, multi-monitor capture, AI visual analysis" />
  </p>


</div>

<br />

---

<p align="center"><img src="docs/app.png" width="900" alt="ScreenToChatGPT: live previews of three monitors in their real arrangement, saved prompts, and the capture button" /></p>

## Features

- **Your real desk on screen.** Live previews of every monitor in their actual arrangement. Click one to skip it or bring it back.
- **Works from any app.** `Ctrl + Alt + G` captures your screens, `Ctrl + Alt + A` captures an area you drag. Both can be changed in Settings.
- **Both ChatGPT desktop apps.** Choose ChatGPT or ChatGPT Classic. If it isn't running, it is opened for you.
- **Checks every step.** The message box is found through Windows accessibility, not guessed click positions. The app confirms that the pictures arrived before it goes on.
- **Your things stay yours.** Your clipboard is put back after a capture, and text you had already typed in ChatGPT is kept.
- **Send for me.** Turn it on to send automatically once the upload has finished. When ChatGPT is in Codex mode it never sends on its own, because Codex can act on your PC.
- **Answers in the app.** Add your own OpenAI API key to get streamed answers and ask follow-ups without opening ChatGPT.
- **Saved prompts.** Edit, rename, delete, or save new ones. Prompts from version 1 are imported.
- **Tray icon.** Close the window and the hotkeys keep working.

## Quick start

1. Download `ScreenToChatGPT.exe` from the [latest release](https://github.com/damsarachethiyaa-dev/Screen-Capture/releases/latest) and run it. Nothing to install.
2. Choose where captures go: ChatGPT, ChatGPT Classic, or **Answer here**.
3. Press `Ctrl + Alt + G`.

It needs Windows 10 (2004 or newer) or Windows 11, and the Microsoft Edge WebView2 Runtime, which Windows 11 already includes.

## Privacy

- Pictures go only where you send them: the ChatGPT app you chose, or OpenAI's API when you use **Answer here**.
- Temporary captures are kept in `%LOCALAPPDATA%\ScreenToChatGPT\captures`. Ones older than a day are removed when the app starts.
- Your API key is encrypted with Windows data protection and can only be read by your Windows account.

## Run from source

Needs Python 3.10 or newer.

```bash
pip install -r requirements.txt
python capture_gui.py
```

There are two command-line tools as well:

```powershell
# Put every screen in the ChatGPT app (add --send to send it)
python screen_to_chatgpt_desktop.py "What should I look at first?"

# Ask an OpenAI model and print the answer
$env:OPENAI_API_KEY = "sk-..."
python screen_to_chatgpt.py "Describe my screens" --model gpt-6.1-terra
```

## Build the exe

```bash
pip install pyinstaller
pyinstaller ScreenToChatGPT.spec
```

The result is `dist/ScreenToChatGPT.exe`.

## Tests

```bash
pip install pytest
pytest
```

`python tests/fake_openai.py` starts a local stand-in for the OpenAI API, so you can try **Answer here** without a key.

## Project structure

```text
capture_gui.py                 Starts the app
screentochatgpt/
  app.py                       Window, engine and what the page can call
  target.py                    Finds and drives the ChatGPT apps
  screens.py, area.py          Monitor previews, captures, area picker
  openai_client.py             Streaming client for the OpenAI API
  shell.py, keys.py            Hotkeys, tray icon, key presses
  clipboard.py, config.py      Clipboard restore, settings, encrypted key
  ui/                          The interface (HTML, CSS, JavaScript)
screen_to_chatgpt_desktop.py   Command line: to the ChatGPT app
screen_to_chatgpt.py           Command line: OpenAI API
```

## Author

[Chethiya Rathnasekara](https://github.com/damsarachethiyaa-dev)
