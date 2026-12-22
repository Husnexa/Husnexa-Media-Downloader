# Husnexa Media Downloader

![Windows 10/11](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6?style=for-the-badge&logo=windows&logoColor=white)

A Windows desktop app for downloading video and audio from many sites, with a
liquid-glass interface. Paste a link, pick a quality, and download. It also handles
playlists and bulk lists. The download engine updates itself in one click.

<img src="husnexa_logo.png" width="160" alt="Husnexa Media Downloader logo">

<img src="docs/screenshots/demo.gif" alt="Media Downloader demo" width="860">

## Download

Get `Husnexa_Setup_v<version>.exe` from the [latest release](https://github.com/Husnexa/Husnexa-Media-Downloader/releases/latest) and run it. That's it. No Python needed.

## What it does

- **Many sites** — video and audio from over a thousand sites.
- **Single or bulk** — one link, a whole playlist, or a pasted list of links.
- **Download queue** — add more downloads while one is running; each row shows thumbnail, speed, size and time left.
- **Video as MP4 or MKV** — you choose. MP4 plays everywhere; MKV keeps every codec.
- **Up to 8K** — pick the exact resolution, with the file size shown before you download.
- **Audio** — MP3, M4A or WAV, with optional metadata and cover art.
- **Folder per site** — optional. Off by default, so everything goes into one folder; turn it on to sort downloads into YouTube, TikTok and so on.
- **Clip a part** — download only the section you need, with optional subtitles.
- **YouTube button** — download from the player with the browser extension.
- **Turbo mode** — downloads a video's fragments in parallel for more speed.
- **Control** — pause, resume and cancel any download.
- **Login-only videos** — retries automatically with your browser sign-in, or import a `cookies.txt` file.
- **Updates** — one click for the download engine, and the app tells you when a new version is out.
- **Light and dark mode** — glass look, animated background, wave progress bar. Pop-ups close with Escape and the whole app works from the keyboard.

## YouTube download button

1. In the app, open **Anti-Bot** and click **Open folder** under **YouTube download button**.
2. In your browser, open the extensions page (`edge://extensions` or `chrome://extensions`).
3. Turn on **Developer mode**, choose **Load unpacked**, and select the folder from step 1.
4. Hover over a YouTube video and click **Download**.

It's tested in Microsoft Edge. Chrome and Brave use the same engine. Firefox support is included but untested.
See the [privacy policy](docs/PRIVACY.md) for how the extension handles your data.

## Screenshots

| | |
|---|---|
| ![Single download, dark](docs/screenshots/single-dark.png)<br>**Single download** | ![Single download, light](docs/screenshots/single-light.png)<br>**Light mode** |
| ![Batch queue](docs/screenshots/batch-dark.png)<br>**Batch queue** | ![Running queue](docs/screenshots/queue-dark.png)<br>**Download queue** |
| ![Home](docs/screenshots/home-dark.png)<br>**Home** | ![History](docs/screenshots/history-dark.png)<br>**History** |

<sub>Screenshots use sample titles and made-up thumbnails.</sub>
## Quick start

1. Open the app and paste a link.
2. Choose video or audio, and the quality.
3. Pick a save folder and press **Download**.

## Run from source

Needs Windows and Python 3.10+.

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
| Portable exe | `build_exe.bat` | `dist/` |
| Installer | `build_installer.bat` (needs Inno Setup) | `installer_output/` |

## Where things are

| | Installed | From source |
|---|---|---|
| App | `%LOCALAPPDATA%\Programs\Husnexa` | the cloned folder |
| Downloads | the folder you pick in Settings | same |

## Support

Questions, problems or ideas: email **[support@husnexa.pk](mailto:support@husnexa.pk)** or [open an issue](https://github.com/Husnexa/Husnexa-Media-Downloader/issues).

## License

Released under the MIT License.

Only download content you have the right to download.
