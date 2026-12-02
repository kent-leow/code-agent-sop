#!/usr/bin/env python3
"""Annotate a trimmed recording like the screenshots: coloured banner + per-step box and label.

usage: annotate_recording.py --video IN.mp4 --spec annotate-spec.json --art DIR --steps OUT1,OUT2 \
         --title "case title" --out OUT.mp4 [--min-ssim 0.90] [--min-show 1.2] [--skip-missing]

--spec is the annotate.py spec list (same kind / banner / boxes as the screenshots, coordinates in raw-shot
pixels = recording pixels). For each step (spec "out"), its raw screenshot ("src", relative to --art, taken
during the same recording) is located in the video by per-frame SSIM. While that screen is on, the step's
banner, boxes and labels are drawn; between steps the banner shows "<PHASE> (<ref>): <title>". The banner is a
bar ADDED above the frame, so nothing on the page is covered.

Nothing is synthesised: a step screen shown for less than --min-show s is frozen on its own last frame until
--min-show is reached (a real frame, held longer), so the boxes never sit on top of a different screen.
A step whose screenshot isn't in the video (best SSIM < --min-ssim) fails the run, or is reported and skipped
with --skip-missing (e.g. a shot taken during another recording). ffmpeg: $FFMPEG, else
~/.agent-browser/tools/bin/ffmpeg, else PATH.
"""
import argparse, json, math, os, re, shutil, subprocess, sys, tempfile

COLOUR = {"before": "0xDE350B", "after": "0x00875A", "reg": "0x0052CC", "warn": "0xFF8B00"}
FONT = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
BAR, TOL = 64, 0.03


def die(msg: str) -> None:
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def ffmpeg() -> str:
    for c in (os.environ.get("FFMPEG"), os.path.expanduser("~/.agent-browser/tools/bin/ffmpeg"), shutil.which("ffmpeg")):
        if c and os.access(c, os.X_OK):
            return c
    die("ffmpeg not found")


def run(cmd):
    # stdin=DEVNULL: ffmpeg otherwise reads stdin and swallows the caller's input (e.g. a `while read` job list)
    return subprocess.run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL)


def probe(ff: str, video: str) -> tuple[float, float]:
    """(duration s, fps) from ffmpeg's stream header."""
    err = run([ff, "-hide_banner", "-i", video]).stderr
    d = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err)
    f = re.search(r"([\d.]+) fps", err)
    if not d or not f:
        die(f"cannot read duration/fps of {video}")
    return int(d.group(1)) * 3600 + int(d.group(2)) * 60 + float(d.group(3)), float(f.group(1))


def ssim_series(ff: str, video: str, png: str, work: str) -> list[float]:
    stats = os.path.join(work, "ssim.log")
    r = run([ff, "-hide_banner", "-i", video, "-loop", "1", "-i", png, "-filter_complex",
             f"[0:v]scale=480:270,format=gray[v];[1:v]scale=480:270,format=gray[s];[v][s]ssim=stats_file={stats}:shortest=1",
             "-f", "null", "-"])
    if r.returncode or not os.path.exists(stats):
        die(f"ssim failed for {png}: {r.stderr[-300:]}")
    return [float(m) for m in re.findall(r"All:([\d.]+)", open(stats).read())]


def window(series: list[float], min_ssim: float, tol: float = TOL):
    """(best, first, last) frame indices of the contiguous run around the best match; (best, None, None) if absent."""
    if not series:
        return 0.0, None, None
    best = max(series)
    if best < min_ssim:
        return best, None, None
    a = b = series.index(best)
    while a > 0 and series[a - 1] >= best - tol:
        a -= 1
    while b + 1 < len(series) and series[b + 1] >= best - tol:
        b += 1
    return best, a, b


def plan(wins: list[dict], fps: float, min_show: float) -> list[dict]:
    """wins: [{a, b, ...}] input frame ranges. Sorts, clips each range before the next step's start, adds the
    freeze (hold frames on the range's last frame) needed to reach min_show, and maps to output times."""
    wins = sorted(wins, key=lambda w: w["a"])
    for w, nxt in zip(wins, wins[1:]):
        if nxt["a"] <= w["a"]:
            raise ValueError(f"steps {w['name']} and {nxt['name']} match the same frames")
        w["b"] = min(w["b"], nxt["a"] - 1)
    need, offset = math.ceil(min_show * fps - 1e-9), 0
    for w in wins:
        w["hold"] = max(0, need - (w["b"] - w["a"] + 1))
        w["loop_start"] = w["b"] + offset            # frame index in the stream after earlier freezes
        w["t0"] = (w["a"] + offset) / fps
        w["t1"] = (w["b"] + 1 + w["hold"] + offset) / fps
        offset += w["hold"]
    return wins


def esc(path: str) -> str:
    return path.replace("\\", "\\\\").replace("'", "\\'").replace(":", "\\:")


def build_filter(wins: list[dict], fps: float, colour: str, title_txt: str, text) -> str:
    f = [f"loop=loop={w['hold']}:size=1:start={w['loop_start']}" for w in wins if w["hold"]]
    f += [f"setpts=N/({fps}*TB)", f"pad=iw:ih+{BAR}:0:{BAR}:color={colour}"]

    def dt(txt_path, x, y, size, en, box=None):
        o = f"drawtext=fontfile='{esc(FONT)}':textfile='{esc(txt_path)}':fontcolor=white:fontsize={size}:x={x}:y={y}"
        if box:
            o += f":box=1:boxcolor={box}:boxborderw=5"
        return o + f":enable='{en}'"

    busy = "+".join(f"between(t,{w['t0']:.3f},{w['t1'] - 0.001:.3f})" for w in wins) or "0"
    f.append(dt(title_txt, 24, 20, 30, f"not({busy})"))
    for n, w in enumerate(wins):
        en = f"between(t,{w['t0']:.3f},{w['t1'] - 0.001:.3f})"
        f.append(dt(text(f"b{n}.txt", w["spec"]["banner"]), 24, 20, 30, en))
        for m, (x, y, bw, bh, label) in enumerate(w["spec"]["boxes"]):
            f.append(f"drawbox=x={x}:y={y + BAR}:w={bw}:h={bh}:color={colour}:t=6:enable='{en}'")
            f.append(dt(text(f"l{n}_{m}.txt", label), f"{x + bw - 12}-tw", y + BAR + 10, 20, en, box=colour))
    return ",".join(f)


def main():
    p = argparse.ArgumentParser()
    for k in ("--video", "--spec", "--art", "--steps", "--title", "--out"):
        p.add_argument(k, required=True)
    p.add_argument("--min-ssim", type=float, default=0.90)
    p.add_argument("--min-show", type=float, default=1.2)
    p.add_argument("--skip-missing", action="store_true", help="report and skip steps not in this video")
    a = p.parse_args()
    if os.path.abspath(a.out) == os.path.abspath(a.video):
        die("--out must differ from --video")
    specs = {s["out"]: s for s in json.load(open(a.spec))}
    names = [o for o in a.steps.split(",") if o]
    if not names:
        die("--steps is empty")
    missing = [o for o in names if o not in specs]
    if missing:
        die(f"steps not in spec: {', '.join(missing)}")
    steps = [specs[o] for o in names]
    kinds = {s["kind"] for s in steps}
    if len(kinds) != 1 or not kinds <= COLOUR.keys():
        die(f"steps must share one known kind, got {sorted(kinds)}")
    colour = COLOUR[kinds.pop()]
    ff = ffmpeg()
    _, fps = probe(ff, a.video)
    work = tempfile.mkdtemp(prefix="annrec-")
    try:
        wins = []
        for s in steps:
            src = os.path.join(a.art, s["src"])
            if not os.path.exists(src):
                die(f"missing source shot {src}")
            best, i0, i1 = window(ssim_series(ff, a.video, src, work), a.min_ssim)
            if i0 is None:
                msg = f"step {s['out']} not found in video (best SSIM {best:.3f} < {a.min_ssim})"
                if not a.skip_missing:
                    die(msg)
                print(f"  SKIPPED {msg}")
                continue
            wins.append({"name": s["out"], "a": i0, "b": i1, "best": best, "spec": s})
        try:
            wins = plan(wins, fps, a.min_show)
        except ValueError as e:
            die(str(e))

        def text(name, s):
            path = os.path.join(work, name)
            open(path, "w").write(s)
            return path

        b0 = steps[0]["banner"]
        prefix = b0.split("): ")[0] + ")" if "): " in b0 else steps[0]["kind"].upper()
        script = os.path.join(work, "filter.txt")
        open(script, "w").write(build_filter(wins, fps, colour, text("title.txt", f"{prefix}: {a.title}"), text))
        r = run([ff, "-hide_banner", "-y", "-i", a.video, "-filter_script:v", script, "-an", "-c:v", "libx264",
                 "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", "-movflags", "+faststart", a.out])
        if r.returncode:
            die(f"encode failed: {r.stderr[-500:]}")
        for w in wins:
            frozen = f", frozen +{w['hold'] / fps:.2f}s" if w["hold"] else ""
            print(f"  {w['name']}: {w['t0']:.2f}-{w['t1']:.2f}s (SSIM {w['best']:.3f}{frozen})")
        print(f"annotated {os.path.basename(a.out)}: {probe(ff, a.out)[0]:.1f}s, {len(wins)}/{len(steps)} steps")
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
