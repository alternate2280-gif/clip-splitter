#!/usr/bin/env python3
"""
Clip Splitter: download a YouTube video and split it into 61-second clips.

Usage:
    python clip_splitter.py "https://www.youtube.com/watch?v=VIDEO_ID"
    python clip_splitter.py URL --length 61 --out my_clips --fast

The last clip is whatever is left over (it can be shorter than 61 seconds).

Only download videos you own or have permission to use (see YouTube's Terms of Service).
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

try:
    import yt_dlp
except ImportError:
    sys.exit("yt-dlp is not installed. Run:  pip install -r requirements.txt")


def check_ffmpeg():
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        sys.exit("ffmpeg is not installed or not on your PATH. See README.md for install steps.")


def download(url: str, work_dir: Path, cookies: str | None = None,
             max_seconds: float | None = None) -> tuple[Path, str]:
    """Download the video as a single MP4 and return (file path, video title)."""
    work_dir.mkdir(parents=True, exist_ok=True)
    opts = {
        "format": "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b",
        "merge_output_format": "mp4",
        "outtmpl": str(work_dir / "%(id)s.%(ext)s"),
        "noplaylist": True,
        "quiet": False,
    }
    if cookies:  # contents of a cookies.txt file, for servers YouTube blocks
        cookie_file = work_dir / "cookies.txt"
        cookie_file.write_text(cookies)
        opts["cookiefile"] = str(cookie_file)
    if max_seconds:
        def too_long(info, *, incomplete=False):
            d = info.get("duration")
            if d and d > max_seconds:
                return f"That video is longer than {max_seconds / 60:.0f} minutes, which this site doesn't allow."
        opts["match_filter"] = too_long
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        if not info or not info.get("requested_downloads") and not list(work_dir.glob("*.mp4")):
            raise yt_dlp.utils.DownloadError(
                f"That video is longer than {max_seconds / 60:.0f} minutes, which this site doesn't allow."
                if max_seconds else "Nothing was downloaded.")
        path = Path(ydl.prepare_filename(info)).with_suffix(".mp4")
    if not path.exists():
        # Fall back to whatever file yt-dlp produced for this id
        matches = list(work_dir.glob(f"{info['id']}.*"))
        if not matches:
            sys.exit("Download finished but the video file could not be found.")
        path = matches[0]
    return path, info.get("title") or info["id"]


def duration_of(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True, check=True,
    )
    return float(out.stdout.strip())


def safe_name(title: str) -> str:
    keep = "".join(c if c.isalnum() or c in " -_" else "_" for c in title).strip()
    return (keep or "video")[:80]


def split(video: Path, out_dir: Path, length: int, fast: bool, prefix: str,
          keep_leftover: bool = True, progress=None) -> list[Path]:
    """Split video into consecutive clips of `length` seconds; the last clip is the remainder."""
    out_dir.mkdir(parents=True, exist_ok=True)
    total = duration_of(video)
    clips = []
    start, n = 0.0, 1
    while start < total - 0.05:
        dur = min(length, total - start)
        if dur < length - 0.05 and not keep_leftover:
            break
        if progress:
            progress(n, start, total)
        out = out_dir / f"{prefix}_part{n:03d}.mp4"
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
               "-ss", f"{start}", "-i", str(video), "-t", f"{dur}"]
        if fast:
            # No re-encode: very fast, but cuts snap to keyframes so lengths are approximate.
            cmd += ["-c", "copy", "-avoid_negative_ts", "make_zero"]
        else:
            # Re-encode so every clip starts and ends exactly where it should.
            cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                    "-c:a", "aac", "-b:a", "160k"]
        cmd += ["-movflags", "+faststart", str(out)]
        print(f"  making clip {n} ({start:.0f}s to {start + dur:.0f}s)")
        subprocess.run(cmd, check=True)
        clips.append(out)
        start += length
        n += 1
    return clips


def main():
    p = argparse.ArgumentParser(description="Download a YouTube video and split it into clips.")
    p.add_argument("url", help="YouTube video link")
    p.add_argument("--length", type=int, default=61, help="clip length in seconds (default 61)")
    p.add_argument("--out", default="clips", help="output folder (default: ./clips)")
    p.add_argument("--fast", action="store_true",
                   help="skip re-encoding (much faster, but clip lengths are approximate)")
    p.add_argument("--keep", action="store_true", help="keep the full downloaded video")
    args = p.parse_args()

    check_ffmpeg()
    out_root = Path(args.out)
    work = out_root / "_download"

    print(f"Downloading {args.url} ...")
    try:
        video, title = download(args.url, work)
    except yt_dlp.utils.DownloadError as e:
        sys.exit(f"Could not download that video: {e}\nTip: update yt-dlp with  pip install -U yt-dlp")
    total = duration_of(video)
    name = safe_name(title)
    print(f"Got '{title}' ({total:.1f}s). Splitting into {args.length}-second clips ...")

    clips = split(video, out_root / name, args.length, args.fast, name)
    for c in clips:
        print(f"  {c.name}  {duration_of(c):6.1f}s")
    print(f"\nDone: {len(clips)} clips in {out_root / name}")

    if not args.keep:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
