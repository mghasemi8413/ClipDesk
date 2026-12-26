"""
Download only a chosen part of a YouTube video (video or audio).
Needs: python, yt-dlp, ffmpeg  (run via Start_Cutter.bat)
"""
import os
import re
import shutil
from yt_dlp import YoutubeDL
from yt_dlp.utils import download_range_func, sanitize_filename

# اگه یوتیوب گفت "confirm you're not a bot" اینو بذار مثلا "chrome" یا "firefox" یا "edge"
COOKIES_BROWSER = None

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(BASE_DIR, "clips")          # default save folder at every start
TEMP_DIR = os.path.join(BASE_DIR, "_temp_download")
AUDIO_FORMATS = ("wav", "mp3")
WAV_BYTES_PER_SEC = 192000   # 48kHz, 16-bit, stereo
MP3_BYTES_PER_SEC = 24000    # 192 kbps


# ---------- helpers ----------
def clean(ex):
    return re.sub(r"\x1b\[[0-9;]*m", "", str(ex)).strip()


def human(b):
    if b >= 1024 ** 3:
        return f"{b / 1024 ** 3:.2f} GB"
    if b >= 1024 ** 2:
        return f"{b / 1024 ** 2:.1f} MB"
    return f"{b / 1024:.0f} KB"


def fmt_time(sec):
    sec = int(round(sec))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def parse_time(text):
    """'1:20' or '1:02:30' -> seconds. Anything else -> None."""
    text = text.strip()
    if not re.fullmatch(r"\d{1,2}(:\d{2}){1,2}", text):
        return None
    parts = [int(p) for p in text.split(":")]
    if len(parts) == 2:
        m, s = parts
        h = 0
    else:
        h, m, s = parts
        if m >= 60:
            return None
    if s >= 60:
        return None
    return h * 3600 + m * 60 + s


def base_opts():
    opts = {"quiet": True, "no_warnings": True, "noprogress": True, "noplaylist": True}
    if shutil.which('node'):
        opts['js_runtimes'] = {'node': {}}
    if COOKIES_BROWSER:
        opts["cookiesfrombrowser"] = (COOKIES_BROWSER,)
    return opts


def print_help_hint():
    print("  Tips: 1) VPN on for the whole system (if you need one)")
    print("        2) Close and run Start_Cutter.bat again (it updates yt-dlp)")
    print("        3) 'not a bot' error -> set COOKIES_BROWSER in yt_cut.py")


# ---------- asking the user ----------
def ask_link():
    while True:
        url = input("YouTube link: ").strip()
        if not url:
            print("  ! The link is empty. Paste a YouTube link.")
            continue
        print("  Reading video info...")
        try:
            with YoutubeDL(base_opts()) as ydl:
                info = ydl.extract_info(url, download=False)
        except Exception as ex:
            print("  ! Could not read this video:", clean(ex)[:300])
            print_help_hint()
            continue
        if info.get("is_live") or not info.get("duration"):
            print("  ! This looks like a live stream / has no fixed length. Try another link.")
            continue
        return url, info


def ask_time(label, check):
    while True:
        raw = input(label).strip()
        if not raw:
            print("  ! This field is empty. Example: 1:20")
            continue
        t = parse_time(raw)
        if t is None:
            print("  ! Invalid time. Use minutes:seconds (1:20) or hours:minutes:seconds (1:02:30).")
            continue
        err = check(t)
        if err:
            print("  ! " + err)
            continue
        return t


def rate(f, duration):
    """approx bytes per second of one format"""
    tbr = f.get("tbr") or f.get("abr")
    if tbr:
        return tbr * 1000 / 8
    size = f.get("filesize") or f.get("filesize_approx")
    if size:
        return size / duration
    return 0


def build_options(info, clip_seconds):
    """returns ordered list of (key, estimated_bytes, is_audio_only)"""
    duration = info["duration"]
    fmts = info.get("formats") or []

    audio_rates = [
        rate(f, duration) for f in fmts
        if f.get("acodec") not in (None, "none") and f.get("vcodec") in (None, "none")
    ]
    audio_rate = max(audio_rates, default=0) or 16000

    by_height = {}
    for f in fmts:
        h = f.get("height")
        if not h or f.get("vcodec") in (None, "none"):
            continue
        key = (str(f.get("vcodec", "")).startswith("avc1"), rate(f, duration))
        if h not in by_height or key > by_height[h]:
            by_height[h] = key

    options = []
    for h in sorted(by_height):
        options.append((str(h), (by_height[h][1] + audio_rate) * clip_seconds, False))
    options.append(("wav", WAV_BYTES_PER_SEC * clip_seconds, True))
    options.append(("mp3", MP3_BYTES_PER_SEC * clip_seconds, True))
    return options


def ask_quality(options):
    print("\nAvailable options (type the number or the audio format):")
    for key, size, audio in options:
        note = "  (audio only)" if audio else ""
        est = f"~ {human(size)}" if size else "size unknown"
        print(f"   {key:>5}   {est}{note}")
    print("  (sizes are approximate)")
    valid = {k for k, _, _ in options}
    while True:
        raw = input("Quality: ").strip().lower()
        if raw.endswith("p"):
            raw = raw[:-1]
        if not raw:
            print("  ! This field is empty. Type one of the options above.")
            continue
        if raw not in valid:
            print("  ! Not available for this video. Choose from: " + ", ".join(k for k, _, _ in options))
            continue
        return raw


# ---------- download ----------
def make_hook():
    def hook(d):
        st = d.get("status")
        if st == "downloading":
            done = d.get("downloaded_bytes") or 0
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            speed = d.get("speed")
            sp = f"{speed / 1048576:.1f} MB/s" if speed else ""
            if total:
                pct = max(0.0, min(100.0, done * 100 / total))
                filled = int(pct / 100 * 30)
                line = f"  [{'█' * filled}{'░' * (30 - filled)}] {pct:5.1f}%  {human(done)} / ~{human(total)}  {sp}"
            else:
                line = f"  Downloading... {human(done)}  {sp}"
            print("\r" + line.ljust(80), end="", flush=True)
        elif st == "finished":
            print("\r" + "  Stream downloaded. Processing...".ljust(80))
    return hook


def pick_downloaded_file(choice):
    """find the finished file inside TEMP_DIR"""
    ext = choice if choice in AUDIO_FORMATS else "mp4"
    expected = os.path.join(TEMP_DIR, f"clip.{ext}")
    if os.path.exists(expected):
        return expected
    files = [
        os.path.join(TEMP_DIR, f) for f in os.listdir(TEMP_DIR)
        if f.startswith("clip") and not f.endswith((".part", ".ytdl", ".temp"))
    ]
    return max(files, key=os.path.getsize) if files else None


def download_clip(url, start, end, choice):
    """downloads into a temp folder, returns the file path (or None on failure)"""
    shutil.rmtree(TEMP_DIR, ignore_errors=True)
    os.makedirs(TEMP_DIR, exist_ok=True)
    opts = base_opts()
    opts.update({
        "download_ranges": download_range_func(None, [(start, end)]),
        "force_keyframes_at_cuts": True,
        "outtmpl": os.path.join(TEMP_DIR, "clip.%(ext)s"),
        "progress_hooks": [make_hook()],
    })
    if choice in AUDIO_FORMATS:
        opts["format"] = "ba/b"
        opts["postprocessors"] = [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": choice,
            "preferredquality": "192",
        }]
    else:
        opts["format"] = f"bv*[height<={choice}]+ba/b[height<={choice}]"
        # prefer H.264 + AAC so Premiere / After Effects open the file easily
        opts["format_sort"] = ["vcodec:h264", "acodec:aac"]
        opts["merge_output_format"] = "mp4"

    print("\n  Downloading... (the bar may take a few seconds to appear)")
    try:
        with YoutubeDL(opts) as ydl:
            ydl.download([url])
    except Exception as ex:
        print("\n  FAILED:", clean(ex)[:400])
        raise
    path = pick_downloaded_file(choice)
    if not path:
        print("\n  FAILED: the downloaded file was not found.")
        return None
    return path


# ---------- saving ----------
def unique_name(folder, base, ext):
    """'name' -> if name.ext exists in folder: 'name 1', 'name 2', ..."""
    if not os.path.exists(os.path.join(folder, f"{base}.{ext}")):
        return base
    n = 1
    while os.path.exists(os.path.join(folder, f"{base} {n}.{ext}")):
        n += 1
    return f"{base} {n}"


def ask_save_path(folder, filename, ext):
    """Windows 'Save As' window. Returns a path, or None if cancelled / unavailable."""
    try:
        import tkinter as tk
        from tkinter import filedialog
    except Exception:
        return None
    try:
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        root.update()
        path = filedialog.asksaveasfilename(
            parent=root,
            title="Save clip as",
            initialdir=folder,
            initialfile=filename,
            defaultextension="." + ext,
            filetypes=[(ext.upper() + " file", "*." + ext)],
        )
        root.destroy()
        return os.path.normpath(path) if path else None
    except Exception:
        return None


def move_file(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if os.path.exists(dst):
        os.remove(dst)   # the Save As window already asked about overwriting
    shutil.move(src, dst)


def save_clip(src, title, state):
    ext = os.path.splitext(src)[1].lstrip(".").lower()
    base = sanitize_filename(title or "").strip()[:100].strip() or "clip"
    folder = state["folder"]
    default_file = unique_name(folder, base, ext) + "." + ext

    print("\n  A 'Save As' window is opening (if you can't see it, check the taskbar)...")
    chosen = ask_save_path(folder, default_file, ext)
    if not chosen:
        chosen = os.path.join(folder, default_file)
        print("  No name/folder was chosen -> saving with the default name in the current folder.")
    if not chosen.lower().endswith("." + ext):
        chosen += "." + ext

    try:
        move_file(src, chosen)
    except Exception as ex:
        print("  ! Could not save there:", clean(ex)[:200])
        chosen = os.path.join(OUT_DIR, unique_name(OUT_DIR, base, ext) + "." + ext)
        try:
            move_file(src, chosen)
            print("  Saved in the default folder instead.")
        except Exception as ex2:
            print("  ! Could not save at all:", clean(ex2)[:200])
            print("  Your clip is still here:", src)
            return
    state["folder"] = os.path.dirname(chosen)   # new default until the program is closed
    shutil.rmtree(TEMP_DIR, ignore_errors=True)
    print(f"\n  SAVED: {chosen}")


def main():
    state = {"folder": OUT_DIR}
    while True:
        print("\n" + "=" * 50)
        url, info = ask_link()
        duration = info["duration"]
        print(f"\n  Title : {info.get('title', '?')}")
        print(f"  Length: {fmt_time(duration)}")

        print("\nTime format: minutes:seconds (1:20) or hours:minutes:seconds (1:02:30)")
        start = ask_time(
            "Start: ",
            lambda t: f"Start is not inside the video (video length is {fmt_time(duration)})."
            if t >= duration else None,
        )

        def check_end(t):
            if t > duration:
                return f"End is after the end of the video (video length is {fmt_time(duration)})."
            if t <= start:
                return f"End must be after the start ({fmt_time(start)})."
            if t - start < 1:
                return "The clip is shorter than 1 second."
            return None

        end = ask_time("End  : ", check_end)
        clip = end - start

        options = build_options(info, clip)
        choice = ask_quality(options)
        size = next(s for k, s, _ in options if k == choice)

        print(f"\n  Clip   : {fmt_time(start)} -> {fmt_time(end)}  (length {fmt_time(clip)})")
        print(f"  Quality: {choice}" + (f"   ~ {human(size)}" if size else ""))

        path = download_clip(url, start, end, choice)
        if path:
            save_clip(path, info.get("title"), state)

        again = input("\nAnother clip? (y/n): ").strip().lower()
        if again != "y":
            break


if __name__ == "__main__":
    main()

