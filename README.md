# youtube-downloader
Terminal tool to download YouTube videos and playlists as MP4 or MP3, with quality selection and trimming.

# YouTube Downloader

A simple terminal tool that downloads YouTube videos and playlists as MP4 or MP3.

## Features

- Download a single video or a playlist
- Choose which playlist videos to download (all, or e.g. `1,3,5-8`)
- MP4 video or MP3 audio (192k)
- See available qualities and estimated sizes before downloading
- Download only part of a video (cuts may be off by a few seconds)

## Requirements

Windows 10/11 with Python 3.11 or newer.

```powershell
winget install Gyan.FFmpeg
winget install DenoLand.Deno
python -m pip install -U "yt-dlp[default]"
```

Restart the terminal after installing.

## Usage

```powershell
python yt_downloader.py
```

1. Paste a video or playlist link.
2. Choose MP4 or MP3.
3. For a playlist, pick the videos.
4. Optionally set a start and end time, e.g. `1:30` to `4:00`.
5. For MP4, choose the quality.
6. Confirm to start.

Files are saved in `Downloads\YouTube`.

## Troubleshooting

If downloads stop working, update yt-dlp:

```powershell
python -m pip install -U "yt-dlp[default]"
```

## Note

Only download content you own or have permission to download.
