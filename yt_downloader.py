"""YouTube video / playlist downloader (MP4 or MP3) with optional trimming.

Requirements: pip install -U "yt-dlp[default]"  +  ffmpeg  +  deno
"""
import shutil
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

try:
    import yt_dlp
    from yt_dlp.utils import download_range_func
except ImportError:
    sys.exit('yt-dlp is missing. Run:  python -m pip install -U "yt-dlp[default]"')

OUTPUT_DIR = Path.home() / "Downloads" / "YouTube"


def parse_time(text):
    """'90' -> 90, '1:30' -> 90, '1:02:03' -> 3723."""
    parts = text.strip().split(":")
    if not 1 <= len(parts) <= 3 or not all(p.isdecimal() for p in parts):
        raise ValueError("Use seconds, MM:SS or HH:MM:SS")
    seconds = 0
    for part in parts:
        seconds = seconds * 60 + int(part)
    return seconds


def parse_selection(text, total):
    """'all' or '1,3,5-8' -> sorted list of numbers."""
    text = text.strip().lower()
    if text in ("", "all"):
        return list(range(1, total + 1))
    chosen = set()
    for item in text.replace(" ", "").split(","):
        first, dash, last = item.partition("-")
        first = int(first)
        last = int(last) if dash else first
        if not 1 <= first <= last <= total:
            raise ValueError(f"Numbers must be between 1 and {total}")
        chosen.update(range(first, last + 1))
    return sorted(chosen)


def fmt(seconds):
    if not seconds:
        return "?"
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02}:{s:02}" if h else f"{m}:{s:02}"


def ask_until_valid(prompt, convert):
    while True:
        try:
            return convert(input(prompt))
        except ValueError as error:
            print(f"  Invalid input: {error}")


def ask_yes(prompt):
    return input(f"{prompt} [y/N]: ").strip().lower() == "y"


def ask_range(duration):
    """Return (start, end) in seconds, or None for the whole video."""
    if not ask_yes("Download only a part of it?"):
        return None
    while True:
        start = ask_until_valid("  Start (Enter = beginning): ",
                                lambda t: parse_time(t) if t.strip() else 0)
        end = ask_until_valid("  End   (Enter = end of video): ",
                              lambda t: parse_time(t) if t.strip() else None)
        if duration and start >= duration:
            print(f"  Start must be before {fmt(duration)}")
        elif end is not None and end <= start:
            print("  End must be after start")
        else:
            if start == 0 and end is None:
                return None
            return start, end if end is not None else float("inf")


def short_side(f):
    """The 'p' number of a format (also correct for vertical videos)."""
    sides = [x for x in (f.get("width"), f.get("height")) if x]
    return min(sides) if sides else 0


def size_of(f, duration):
    """Size in bytes (reported or estimated), None if unknown."""
    size = f.get("filesize") or f.get("filesize_approx")
    if not size and f.get("tbr") and duration:
        size = f["tbr"] * 1000 / 8 * duration
    return size


def pick_formats(info, quality):
    """Best (video, audio) formats not above `quality`. audio may be None."""
    formats = info.get("formats") or []
    videos = [f for f in formats
              if f.get("vcodec") not in (None, "none") and short_side(f)]
    if not videos:
        return None, None
    allowed = [f for f in videos if short_side(f) <= quality]
    target = (max if allowed else min)(map(short_side, allowed or videos))
    video = max((f for f in videos if short_side(f) == target), key=lambda f: (
        str(f.get("vcodec")).startswith("avc1"),
        f.get("protocol") == "https",
        f.get("tbr") or 0))
    audio = None
    if video.get("acodec") in (None, "none"):
        audios = [f for f in formats if f.get("vcodec") == "none"
                  and f.get("acodec") not in (None, "none")]
        if audios:
            audio = max(audios, key=lambda f: (
                f.get("language_preference") or 0,
                f.get("ext") == "m4a",
                f.get("tbr") or 0))
    return video, audio


def estimate(info, section, quality):
    """Expected size in bytes; quality None means MP3 192k."""
    duration = info.get("duration")
    fraction = 1
    if section and duration:
        start, end = section
        fraction = (min(end, duration) - start) / duration
    if quality is None:
        return duration * 192_000 / 8 * fraction if duration else None
    sizes = [size_of(f, duration) for f in pick_formats(info, quality) if f]
    if not sizes or not all(sizes):
        return None
    return sum(sizes) * fraction


def fmt_size(size):
    if not size:
        return "unknown size"
    if size >= 1024 ** 3:
        return f"~{size / 1024 ** 3:.2f} GB"
    return f"~{size / 1024 ** 2:.1f} MB"


def total_size(jobs, quality):
    sizes = [estimate(info, section, quality) for info, section in jobs]
    return sum(sizes) if all(sizes) else None


def ask_quality(jobs):
    """Show the available qualities with sizes and return the chosen one."""
    qualities = sorted({short_side(f) for info, _ in jobs
                        for f in info.get("formats") or []
                        if f.get("vcodec") not in (None, "none")
                        and short_side(f) >= 144}, reverse=True)
    if not qualities:
        return 100_000  # nothing listed: just take the best
    print("\nQuality" + (" (maximum for each video)" if len(jobs) > 1 else "") + ":")
    for number, quality in enumerate(qualities, 1):
        print(f"  {number}) {quality}p   {fmt_size(total_size(jobs, quality))}")

    def convert(text):
        number = int(text)
        if not 1 <= number <= len(qualities):
            raise ValueError(f"Choose 1 to {len(qualities)}")
        return qualities[number - 1]

    return ask_until_valid("Choose a number: ", convert)


def download(info, quality, section, folder):
    url = info.get("webpage_url") or info.get("original_url")
    as_mp3 = quality is None
    name = "%(title).120B [%(id)s]"
    if not as_mp3:
        name += " %(height)sp"
    if section:
        start, end = section
        name += f" {int(start)}-{'end' if end == float('inf') else int(end)}"
    options = {
        "outtmpl": str(folder / f"{name}.%(ext)s"),
        "noplaylist": True,
        "windowsfilenames": True,
    }
    if as_mp3:
        options["format"] = "bestaudio/best"
        options["postprocessors"] = [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "192",
        }]
    else:
        video, audio = pick_formats(info, quality)
        chosen = "+".join(f["format_id"] for f in (video, audio) if f)
        options["format"] = f"{chosen}/bv*+ba/b" if chosen else "bv*+ba/b"
        options["merge_output_format"] = "mp4"
    if section:
        # Fast cut: no re-encoding, edges may be off by a few seconds
        options["download_ranges"] = download_range_func(None, [section])
    with yt_dlp.YoutubeDL(options) as ydl:
        ydl.download([url])


def get_info(url):
    query = parse_qs(urlparse(url).query)
    single = False
    if "v" in query and "list" in query:
        single = not ask_yes("This video is inside a playlist. Open the whole playlist?")
    options = {"extract_flat": "in_playlist", "noplaylist": single, "quiet": True}
    with yt_dlp.YoutubeDL(options) as ydl:
        return ydl.extract_info(url, download=False)


def get_details(url):
    """Full information about one video, including its formats."""
    with yt_dlp.YoutubeDL({"noplaylist": True, "quiet": True}) as ydl:
        return ydl.extract_info(url, download=False)


def run_once():
    url = input("\nPaste a YouTube link (Enter to quit): ").strip()
    if not url:
        return False

    info = get_info(url)
    is_playlist = info.get("_type") == "playlist"

    choice = ""
    while choice not in ("1", "2"):
        choice = input("Format: 1) MP4 video   2) MP3 audio : ").strip()
    as_mp3 = choice == "2"

    folder = OUTPUT_DIR
    jobs = []  # (info, section)
    failed = []
    if is_playlist:
        entries = [e for e in info["entries"] if e]
        if not entries:
            print("The playlist is empty or private.")
            return True
        print(f"\nPlaylist: {info.get('title')} ({len(entries)} videos)")
        for number, entry in enumerate(entries, 1):
            print(f"{number:4}. [{fmt(entry.get('duration'))}] {entry.get('title')}")
        numbers = ask_until_valid("\nWhich ones? (all  or  1,3,5-8): ",
                                  lambda t: parse_selection(t, len(entries)))
        trim = ask_yes("Do you want to trim any of them?")
        for number in numbers:
            entry = entries[number - 1]
            section = None
            if trim:
                print(f"\n#{number} {entry.get('title')} [{fmt(entry.get('duration'))}]")
                section = ask_range(entry.get("duration"))
            print(f"Reading video info: {entry.get('title')}")
            try:
                jobs.append((get_details(entry["url"]), section))
            except yt_dlp.utils.DownloadError:
                failed.append(entry.get("title"))
        folder = OUTPUT_DIR / yt_dlp.utils.sanitize_filename(
            info.get("title") or "Playlist").rstrip(". ")
    else:
        print(f"\n{info.get('title')} [{fmt(info.get('duration'))}]")
        section = ask_range(info.get("duration"))
        jobs.append((info, section))

    if not jobs:
        print("Nothing to download.")
        return True

    quality = None if as_mp3 else ask_quality(jobs)
    print(f"\nEstimated total size: {fmt_size(total_size(jobs, quality))}")
    if input("Start downloading? [Y/n]: ").strip().lower() == "n":
        return True

    total = len(jobs) + len(failed)
    for index, (details, section) in enumerate(jobs, 1):
        title = details.get("title")
        print(f"\n--- {index}/{len(jobs)}: {title}")
        try:
            download(details, quality, section, folder)
        except yt_dlp.utils.DownloadError:
            failed.append(title)

    print(f"\nDone: {total - len(failed)} ok, {len(failed)} failed. Folder: {folder}")
    for title in failed:
        print(f"  failed: {title}")
    return True


def main():
    for tool in ("ffmpeg", "deno"):
        if not shutil.which(tool):
            print(f"Warning: {tool} not found, downloads may fail.")
    while True:
        try:
            if not run_once():
                break
        except yt_dlp.utils.DownloadError:
            print("Could not read this link. Check it and try again.")
        except KeyboardInterrupt:
            print("\nStopped.")
            break


if __name__ == "__main__":
    main()
