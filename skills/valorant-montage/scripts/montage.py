# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "pillow"]
# ///
"""Beat-synced Valorant montages from your own recordings.

  montage.py setup                                  is everything installed?
  montage.py kills  FILE_OR_FOLDER...               find your own kills (read from the kill feed) -> kills.json
  montage.py sheet  VIDEO START END [--step .1]     pictures with times on them, to find the exact frame of a kill
  montage.py beats  SONG                            tempo and the best drops in a song
  montage.py check  montage.json                    problems in the edit, without rendering
  montage.py render montage.json [--preview]        make the video

The edit is montage.json (see references/edit-format.md). Recordings are only ever read, never changed.
"""
import argparse, json, os, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

try:
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter, ImageFont, __version__ as PIL_VERSION
except ImportError as e:
    sys.exit(f"Missing Python package: {e.name}. Install with:  python -m pip install numpy pillow")

FF, FP = (os.environ.get(n.upper()) or shutil.which(n) or n for n in ("ffmpeg", "ffprobe"))
VIDEO = {".mp4", ".mkv", ".mov", ".webm", ".avi", ".ts"}
SR = 48000
SONG_DB, KILL_DB, DIP_DB = -4.5, -10.5, -5                 # song level, kill sound level, how far the song dips on a kill
CUT_OUT, CUT_IN = .15, .24                                 # seconds of camera movement before and after a cut
CUTS = ("right", "left", "spin", "up")
POOL = ThreadPoolExecutor(min(12, os.cpu_count() or 4))


class Bad(Exception):
    """Something the user can fix."""


def secs(x):
    """12.5, "12.5" or "1:02.5" -> seconds."""
    total = 0.0
    for part in str(x).split(":"): total = total * 60 + float(part)
    return total


def clock(t): return f"{int(t) // 60}:{t % 60:05.2f}"
def ease(x): x = min(1, max(0, x)); return x * x * (3 - 2 * x)
def db(x): return 10 ** (x / 20)


def probe(path):
    r = subprocess.run([FP, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)], capture_output=True, text=True, encoding="utf-8")
    if r.returncode: raise Bad(f"cannot read {path}: {r.stderr.strip()[:200]}")
    info = json.loads(r.stdout)
    v = next((s for s in info["streams"] if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")), None)
    return {"secs": float(info["format"].get("duration", 0)), "video": bool(v), "size": (v["width"], v["height"]) if v else None,
            "audio": any(s["codec_type"] == "audio" for s in info["streams"]),
            "hdr": bool(v) and v.get("color_transfer") in ("smpte2084", "arib-std-b67")}


def pictures(path, start, length, fps, w, h, vf, side=False, tall=False):
    """Frames as if the video were 1920x1080. Wider screens are cropped (from the left only with side=True, which keeps
    the kill feed); narrower ones are stretched, the way they look in the game. tall=True fits a finished vertical video."""
    x = "iw-ow" if side else "(iw-ow)/2"
    fit = "scale=-2:1080,pad=1920:1080:(ow-iw)/2:0" if tall else f"crop='min(iw,ih*16/9)':ih:{x}:0,scale=1920:1080"
    vf = f"fps={fps},{fit},scale=in_color_matrix=bt709:in_range=tv,format=rgb24" + (f",{vf}" if vf else "")
    cmd = [FF, "-v", "error", "-ss", f"{start:.4f}"] + (["-t", f"{length:.4f}"] if length else [])
    p = subprocess.Popen(cmd + ["-i", str(path), "-an", "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    try:
        while len(b := p.stdout.read(w * h * 3)) == w * h * 3:
            yield np.frombuffer(b, "u1").reshape(h, w, 3)
    finally:
        p.kill(); p.stdout.close(); p.wait()


def sound(path, start, length, af="anull", sr=SR, ch=2):
    raw = subprocess.run([FF, "-v", "error", "-ss", f"{start:.4f}"] + (["-t", f"{length:.4f}"] if length else []) +
                         ["-i", str(path), "-vn", "-af", af, "-ac", str(ch), "-ar", str(sr), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, "f4").reshape(-1, ch).copy()


# ---------- finding kills ----------

FEED = (560, 230, 1360, 80)                                # kill feed area of a 1920x1080 picture: w, h, x, y
BAR_DELAY = .07                                            # the kill feed shows a kill about this much after the hit


def own_bars(frame):
    """Kill bars where your team got the kill: [(where green turns to red, is it yours)]. Yours have a yellow portrait."""
    r, g, b = (frame[..., i].astype("i2") for i in range(3))
    teal = (g - r > 35) & (g > 100) & (abs(g - b) < 45)
    red = (r > 190) & (r - g > 80) & (r - b > 80)
    yellow = (r > 150) & (g > 150) & (np.minimum(r, g) - b > 45)
    bars = []
    for top in range(19, FEED[1] - 28, 38):
        rows = slice(top, top + 28)
        teal_x, red_x = (np.flatnonzero(c[rows].mean(0) > .5) for c in (teal, red))
        if len(teal_x) < 40 or len(red_x) < 40 or np.median(teal_x) >= np.median(red_x): continue
        divider = int(red_x[red_x > np.median(teal_x)][0])
        densest = np.convolve(yellow[rows, :divider].sum(0), np.ones(50), "valid").max() if divider >= 50 else 0
        bars.append((divider, densest > 200))
    return bars


def find_kills(path):
    """Seconds of your own kills: a quick look 4 times a second, then frame by frame around each one."""
    if not probe(path)["video"]: raise Bad("no video in this file")
    w, h, x, y = FEED
    look = lambda start, length, fps: pictures(path, start, length, fps, w, h, f"crop={w}:{h}:{x}:{y}", side=True)
    tracks = []
    for i, frame in enumerate(look(0, None, 4)):
        t, used = i / 4, set()
        for divider, mine in own_bars(frame):
            k = next((k for k, a in enumerate(tracks) if k not in used and abs(a["x"] - divider) < 5
                      and t - a["last"] <= 1.5 and t - a["first"] < 9), None)
            if k is None: tracks.append({"x": divider, "first": t, "seen": 0, "mine": 0}); k = len(tracks) - 1
            a = tracks[k]; used.add(k)
            a["last"], a["seen"], a["mine"] = t, a["seen"] + 1, a["mine"] + mine
    out = []
    for a in tracks:
        if a["seen"] < 6 or a["mine"] <= a["seen"] / 2: continue
        # two kills can have bars of the same width, so look for the moment there is one more of them than before
        lo = max(0, a["first"] - .7)
        n = [sum(abs(d - a["x"]) < 5 for d, _ in own_bars(f)) for f in look(lo, a["first"] - lo + .3, 60)]
        up = [lo + i / 60 for i in range(1, len(n) - 3) if min(n[i:i + 4]) > max(n[max(0, i - 4):i])]
        out.append(round(max(0, min(up, key=lambda t: abs(t - a["first"]), default=a["first"]) - BAR_DELAY), 2))
    return sorted(out)


def cmd_kills(a):
    out, files = Path(a.out), []
    for p in map(Path, a.paths):
        if p.is_dir(): files += sorted(f for f in p.iterdir() if f.suffix.lower() in VIDEO)
        elif p.is_file(): files.append(p)
        else: raise Bad(f"not found: {p}")
    done = json.loads(out.read_text("utf-8")) if out.exists() else {}
    todo = [f for f in files if a.fresh or str(f.resolve()) not in done]
    print(f"{len(files)} videos, {len(todo)} to scan")
    def one(f):
        try: return f, find_kills(f)
        except Exception as e: return f, f"{type(e).__name__}: {e}"
    with ThreadPoolExecutor(3) as ex:
        for f, r in ex.map(one, todo):
            if isinstance(r, str): print(f"FAILED {f.name}: {r}", flush=True); continue
            done[str(f.resolve())] = r
            out.write_text(json.dumps(done, indent=1, ensure_ascii=False), "utf-8")
            print(f"{f.name}: {len(r)} kills  " + ", ".join(clock(t) for t in r), flush=True)
    print(f"-> {out}")


def cmd_sheet(a):
    start, end, cols = secs(a.start), secs(a.end), 4
    info = probe(a.video)
    if not info["video"]: raise Bad("this file has no video")
    times = np.arange(start, min(end, info["secs"]) + 1e-6, a.step)
    if not len(times): raise Bad(f"the video is only {info['secs']:.1f} s long")
    if len(times) > 40: raise Bad(f"that is {len(times)} pictures: use a shorter range or a bigger --step (40 at most)")
    box = {"full": (0, 0, 1920, 1080), "center": (480, 270, 1440, 810), "feed": (1360, 80, 1920, 395)}[a.view]
    cells, want = [], 0
    for i, f in enumerate(pictures(a.video, start, None, 60, 1920, 1080, "", side=a.view == "feed", tall=info["size"][1] > info["size"][0])):
        while want < len(times) and round((times[want] - start) * 60) == i:
            im = Image.fromarray(f).crop(box).resize((480, 270), Image.LANCZOS); d = ImageDraw.Draw(im)
            d.rectangle((0, 0, 104, 24), fill="black"); d.text((6, 2), f"{times[want]:.2f}", fill="yellow", font=font(None, 18))
            cells.append(im); want += 1
        if want >= len(times): break
    if not cells: raise Bad("no pictures there")
    cols = min(cols, len(cells)); rows = -(-len(cells) // cols)
    sheet = Image.new("RGB", (cols * 484, rows * 274))
    for i, im in enumerate(cells): sheet.paste(im, (i % cols * 484, i // cols * 274))
    sheet.save(a.out); print(f"{len(cells)} pictures, {times[0]:.2f}-{times[len(cells) - 1]:.2f} s -> {a.out}")


# ---------- the song ----------

def find_beats(path):
    sr, hop, size = 22050, 110, 1024
    x = sound(path, 0, None, sr=sr, ch=1)[:, 0]
    if len(x) < sr * 10: raise Bad("the song is shorter than 10 seconds")
    win, n = np.hanning(size).astype("f4"), (len(x) - size) // hop
    flux, power, low, last = np.zeros(n), np.zeros(n), np.zeros(n), None
    for i in range(0, n, 4000):
        idx = np.arange(i, min(n, i + 4000))[:, None] * hop + np.arange(size)
        mag = np.abs(np.fft.rfft(x[idx] * win, axis=1)); lg = np.log1p(20 * mag)
        flux[i:i + len(idx)] = np.maximum(0, np.diff(lg, axis=0, prepend=lg[:1] if last is None else last)).sum(1)
        power[i:i + len(idx)] = (mag ** 2).sum(1); low[i:i + len(idx)] = (mag[:, 1:8] ** 2).sum(1); last = lg[-1:]
    rate, t = sr / hop, (np.arange(n) * hop + size / 2) / sr
    env = flux - np.convolve(flux, np.ones(81) / 81, "same"); env = np.maximum(env, 0) / (env.std() + 1e-9)
    # rough tempo from how well the song lines up with itself one beat later, then refined over the whole song
    f = np.fft.rfft(env, 2 * n); ac = np.fft.irfft(abs(f) ** 2)[:n]
    lags = np.arange(int(rate * 60 / 190), int(rate * 60 / 70) + 1)
    score = (ac[lags] + .5 * ac[2 * lags]) * np.exp(-.5 * (np.log2(60 * rate / lags / 125) / .7) ** 2)
    rough = 60 * rate / lags[np.argmax(score)]
    def comb(bpm):                                          # how much of the song's hits fall on one spot in the beat, and where
        step = 60 / bpm; nb = round(step / .008); h = np.bincount(((t % step) / step * nb).astype(int) % nb, env, nb)
        h = h + np.roll(h, 1) + np.roll(h, -1)
        return h.max(), (np.argmax(h) + .5) / nb * step
    def refine(around):
        return max((comb(b)[0] * np.exp(-.5 * (np.log2(b / 125) / .7) ** 2), float(b)) for b in np.arange(around * .97, around * 1.03, .01))
    # the rough tempo can be off by a simple ratio (3 beats heard as 2), so the neighbours get a chance too
    bpm = max(refine(rough * r) for r in (1, 3 / 2, 2 / 3, 4 / 3, 3 / 4) if 70 <= rough * r <= 190)[1]
    if abs(bpm - round(bpm)) < .06: bpm = float(round(bpm))          # almost every produced song has a whole-number tempo
    step, first = 60 / bpm, comb(bpm)[1]
    # a drop: the bass and the loudness jump up and stay up
    beats = np.arange(first, t[-1] - 8 * step, step); bound = np.searchsorted(t, np.append(beats, beats[-1] + step))
    level = lambda s: 10 * np.log10(np.array([s[a:b].mean() if b > a else 0 for a, b in zip(bound, bound[1:])]) + 1e-6)
    lo, full = level(low), level(power); jumps = []
    for i in range(4, len(beats) - 8):
        rise = lambda v: v[i:i + 8].mean() - v[i - 2:i].mean()
        jumps.append((rise(lo) + rise(full) + .5 * (full[i:i + 8].mean() - full.mean()), i))
    picks = []
    for s, i in sorted(jumps, reverse=True):
        if all(abs(i - j) >= 12 for _, j in picks): picks.append((s, i))
        if len(picks) == 6: break
    return {"bpm": round(bpm, 2), "beat_seconds": round(step, 4), "first_beat": round(float(first), 3), "song_seconds": round(len(x) / sr, 1),
            "drops": [{"at": round(float(beats[i]), 3), "strength": round(float(s), 1)} for s, i in picks]}


# ---------- reading the edit ----------

def font(path, size):
    """The font in the edit, else a heavy one this computer has."""
    for p in ([path] if path else []) + ["impact.ttf", "Impact.ttf", "/System/Library/Fonts/Supplemental/Impact.ttf", "arialbd.ttf",
                                         "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "DejaVuSans-Bold.ttf"]:
        try: return ImageFont.truetype(str(p), size)
        except OSError: pass
    return ImageFont.load_default(size)


def load_edit(path):
    """montage.json with the defaults filled in, and everything that is wrong with it: (edit, errors, warnings)."""
    path = Path(path).resolve(); errors, warns, seen = [], [], {}
    try: e = json.loads(path.read_text("utf-8-sig"))
    except FileNotFoundError: raise Bad(f"not found: {path}")
    except json.JSONDecodeError as x: raise Bad(f"{path.name} is not valid JSON: {x}")
    def need(d, key, where):
        if key not in d: raise Bad(f"{where}: \"{key}\" is missing")
        return d[key]
    def file(name, where):
        p = (path.parent / Path(name).expanduser()).resolve()
        if p not in seen:
            seen[p] = None
            if not p.is_file(): errors.append(f"{where}: file not found: {p}")
            else: seen[p] = probe(p)
        return p
    song = need(e, "song", "montage.json")
    song["file"], song["drop"], song["bpm"] = file(need(song, "file", "song"), "song"), secs(need(song, "drop", "song")), float(need(song, "bpm", "song"))
    if not 40 <= song["bpm"] <= 260: raise Bad("song: bpm should be between 40 and 260")
    beat = 60 / song["bpm"]
    e["wide"] = e.get("format", "landscape") != "vertical"
    if e.get("format", "landscape") not in ("landscape", "vertical"): errors.append('format: use "landscape" or "vertical"')
    clips = need(e, "clips", "montage.json")
    if not clips: raise Bad("clips: the list is empty")
    e["end"] = float(need(e, "end", "montage.json"))
    for n, c in enumerate(clips):
        where = f"clip {n + 1} ({c.get('file', '?')})"
        c["path"], c["in"] = file(need(c, "file", where), where), float(need(c, "in", where))
        c["cut"] = c.get("cut", CUTS[n % len(CUTS)])
        if c["cut"] not in (*CUTS, "zoom", "none"): errors.append(f"{where}: cut should be one of {', '.join(CUTS)}, zoom, none")
        if not need(c, "kills", where): raise Bad(f"{where}: needs at least one kill")
        for k in c["kills"]:
            k["t"], k["beat"], k["power"] = secs(need(k, "t", where)), float(need(k, "beat", where)), float(k.get("power", .9))
            k["zoom"] = float(k.get("zoom", 1 if e["wide"] else 1.84))
            s = k.get("sound", "game" if k["power"] else "none")
            if isinstance(s, dict):
                s = {"path": file(need(s, "file", where), where), "at": secs(s.get("at", 0)), "len": float(s.get("len", 1.3)), "db": float(s.get("db", 0))}
            elif s == "game": s = {"path": c["path"], "at": max(0, k["t"] - .03), "len": .95, "db": float(k.get("sound_db", 0)), "shot": k["t"]}
            elif s == "none": s = None
            else: errors.append(f"{where}: sound should be \"game\", \"none\" or {{\"file\", \"at\", \"len\"}}"); s = None
            if s and seen.get(s["path"]) and not seen[s["path"]]["audio"]: warns.append(f"{s['path'].name} has no sound, so kills that use it are silent"); s = None
            k["sound"] = s
        ks = c["kills"]
        for p, q in zip(ks, ks[1:]):
            if q["t"] <= p["t"] or q["beat"] <= p["beat"]: errors.append(f"{where}: kills must be in order, in both t and beat")
        out = clips[n + 1]["in"] if n + 1 < len(clips) else e["end"]
        c["out"] = float(out)
        if not c["in"] < ks[0]["beat"]: errors.append(f"{where}: the first kill (beat {ks[0]['beat']:g}) must come after the cut in (beat {c['in']:g})")
        if not ks[-1]["beat"] < c["out"]: errors.append(f"{where}: the last kill (beat {ks[-1]['beat']:g}) must come before the next cut (beat {c['out']:g})")
        lead, tail = (ks[0]["beat"] - c["in"]) * beat, (c["out"] - ks[-1]["beat"]) * beat
        c["before"], c["after"] = float(c.get("before", max(.1, lead))), float(c.get("after", max(.1, tail * .85)))
        if ks[0]["t"] - c["before"] < 0: errors.append(f"{where}: starts {c['before']:g} s before a kill at {ks[0]['t']:g} s, which is before the video begins")
        info = seen.get(c["path"])
        if info:
            if not info["video"]: errors.append(f"{where}: no video in this file")
            if ks[-1]["t"] + c["after"] > info["secs"] + .1: errors.append(f"{where}: needs {ks[-1]['t'] + c['after']:.2f} s but the video is {info['secs']:.2f} s long")
            if info["hdr"]: warns.append(f"{where}: an HDR recording, colours may look washed out")
        if tail < .3: warns.append(f"{where}: only {tail:.2f} s after the last kill, the cut may hide it")
        points = [(c["in"] * beat, ks[0]["t"] - c["before"])] + [(k["beat"] * beat, k["t"]) for k in ks] + [(c["out"] * beat, ks[-1]["t"] + c["after"])]
        for (a, sa), (b, sb) in zip(points, points[1:]):
            if b <= a or sb <= sa: continue                 # already an error above
            if (sb - sa) / (b - a) > 8: warns.append(f"{where}: {sa:.1f}-{sb:.1f} s plays {(sb - sa) / (b - a):.0f}x fast, give it more beats or split the clip")
            if (sb - sa) / (b - a) < .3: warns.append(f"{where}: {sa:.1f}-{sb:.1f} s plays at {(sb - sa) / (b - a):.2f}x, which may look choppy")
    intro = e.get("intro")
    if intro:
        intro["beats"], intro["t"] = float(intro.get("beats", 8)), secs(intro.get("t", 0))
        intro["path"] = file(intro.get("file", clips[0]["file"]), "intro")
        if seen.get(intro["path"]) and intro["t"] + intro["beats"] * beat > seen[intro["path"]]["secs"]: errors.append("intro: runs past the end of its video")
    outro = e.get("outro")
    if outro: outro["seconds"] = float(outro.get("seconds", 4))
    for x in e.setdefault("text", []):
        for key in ("text", "from", "to"): need(x, key, "text")
        if not float(x["from"]) < float(x["to"]): errors.append(f"text \"{x['text']}\": \"from\" must be before \"to\"")
    e["font"] = file(e["font"], "font") if e.get("font") else None
    e["beat"], e["first"] = beat, clips[0]["in"] - (intro["beats"] if intro else 0)
    e["game_end"] = (e["end"] - e["first"]) * beat
    e["total"] = e["game_end"] + (outro["seconds"] if outro else 0)
    e["song_at"] = song["drop"] + e["first"] * beat
    info = seen.get(song["file"])
    if info and not info["audio"]: errors.append("song: no sound in this file")
    if info and e["song_at"] + e["total"] > info["secs"] + .5: warns.append("song: it ends before the montage does")
    if e["song_at"] < 0: warns.append(f"song: the montage starts {-e['song_at']:.1f} s before the song does, so it starts silent")
    e["out"] = (path.parent / e.get("output", "montage.mp4")).resolve()
    if e["out"] in seen: errors.append("output: this would overwrite one of your source files")
    return e, list(dict.fromkeys(errors)), list(dict.fromkeys(warns))


def report(e, errors, warns):
    at = lambda b: (b - e["first"]) * e["beat"]
    print(f"{e['total']:.1f} s, {'landscape' if e['wide'] else 'vertical'}, {e['song']['bpm']:g} BPM, song from {clock(max(0, e['song_at']))}, "
          f"{sum(len(c['kills']) for c in e['clips'])} kills in {len(e['clips'])} clips")
    for c in e["clips"]:
        print(f"  {at(c['in']):6.2f} s  {c['path'].name}  " + ", ".join(f"kill {clock(k['t'])} at {at(k['beat']):.2f} s (beat {k['beat']:g})" for k in c["kills"]))
    for x in warns: print("WARNING", x)
    for x in errors: print("ERROR", x)


# ---------- pictures ----------

class Look:
    """The effects. Landscape stays at one size and only far kills zoom; vertical sits over a blurred copy and zooms on kills."""
    def __init__(s, wide, fps):
        s.wide, s.fps = wide, fps
        s.W, s.H = (1920, 1080) if wide else (1080, 1920)
        s.X0, s.CW = (0, 1920) if wide else (400, 1120)    # the part of the recording that is used
        s.base = 1.04 if wide else 1.22

    def size(s, now, kills, a, b, end):
        z = 1.0 if s.wide else s.base
        for h, top in kills:
            if top <= (1 if s.wide else s.base): continue
            if s.wide:                                      # smooth in before a far kill, a short hold, back out before the cut
                tin, hold = max(.05, min(.45, h - a - .05)), min(.5 if top >= 2 else .3, (b - h) * .4)
                tout, d = max(.05, min(.4, b - h - hold - .02)), now - h
                w = ease(1 + d / tin) if d < 0 else 1 if d < hold else 1 - ease((d - hold) / tout)
                z = max(z, 1 + (top - 1) * w)
            else: z = max(z, s.base + (top - s.base) * ease((now - h + .30) / .30) * (1 - ease((now - h - .42) / .30)))
        if s.wide: return s.base * z
        # vertical fills the screen around a cut, so the blurred edges are not seen moving
        return max(z, s.base + (1.86 - s.base) * max(1 - ease((now - a - .16) / .26), ease((now - b + .24) / .16) if b < end else 0))

    def sample(s, path, src):
        """Pictures at the given times: blended in slow motion, motion-blurred when fast."""
        first = max(0, int(src[0] * s.fps) - 1); need = int(src[-1] * s.fps) + 4 - first
        gen = pictures(path, first / s.fps, need / s.fps + .2, s.fps, s.CW, 1080, f"crop={s.CW}:1080:{s.X0}:0")
        have, base, last = [], 0, None
        def get(i):
            nonlocal base, last
            i -= first
            while base + len(have) <= i:
                f = next(gen, None)
                if f is None:
                    if last is None: raise Bad(f"no pictures at {src[0]:.2f} s in {path}")
                    return last                             # past the end: hold the last picture
                have.append(f); last = f
            while base < i - 12: have.pop(0); base += 1
            return have[max(0, i - base)]
        for k, t in enumerate(src):
            step = ((src[k + 1] if k + 1 < len(src) else 2 * t - src[k - 1]) - t) * s.fps
            if step > 2:
                ids = range(int(t * s.fps), int(t * s.fps + step * 1.4) + 1)
                yield np.mean([get(i) for i in ids][:10], axis=0, dtype="f4").astype("u1")
            else:
                f = t * s.fps; i = int(f); w = f - i; a, b = get(i), get(i + 1)
                moved = np.abs(a[::24, ::24].astype("i2") - b[::24, ::24]).mean()
                if w < .06 or step > 1.05 or moved > 9: yield a if w < .5 else b      # blending a quick turn looks doubled
                else: yield np.asarray(Image.blend(Image.fromarray(a), Image.fromarray(b), w))

    def compose(s, pic, z, split):
        W, H, im = s.W, s.H, Image.fromarray(pic)
        vw, vh = W / z, min(1052, H / z)
        x, y = min(max(960 - s.X0 - vw / 2, 0), s.CW - vw), min(max(540 - vh / 2, 14), 1066 - vh)
        h = min(H, round(vh * z)); fg = im.resize((W, h), Image.BICUBIC, box=(x, y, x + vw, y + vh))
        if split >= 1:                                      # red and blue pulled apart for a moment
            o = np.asarray(fg); a = o.copy(); d = int(split); a[:, d:, 0] = o[:, :-d, 0]; a[:, :-d, 2] = o[:, d:, 2]; fg = Image.fromarray(a)
        if h >= H - 2: return fg if h == H else fg.resize((W, H))
        bg = im.resize((135, 240), Image.BILINEAR, box=(260, 14, 852, 1066)).filter(ImageFilter.GaussianBlur(7))
        bg = bg.point(lambda v: int(v * .55)).resize((W, H), Image.BICUBIC); bg.paste(fg, (0, (H - h) // 2))
        return bg

    def move(s, now, cut, nxt, hits):
        """Camera at one moment: (x, y, degrees, scale). It carries on through each cut, so a cut reads as one movement."""
        x = y = rot = 0.0; sc = 1.0
        def go(kind, p):                                    # p runs 0 -> 1 before a cut and -1 -> 0 after it
            nonlocal x, y, rot, sc
            if kind in ("left", "right"): x += (-1 if kind == "left" else 1) * .9 * s.W * p
            elif kind == "up": y -= .9 * s.H * p
            elif kind == "spin": rot += 38 * p; sc *= 1 if s.wide else 1 + .5 * abs(p)
            elif kind == "zoom": sc *= 2.4 ** p if p > 0 else 1.9 ** p
        if nxt: go(nxt[1], min(1, max(0, (now - nxt[0] + CUT_OUT) / CUT_OUT)) ** 3)
        if cut: go(cut[1], -(1 - min(1, max(0, (now - cut[0]) / CUT_IN))) ** 3)
        for i, (h, power) in enumerate(hits):               # a knock that settles; nothing moves before the kill
            d = now - h
            if 0 < d < .8:
                way, fade = 2.4 * i + h, np.exp(-d / .13) * power
                x += 46 * np.cos(way) * np.sin(2 * np.pi * 9 * d) * fade; y += 46 * np.sin(way + .6) * np.sin(2 * np.pi * 11.5 * d) * fade
                rot += 2.4 * (-1) ** i * np.sin(2 * np.pi * 7 * d) * fade
        return x, y, rot, sc

    def warp(s, im, cams):
        """The picture seen from each camera position, averaged: real motion blur. Edges are mirrored."""
        W, H = s.W, s.H
        def matrix(c, w, h, k):
            x, y, rot, sc = c; a = np.radians(rot); co, si = np.cos(a) / sc, np.sin(a) / sc; ox, oy = w / 2 + x * k, h / 2 + y * k
            return [co, si, w / 2 - co * ox - si * oy, -si, co, h / 2 + si * ox - co * oy]
        def far(c):
            m = matrix(c, W, H, 1); return np.array([[m[0] * x + m[1] * y + m[2], m[3] * x + m[4] * y + m[5]] for x in (0, W) for y in (0, H)])
        pts = [far(c) for c in cams]; path = sum(np.abs(b - a).max() for a, b in zip(pts, pts[1:]))
        k = .5 if path > 150 else 1; n = int(min(48, max(3, path * k / 5)))      # very fast frames are a blur anyway
        cams = [np.array([np.interp(i, range(len(cams)), [c[j] for c in cams]) for j in range(4)]) for i in np.linspace(0, len(cams) - 1, n)]
        w, h = round(W * k), round(H * k); src = np.asarray(im if k == 1 else im.resize((w, h), Image.BILINEAR))
        lo, hi = np.min(pts, (0, 1)) * k, np.max(pts, (0, 1)) * k
        px, py = (min(m, int(max(0, -lo[j], hi[j] - m)) + 3) for j, m in ((0, w), (1, h)))
        big = Image.fromarray(np.pad(src, ((py, py), (px, px), (0, 0)), "symmetric"))
        def one(c):
            m = matrix(c, w, h, k); m[2] += px; m[5] += py
            return np.asarray(big.transform((w, h), Image.AFFINE, m, Image.BILINEAR if n > 4 else Image.BICUBIC))
        total = np.zeros((h, w, 3), "u2")
        for a in POOL.map(one, cams): total += a
        out = Image.fromarray(((total + n // 2) // n).astype("u1"))
        return out if k == 1 else out.resize((W, H), Image.BICUBIC)


def speed_map(points, slow):
    """(montage time, clip time) anchors -> clip time for every moment. Slow on each kill, fast in between."""
    n = round((points[-1][0] - points[0][0]) * 1200); t = points[0][0] + np.arange(n + 1) / 1200; src = np.empty(n + 1)
    for (a, sa), (b, sb) in zip(points, points[1:]):
        m = (t >= a - 1e-9) & (t <= b + 1e-3); x = t[m]
        after, before, w = min(.36, (b - a) * .4), min(.14, (b - a) * .25), np.zeros(len(x))
        if a in slow: w = np.maximum(w, np.clip((a + after + .08 - x) / .12, 0, 1))
        if b in slow: w = np.maximum(w, np.clip((x - (b - before - .08)) / .12, 0, 1))
        w = w * w * (3 - 2 * w); mean = (sb - sa) / (b - a); low = min(.42, .8 * mean)
        v = low * w + (mean - low * w.mean()) / max(1e-6, (1 - w).mean()) * (1 - w)
        c = np.concatenate([[0], np.cumsum((v[1:] + v[:-1]) / 2)]); src[m] = sa + (sb - sa) * c / c[-1]
    return t, src


def lettering(text, fnt, color):
    """Text with a soft glow, on a see-through picture. Returns it and the space around the letters."""
    pad = fnt.size // 2; x0, y0, x1, y1 = fnt.getbbox(text)
    mask = Image.new("L", (int(x1 - x0) + 2 * pad, int(y1 - y0) + 2 * pad)); ImageDraw.Draw(mask).text((pad - x0, pad - y0), text, font=fnt, fill=255)
    glow = mask.filter(ImageFilter.GaussianBlur(fnt.size / 9)).point(lambda v: int(v * .75))
    im = Image.new("RGBA", mask.size, color); im.putalpha(glow)
    top = Image.new("RGBA", mask.size, "white"); top.putalpha(mask); im.alpha_composite(top)
    return im, pad


def stamp(pic, im, cx, cy, scale=1.0, alpha=1.0):
    if alpha <= .01: return
    if abs(scale - 1) > .005: im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.BILINEAR)
    mask = im.getchannel("A")
    if alpha < 1: mask = mask.point(lambda v: int(v * alpha))
    pic.paste(im.convert("RGB"), (round(cx - im.width / 2), round(cy - im.height / 2)), mask)


def fitting(text, path, size, width):
    f = font(path, size); w = f.getlength(text)
    return f if w <= width else font(path, max(12, int(size * width / w)))


def render(e, fps, write):
    look, done = Look(e["wide"], fps), 0
    W, H, beat, color = look.W, look.H, e["beat"], e.get("color", "#ff4655")
    at = lambda b: (b - e["first"]) * beat
    span = lambda a, b: np.arange(round(a * fps), round(b * fps)) / fps
    words = [(at(float(x["from"])), at(float(x["to"])), lettering(x["text"], fitting(x["text"], e["font"], int(x.get("size", 90)), W * .9), x.get("color", color))[0],
              W * float(x.get("x", .5)), H * float(x.get("y", .2))) for x in e["text"]]

    def show(pic, now, z, hits=(), cut=None, nxt=None, after=None):
        nonlocal done
        flash = split = 0
        for h, p in hits:
            d = now - h
            if d < -.004 or not p: continue
            flash += .42 * p * np.exp(-d / .05); split += 15 * p * np.exp(-d / .09)
            if not e["wide"]: z += .14 * p * np.exp(-d / .10)
        if cut: flash += (.12 if cut[1] != "none" else .3) * np.exp(-(now - cut[0]) / .05)
        a = look.compose(pic, z, split)
        cams = [look.move(now + q / 8 * .8 / fps, cut, nxt, [(h, p or .5) for h, p in hits]) for q in range(9)]
        if max(abs(c[0]) + abs(c[1]) + 15 * abs(c[2]) + 900 * abs(c[3] - 1) for c in cams) > .4: a = look.warp(a, cams)
        if flash > .02: a = Image.blend(a, Image.new("RGB", (W, H), "white"), min(.85, flash))
        if after: a = after(a, now)
        for t0, t1, im, cx, cy in words:
            if t0 <= now < t1: stamp(a, im, cx, cy, 1 + .35 * np.exp(-(now - t0) / .05), min(1, (now - t0) / .05 + .3, (t1 - now) / .12))
        if now < .5:                                        # two black bars open at the start
            a = np.array(a); bar = int(H / 2 * (1 - ease(now / .5)))
            if bar: a[:bar] = 0; a[H - bar:] = 0
        if now > e["game_end"] - .6: a = (np.asarray(a, "f4") * (1 - ease((now - e["game_end"] + .6) / .55))).astype("u1")
        write(a.tobytes()); done += 1

    cut0 = at(e["clips"][0]["in"])
    if e.get("intro"):                                      # the name lands letter by letter on the beat, over dark blurred gameplay
        i = e["intro"]; name = str(i.get("name", "")).strip(); fnt = fitting(name or "A", e["font"], int(H * (.26 if e["wide"] else .16)), W * .84)
        letters, x = [], (W - fnt.getlength(name)) / 2
        base = lettering("H", fnt, color)[0].height
        for n, ch in enumerate(name):
            if ch.strip():
                im, pad = lettering(ch, fnt, color); box = fnt.getbbox(ch); ref = fnt.getbbox("H")
                letters.append((im, x + (box[0] + box[2]) / 2, H / 2 + ((box[1] + box[3]) - (ref[1] + ref[3])) / 2, n))
            x += fnt.getlength(ch)
        gap = min(beat / 2, max(.04, (cut0 - 2 * beat) / max(1, len(name))))
        def title(a, now):
            a = a.resize((W // 8, H // 8), Image.BILINEAR).filter(ImageFilter.GaussianBlur(1.6)).resize((W, H), Image.BICUBIC).point(lambda v: int(v * .42))
            gone = ease((now - cut0 + .25) / .2)            # it snaps away just before the first clip
            for im, cx, cy, n in letters:
                d = now - beat - n * gap
                if d > 0: stamp(a, im, W / 2 + (cx - W / 2) * (1 + gone), cy, 1 + .8 * np.exp(-d / .05), min(1, d / .04) * (1 - gone))
            return a
        t = span(0, cut0)
        for k, pic in enumerate(look.sample(i["path"], i["t"] + t)): show(pic, t[k], look.base, (), None, (cut0, e["clips"][0]["cut"]), title)
        print(f"{done} frames", flush=True)

    for n, c in enumerate(e["clips"]):
        a, b = at(c["in"]), at(c["out"])
        nxt = (b, e["clips"][n + 1]["cut"]) if n + 1 < len(e["clips"]) else None
        cut = (a, c["cut"]) if n or e.get("intro") else None
        hits, far = [(at(k["beat"]), k["power"]) for k in c["kills"]], [(at(k["beat"]), k["zoom"]) for k in c["kills"]]
        tt, ss = speed_map([(a, c["kills"][0]["t"] - c["before"])] + [(at(k["beat"]), k["t"]) for k in c["kills"]] + [(b, c["kills"][-1]["t"] + c["after"])], {h for h, _ in hits})
        t = span(a, b)
        for k, pic in enumerate(look.sample(c["path"], np.interp(t, tt, ss))): show(pic, t[k], look.size(t[k], far, a, b, e["game_end"]), hits, cut, nxt)
        print(f"{done} frames: {c['path'].name}", flush=True)

    if e.get("outro"):
        lines = [str(x) for x in e["outro"].get("lines", [])]; big = H * (.11 if e["wide"] else .05)
        art = [lettering(x, fitting(x, e["font"], int(big if not n else big * .55), W * .86), color)[0] for n, x in enumerate(lines)]
        top = H / 2 - big * .5 * (len(art) - 1)
        for now in span(e["game_end"], e["total"]):
            pic, d, left = Image.new("RGB", (W, H)), now - e["game_end"], e["total"] - now
            for n, im in enumerate(art): stamp(pic, im, W / 2, top + big * 1.05 * n, 1 + .12 * np.exp(-max(0, d - .25 - .18 * n) / .08), min(1, max(0, d - .25 - .18 * n) / .2, left / .5))
            write(pic.tobytes()); done += 1
    print(f"{done} frames in all", flush=True)


def hear_shot(path, t):
    """When the shot of a kill at t is really heard: recorders often have the sound a tenth of a second behind the picture."""
    a = max(0, t - .15); x = sound(path, a, .5, ch=1)[:, 0]; hop = SR // 200
    v = 20 * np.log10(np.sqrt((x[:len(x) // hop * hop].reshape(-1, hop) ** 2).mean(1)) + 1e-4)
    rise = [(v[i:i + 6].mean() - v[i - 6:i].mean(), i) for i in range(6, len(v) - 6)]
    best, i = max(rise, default=(0, 0))
    return a + i / 200 - .01 if best > 6 else max(0, t - .03)


def mix(e, out):
    """Song + kill sounds -> one wav. The song dips for a moment on each kill."""
    n = round(e["total"] * SR); wait = max(0, -e["song_at"])
    s = sound(e["song"]["file"], max(0, e["song_at"]), e["total"] - wait); s[:2400] *= np.linspace(0, 1, 2400)[:len(s), None]
    song = np.zeros((n, 2), "f4"); i = round(wait * SR); s = s[:n - i]; song[i:i + len(s)] = s
    fx, dip, t = np.zeros((n, 2), "f4"), np.zeros(n, "f4"), np.arange(n) / SR
    for c in e["clips"]:
        for k in c["kills"]:
            if not k["sound"]: continue
            q, when = k["sound"], (k["beat"] - e["first"]) * e["beat"]
            if "shot" in q: q["at"] = hear_shot(q["path"], q["shot"])
            a = sound(q["path"], q["at"], q["len"])
            loud = np.sqrt((a[:int(.3 * SR)] ** 2).mean()) if len(a) else 0
            if loud < 1e-4: print(f"WARNING no sound at {q['at']:.2f} s in {q['path'].name}"); continue
            a *= db(KILL_DB + q["db"]) / loud
            f = min(len(a), int(min(.25, q["len"] * .45) * SR)); a[-f:] *= np.linspace(1, 0, f)[:, None]; a[:96] *= np.linspace(0, 1, 96)[:, None]
            i = round(when * SR); a = a[:n - i]; fx[i:i + len(a)] += a; d = t - when
            dip = np.maximum(dip, np.where(d < 0, np.clip(1 + d / .012, 0, 1), np.exp(-np.maximum(d, 0) / (.7 if q["len"] > 2 else .35))))
    whole = song * (db(SONG_DB) * db(DIP_DB * dip))[:, None] + fx; fade = max(.8, e["total"] - e["game_end"] + .3)
    subprocess.run([FF, "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-", "-af",
                    f"alimiter=limit=0.80:level=false:latency=true,afade=t=out:st={e['total'] - fade}:d={fade}", "-c:a", "pcm_s16le", str(out)],
                   input=whole.astype("f4").tobytes(), check=True)


def cmd_render(a):
    e, errors, warns = load_edit(a.edit); report(e, errors, warns)
    if errors: raise Bad("fix the errors above first")
    look, fps = Look(e["wide"], 60), 30 if a.preview else 60
    out = e["out"].with_name(e["out"].stem + "-preview.mp4") if a.preview else e["out"]
    out.parent.mkdir(parents=True, exist_ok=True)
    wav, part = out.with_name(out.stem + ".part.wav"), out.with_name(out.stem + ".part.mp4")
    small = f",scale={look.W // 2}:{look.H // 2}" if a.preview else ""
    cmd = [FF, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{look.W}x{look.H}", "-r", str(fps), "-i", "-", "-i", str(wav),
           "-vf", f"scale=out_color_matrix=bt709:out_range=tv,format=yuv444p,eq=contrast=1.06:saturation=1.16{small},format=yuv420p",
           "-map", "0:v", "-map", "1:a", "-t", f"{e['total']:.4f}", "-c:v", "libx264", "-preset", "veryfast" if a.preview else "medium", "-crf", "23" if a.preview else "18",
           "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", str(part)]
    enc = None
    try:
        mix(e, wav)
        enc = subprocess.Popen(cmd, stdin=subprocess.PIPE); render(e, fps, enc.stdin.write); enc.stdin.close()
        if enc.wait(): raise Bad("ffmpeg could not write the video")
        part.replace(out)                                   # an earlier version is only replaced by a finished one
    finally:
        if enc and enc.poll() is None: enc.kill(); enc.wait()
        for p in (wav, part): p.unlink(missing_ok=True)
    print(f"-> {out}")


def cmd_check(a):
    e, errors, warns = load_edit(a.edit); report(e, errors, warns)
    if errors: raise Bad("the edit has errors")
    print("OK")


def cmd_setup(a):
    print(f"Python {sys.version.split()[0]}, numpy {np.__version__}, Pillow {PIL_VERSION}")
    for name, exe in (("ffmpeg", FF), ("ffprobe", FP)):
        try: print(subprocess.run([exe, "-version"], capture_output=True, text=True).stdout.splitlines()[0])
        except (OSError, IndexError):
            raise Bad(f"{name} not found. Install FFmpeg (Windows: winget install Gyan.FFmpeg, Mac: brew install ffmpeg, Linux: your package manager), "
                      "then open a new terminal. Or set the FFMPEG and FFPROBE environment variables to the two programs.")
    if "libx264" not in subprocess.run([FF, "-hide_banner", "-encoders"], capture_output=True, text=True).stdout: raise Bad("this FFmpeg has no libx264")
    print(f"Title font: {' '.join(font(None, 20).getname())}\nOK")


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup").set_defaults(run=cmd_setup)
    p = sub.add_parser("kills"); p.add_argument("paths", nargs="+"); p.add_argument("--out", default="kills.json"); p.add_argument("--fresh", action="store_true"); p.set_defaults(run=cmd_kills)
    p = sub.add_parser("sheet"); p.add_argument("video"); p.add_argument("start"); p.add_argument("end"); p.add_argument("--step", type=float, default=.1)
    p.add_argument("--view", choices=("full", "center", "feed"), default="full"); p.add_argument("--out", default="sheet.png"); p.set_defaults(run=cmd_sheet)
    p = sub.add_parser("beats"); p.add_argument("song"); p.set_defaults(run=lambda a: print(json.dumps(find_beats(a.song), indent=1)))
    p = sub.add_parser("check"); p.add_argument("edit"); p.set_defaults(run=cmd_check)
    p = sub.add_parser("render"); p.add_argument("edit"); p.add_argument("--preview", action="store_true"); p.set_defaults(run=cmd_render)
    a = ap.parse_args()
    try: a.run(a)
    except Bad as x: sys.exit(f"ERROR {x}")
    except (OSError, subprocess.CalledProcessError) as x: sys.exit(f"ERROR {x} {(getattr(x, 'stderr', b'') or b'').decode('utf-8', 'replace')[:300]}")


if __name__ == "__main__":
    main()
