# Husnexa Media Downloader

[![Latest release](https://img.shields.io/github/v/release/Husnexa/Husnexa-Media-Downloader?style=for-the-badge)](https://github.com/Husnexa/Husnexa-Media-Downloader/releases/latest)
![Windows 10/11](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6?style=for-the-badge&logo=windows&logoColor=white)
[![Tests](https://img.shields.io/github/actions/workflow/status/Husnexa/Husnexa-Media-Downloader/tests.yml?branch=main&style=for-the-badge&label=tests)](https://github.com/Husnexa/Husnexa-Media-Downloader/actions/workflows/tests.yml)
[![MIT License](https://img.shields.io/badge/license-MIT-blue?style=for-the-badge)](LICENSE)

A Windows desktop app for downloading video and audio from many sites, with a
clean light interface. Paste a link, pick a quality, and download. It also handles
playlists and bulk lists. The download engine updates itself in one click.

<img src="husnexa_logo.png" width="160" alt="Husnexa Media Downloader logo">

<img src="docs/screenshots/demo.gif" alt="Media Downloader demo" width="860">

## Download

Get `Husnexa_Setup_v<version>.exe` from the [latest release](https://github.com/Husnexa/Husnexa-Media-Downloader/releases/latest) and run it. That's it. No Python needed.

The installer is not code-signed, so Windows SmartScreen may warn you: choose **More info**, then **Run anyway**.
Each release page lists the file's SHA-256, and the app checks it before installing an update.
Coming from version 1.2.5 or older? Download and run the installer once; after that the **Update** button does it.

## What it does

- **Many sites** — video and audio from over a thousand sites.
- **Snapchat** — Spotlight videos and public profile or story links, saved without the Snapchat watermark when Snapchat has a clean copy.
- **Single or bulk** — one link, a whole playlist, or a pasted list of links.
- **Download queue** — add more downloads while one is running; each row shows thumbnail, speed, size and time left. Unfinished downloads come back when you reopen the app.
- **Video as MP4 or MKV** — you choose. The resolution you pick comes first; MP4 uses the most compatible streams available at that resolution (4K is often AV1 or VP9, which some older players cannot play).
- **Up to 8K** — pick the exact resolution, with the file size shown before you download.
- **Audio** — MP3, M4A or WAV, with optional metadata and cover art.
- **Folder per site** — optional. Off by default, so everything goes into one folder; turn it on to sort downloads into YouTube, TikTok and so on.
- **Clip a part** — download only the section you need, with optional subtitles.
- **Never overwrites** — a second file with the same title is saved as `name (2)`.
- **Transcripts** — save a video's words as text, text with times or an .srt file, in any language its captions offer.
- **YouTube button** — download from the player with the browser extension: pick any quality the video has, and drag the button wherever you like.
- **Turbo mode** — downloads a video's fragments in parallel for more speed.
- **Control** — pause, resume and cancel any download.
- **Login-only videos** — after you allow it once, retries with your browser sign-in; or import a `cookies.txt` file.
- **Updates** — one click for the download engine (applied at the next start), and the app tells you when a new version is out.
- **Light and dark mode** — a flat light theme by default, with a dark one behind the moon button. Pop-ups close with Escape and the whole app works from the keyboard.

## YouTube download button

1. In the app, click **Sign-in** at the top, then click **Open folder** under **YouTube download button**.
2. In your browser, open the extensions page (`edge://extensions` or `chrome://extensions`).
3. Turn on **Developer mode**, choose **Load unpacked**, and select the folder from step 1.
4. Hover over a YouTube video and click **Download**.

<img src="docs/screenshots/extension.png" alt="The extension's Download button with its list of qualities" width="700">

The list shows the qualities that video has. Drag the button if it is in your way.

It's tested in Microsoft Edge. Chrome and Brave use the same engine. Firefox support is included but untested.
See the [privacy policy](docs/PRIVACY.md) for how the extension handles your data.

## Screenshots

| | |
|---|---|
| ![Single download](docs/screenshots/single.png)<br>**Single download** | ![Dark mode](docs/screenshots/dark-mode.png)<br>**Dark mode** |
| ![Batch queue](docs/screenshots/batch.png)<br>**Batch queue** | ![Running queue](docs/screenshots/queue.png)<br>**Download queue** |
| ![Home](docs/screenshots/home.png)<br>**Home** | ![History](docs/screenshots/history.png)<br>**History** |

<sub>Screenshots use sample titles and made-up thumbnails.</sub>

## Quick start

1. Open the app and paste a link.
2. Choose video or audio, and the quality.
3. Pick a save folder and press **Download**.

## Run from source

Needs Windows and Python 3.11 (3.10 or newer should work).

```bash
git clone https://github.com/Husnexa/Husnexa-Media-Downloader.git
cd Husnexa-Media-Downloader
pip install -r requirements.txt
python app.py
```

To use the browser extension from source, run `python native_host_setup.py register` once.

## Build it yourself

| Goal | Command | Output |
|---|---|---|
| Portable folder | `build_exe.bat` | `dist/Husnexa/` |
| Installer | `build_installer.bat` (needs Inno Setup) | `installer_output/` |

## Where things are

| | Installed | From source |
|---|---|---|
| App | `%LOCALAPPDATA%\Programs\Husnexa` | the cloned folder |
| Settings, history, queue | `%LOCALAPPDATA%\Husnexa\MediaDownloader` | same |
| Downloads | the folder you pick in the app | same |

## Credits

The downloading is done by [yt-dlp](https://github.com/yt-dlp/yt-dlp), which is why so many sites work, and
[FFmpeg](https://ffmpeg.org) joins and converts the files. This app gives them a window, a queue and its own updates.
All parts and their licences: [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

## Support

Questions, problems or ideas: email **[support@husnexa.pk](mailto:support@husnexa.pk)** or [open an issue](https://github.com/Husnexa/Husnexa-Media-Downloader/issues).

Website: **[husnexa.pk/apps/media-downloader](https://husnexa.pk/apps/media-downloader/)**

## License

The app's own code is under the [MIT License](LICENSE), © 2026 M. Husnan. The programs that come with it keep
their own licences, FFmpeg for example the GPL: see [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

Only download content you have the right to download.
