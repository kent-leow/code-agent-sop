#!/usr/bin/env python3
"""Trim idle gaps from a real agent-browser recording so viewers don't wait between steps.

usage: trim_recording.py RAW.mp4 OUT.mp4 [--still-cap 1.0] [--motion-speed 2] [--hold 1.5] [--min-ssim 0.98]

Nothing is synthesised: every frame in OUT is a frame of RAW. Only the time each frame stays on screen changes:
  - still stretch (screen unchanged > 0.5 s, e.g. agent thinking between steps) -> shown at most --still-cap s
  - motion (changes <= 0.5 s apart: cursor travel, typing, toasts)             -> played --motion-speed x faster
  - final frame (the result)                                                    -> held --hold s
Every visual change in RAW is kept, in order. Guard: OUT's last frame must match RAW's (SSIM >= --min-ssim),
else exit 1 and the caller keeps the untrimmed file. ffmpeg: $FFMPEG, else ~/.agent-browser/tools/bin/ffmpeg, else PATH.
"""
import argparse, os, re, shutil, subprocess, sys, tempfile

MOTION_GAP_S, MIN_FRAME_S = 0.5, 1 / 30


def retime(pts: list[float], total: float, still_cap: float, motion_speed: float, hold: float) -> list[float]:
    """Display duration per kept frame. pts = start time of each distinct frame (ascending), total = RAW length."""
    if not pts:
        raise ValueError("no frames")
    out = []
    for i, t in enumerate(pts):
        if i + 1 == len(pts):
            out.append(hold)
            continue
        gap = pts[i + 1] - t
        out.append(max(gap / motion_speed if gap <= MOTION_GAP_S else min(gap, still_cap), MIN_FRAME_S))
    return out


def ffmpeg() -> str:
    for c in (os.environ.get("FFMPEG"), os.path.expanduser("~/.agent-browser/tools/bin/ffmpeg"), shutil.which("ffmpeg")):
        if c and os.access(c, os.X_OK):
            return c
    sys.exit("ERROR: ffmpeg not found (run qa-evidence-testing install.sh or set FFMPEG)")


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True)


def last_frame(ff: str, video: str, png: str) -> None:
    r = run([ff, "-hide_banner", "-loglevel", "error", "-y", "-sseof", "-0.1", "-i", video, "-frames:v", "1", png])
    if r.returncode or not os.path.exists(png):
        sys.exit(f"ERROR: cannot read last frame of {video}: {r.stderr[-300:]}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("raw"); p.add_argument("out")
    p.add_argument("--still-cap", type=float, default=1.0)
    p.add_argument("--motion-speed", type=float, default=2.0)
    p.add_argument("--hold", type=float, default=1.5)
    p.add_argument("--min-ssim", type=float, default=0.98)
    a = p.parse_args()
    if os.path.abspath(a.raw) == os.path.abspath(a.out):
        sys.exit("ERROR: OUT must differ from RAW (keep the raw capture)")
    ff = ffmpeg()
    work = tempfile.mkdtemp(prefix="trim-")
    try:
        r = run([ff, "-hide_banner", "-i", a.raw, "-vf", "mpdecimate,showinfo", "-fps_mode", "vfr", f"{work}/%06d.png"])
        m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
        if r.returncode or not m:
            sys.exit(f"ERROR: cannot decode {a.raw}: {r.stderr[-300:]}")
        total = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
        pts = [float(x) for x in re.findall(r"pts_time:([\d.]+)", r.stderr)]
        frames = sorted(f for f in os.listdir(work) if f.endswith(".png"))
        if not frames or len(frames) != len(pts):
            sys.exit(f"ERROR: frame/timestamp mismatch ({len(frames)} vs {len(pts)})")
        durs = retime(pts, total, a.still_cap, a.motion_speed, a.hold)
        with open(f"{work}/list.txt", "w") as lst:
            for f, d in zip(frames, durs):
                lst.write(f"file '{work}/{f}'\nduration {d:.4f}\n")
            lst.write(f"file '{work}/{frames[-1]}'\n")  # concat demuxer needs the last file repeated
        r = run([ff, "-hide_banner", "-y", "-f", "concat", "-safe", "0", "-i", f"{work}/list.txt",
                 "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                 "-movflags", "+faststart", a.out])
        if r.returncode:
            sys.exit(f"ERROR: encode failed: {r.stderr[-300:]}")
        last_frame(ff, a.raw, f"{work}/raw-last.png"); last_frame(ff, a.out, f"{work}/out-last.png")
        s = re.search(r"All:([\d.]+)", run([ff, "-hide_banner", "-i", f"{work}/raw-last.png", "-i", f"{work}/out-last.png",
                                            "-lavfi", "ssim", "-f", "null", "-"]).stderr)
        ssim = float(s[1]) if s else 0.0
        if ssim < a.min_ssim:
            os.remove(a.out)
            sys.exit(f"ERROR: trimmed end frame differs from raw (SSIM {ssim:.3f} < {a.min_ssim})")
        print(f"trimmed {os.path.basename(a.raw)}: {total:.1f}s -> {sum(durs):.1f}s, {len(frames)} changes kept, end-frame SSIM {ssim:.3f}")
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
