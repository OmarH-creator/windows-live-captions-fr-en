# French → English live captions for Windows

Read English subtitles while French audio plays in Teams, Zoom or another Windows app. The movable panel stays above your meeting and works with headphones. **Local** is the default and runs faster-whisper without an account or API fees. [OpenAI API mode](#optional-openai-api-untested) is optional and **untested** with the live service.

**[▶ Watch the video call with sound](https://omarh-creator.github.io/windows-live-captions-fr-en/?v=context)** · [Download MP4](https://omarh-creator.github.io/windows-live-captions-fr-en/context-call.mp4)

[![Six participants in an online meeting with the Windows app translating French speech into English.](docs/context-call.jpg)](https://omarh-creator.github.io/windows-live-captions-fr-en/?v=context)

The host explains how the breakout groups will work. The source has no subtitles. We played the French audio through Windows at normal speed and captured the app’s live English panel. A line ending in **…** is a draft that can change as the speaker continues.

In this local recording, the first word appeared at **1.0 s**, a longer draft at **1.7 s** and the first completed caption at **9.1 s**. Waiting for a quiet gap kept “react as a group” together. The [previous release](https://omarh-creator.github.io/windows-live-captions-fr-en/live-call.mp4) finalized the first line at 6.2 s and split that phrase. Both runs used Whisper Large-v3 on an RTX 3080 Ti laptop after loading the model. Timing and accuracy vary with the audio and hardware.

**The Whisper model is not in this repository.** Local mode needs a one-time download or an existing local copy. To run only in API mode, skip the `get_model.py` command below.

## Quick start

Use Windows 11 x64 and 64-bit Python 3.12 with the Python launcher. Open PowerShell in the folder where you want the project. If you downloaded a ZIP, extract it, open that folder and skip the first two commands.

```powershell
git clone https://github.com/OmarH-creator/windows-live-captions-fr-en.git
Set-Location windows-live-captions-fr-en
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe get_model.py
.\start.cmd
```

The download script gets about 3.1 GB from [Systran/faster-whisper-large-v3](https://huggingface.co/Systran/faster-whisper-large-v3/tree/edaa852ec7e145841d8ffdb056a99866b5f0a478) into `models\large-v3`. Run it again if interrupted. For later sessions, double-click **start.cmd**.

## Use your own local model

Skip the download step if you already have a multilingual **CTranslate2** copy of Whisper Large-v3. Point to the directory that directly contains the files below. A PyTorch checkpoint or a whisper.cpp file will not work.

```text
models/large-v3/
  config.json
  model.bin
  preprocessor_config.json
  tokenizer.json
  vocabulary.json
```

You can keep this folder completely outside the checkout. In PowerShell, replace the example path and launch from that same window.

```powershell
$env:CAPTION_MODEL = 'D:\Models\large-v3'
.\start.cmd
```

## During a call

1. Choose the **playback device** used by the meeting, such as your Bluetooth headphones. The first device is normally the Windows default. Leave the meeting audio playing and keep **Local** selected for offline translation.
2. Press **Start**. Wait for **Listening** and check that the level meter moves during speech. On CUDA, watch the last line update as the speaker talks.
3. Drag the title bar or resize the window. **Pin** keeps it on top. **Compact** hides the source row. Use **Controls** to bring it back. **A−** and **A+** adjust the text size.
4. Press **Stop** before changing sources. **Refresh** reloads outputs. **Clear** removes the visible history.

The app captures digital playback, including other sounds routed to that output. It does not open a microphone input or save recordings or transcripts. Local mode keeps audio on your computer. Up to 60 caption blocks are held in memory. Window position and font size are saved locally. Anyone who can see your shared desktop may see captions.

## Optional OpenAI API (untested)

**Untested with the live service.** Only simulated API sessions have been checked. Speed, accuracy, billing and account access have not been verified. This mode streams the selected audio to OpenAI and can incur API charges. Use it only with permission to share that audio. Select a single app where possible.

1. If updating an older installation, rerun the `pip install -r requirements.txt` command from Quick start.
2. Choose the playback source, select **API · Untested**, then press **Start**. Check the source in the confirmation dialog before agreeing.
3. Enter your own OpenAI API key in the masked prompt. The panel does not save it. If you already set `OPENAI_API_KEY`, the app uses that value after confirmation. Keep keys out of code, screenshots and Git.
4. Press **Stop** to end streaming. Select **Local** before starting again for offline captions. Each new launch defaults to Local.

This option uses [OpenAI Realtime Translation](https://developers.openai.com/api/docs/guides/realtime-translation) with `gpt-realtime-translate` and English output. It bypasses local Whisper, displays the incoming translated text and discards output audio. A failed connection stops translation. Local mode never switches to the API automatically.

## Optional capture of a single app

Device capture works without compiling anything. For a specific application or all desktop audio across devices, install Visual Studio 2022 Build Tools with Desktop development with C++ and a Windows 11 SDK (22621 or newer). In an **x64 Native Tools Command Prompt** in the repository folder, run:

```bat
build_audio.cmd
```

Launch the panel again or click **Refresh**. Select **App ·** followed by the meeting window title. The helper captures the selected process and its children, which can include several tabs or windows. If an app plays sound from an unrelated process, choose its playback device instead. The compiled helper stays local.

## Performance and troubleshooting

- **Silence or no text** — Check the meeting app’s own output selection. If you reconnect headphones, stop, refresh and select the new output. Try a device directly if process capture is silent.
- **CUDA library error or low VRAM** — Try CPU mode below. For GPU acceleration, install a compatible NVIDIA driver, CUDA 12 cuBLAS and cuDNN 9 for CUDA 12. Make their DLLs available on PATH. See [faster-whisper GPU requirements](https://github.com/SYSTRAN/faster-whisper#gpu).
- **Local drafts** — CUDA enables previews by default. During continuous speech the app checks for a draft every 0.8 seconds and revises the last line in place. It can hold back a new ending until the next pass. After six seconds the app also looks for brief quiet gaps and allows up to ten seconds of context before finalizing. With drafts off, the limit stays at six seconds. Drafts use extra GPU time and can change meaning. The app skips stale drafts and backs off when decoding is slow.
- **GPU load or slow CPU** — To show only completed phrases, set `$env:CAPTION_PREVIEWS = '0'` before launching. CPU mode defaults to completed phrases. Set `$env:CAPTION_PREVIEWS = '1'` to try drafts on CPU. The app can skip queued speech if decoding falls behind. Noise, names and overlapping speech can cause errors.
- **Model incomplete** — Confirm the five filenames above and check CAPTION_MODEL. Remove that variable to use the default folder.

```powershell
$env:CAPTION_DEVICE = 'cpu'
.\start.cmd
```

The other device choices are `auto` (default) and `cuda`. PowerShell environment changes apply to launches from the current shell.

## Development

The Qt panel in `panel.py` displays output from `engine.py`. The engine processes 20 ms frames with WebRTC voice activity detection, then translates each phrase using French input and English output. The optional Windows helper in `audio.cpp` streams 16 kHz mono PCM. Run the unit tests without a model:

```powershell
.\.venv\Scripts\python.exe -m unittest -v
```

### Keyboard check

With a local model installed, try the panel without a mouse. The focus outline should follow Tab and Shift+Tab.

1. Choose an audio source with the arrow keys. Tab past Refresh, keep the translation mode on Local and press Space on Start. Press Space again on Stop.
2. Tab through the captions to A− and A+. Press Space on each to shrink and enlarge the text.
3. Press Space on Compact. Tab should go straight to the captions, skipping the hidden row. Shift+Tab should return to Controls. Press Space to show the row and Tab back to the source selector.

## License and credits

The video call and preview use [Le Rôle Politique des Tiers-lieux - Café Virtuel 160322](https://videos.lescommuns.org/videos/watch/3046de15-5e82-476e-8fc1-0063615a863e) by A+ c’est mieux ! ([CC0](https://creativecommons.org/publicdomain/zero/1.0/)). We selected six synchronized webcam tiles from the original grid, raised the volume and added the recorded panel. The last frame stays on screen briefly for reading.

The earlier staff meeting video and preview adapt [Réunion de rentrée - Allocution de M. Peillon - Personnels d’encadrement de l’académie de Paris](https://commons.wikimedia.org/wiki/File:R%C3%A9union_de_rentr%C3%A9e_-_Allocution_de_M._Peillon_-_Personnels_d%27encadrement_de_l%27acad%C3%A9mie_de_Paris.webm) by Académie de Paris - Education - France under [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). We selected a continuous excerpt, raised the audio level, overlaid the app panel and held the last frame so the final caption stays readable.

The earlier interview videos and previews adapt [Interview de Julien, doctorant. Projet Wikipédia en classe](https://commons.wikimedia.org/wiki/File:Interview_de_Julien,_doctorant._Projet_Wikip%C3%A9dia_en_classe.webm) by Vincent Pastorelli. The excerpts retain the original speech and French subtitles, with our English panel and timer added. The short version also includes two added pauses. The videos and previews are licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).

The code in this repository is available under the [MIT License](LICENSE). You may use, modify and redistribute it, including commercially, with the license notice. Dependencies and separately downloaded model files retain their own licenses.

The original local prototype used [Tuhin-thinks/live-translate](https://github.com/Tuhin-thinks/live-translate). This release uses a separate implementation and does not redistribute that project’s source. It uses [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [CTranslate2](https://github.com/OpenNMT/CTranslate2), [Whisper](https://github.com/openai/whisper), [SoundCard](https://github.com/bastibe/SoundCard), [WebRTC VAD wheels](https://github.com/daanzu/py-webrtcvad-wheels), NumPy and [PySide6](https://doc.qt.io/qtforpython-6/).
