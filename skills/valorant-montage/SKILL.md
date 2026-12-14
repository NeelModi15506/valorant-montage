---
name: valorant-montage
description: Make a beat-synced Valorant montage (or kill edit, frag movie, highlight edit) from the user's own gameplay recordings and a song. Finds their kills from the kill feed, finds the song's tempo and drop, puts every kill on a beat with slow motion, flashes, camera shake and whip cuts, and renders landscape or vertical video. Use when someone wants a Valorant montage or edit made, wants kills found in Valorant recordings, or wants to change a montage made with this skill.
---

# Valorant montage

You are the editor. The user brings recordings and a song; you find the kills, plan the edit, render it and improve it
with them. `scripts/montage.py` in this skill's folder does the work, and the whole edit is one file you write:
`montage.json`. Read [references/edit-format.md](references/edit-format.md) before writing it.

## Rules

- **Recordings are read-only.** Never move, rename, trim in place or delete them. Put everything you make in one new
  project folder, and ask where if it isn't obvious. Not in this skill's folder: updates replace it.
- **Every kill is seen.** The point of a montage is the kills, not swipes and the moments after them.
- **Look before you say it works.** Check kills and finished videos with `sheet` pictures. Never guess what is in a clip.
- **The user supplies the song**, as a file. Say once that a copyrighted song can get the video claimed, muted or
  blocked, and that it is their choice. Don't download songs or other people's videos for them.

## Steps

Run commands from the project folder, with `python` (or `uv run`, which installs the packages by itself).

### 1. Set up
`python <skill>/scripts/montage.py setup`. If something is missing, tell the user what and ask before installing it:
Python 3.10+, `python -m pip install numpy pillow`, and FFmpeg.

### 2. Ask, in one message, only what you don't know
- The folder or files with their recordings, and the song file.
- Any clips they definitely want, with rough times, and which kill is the best one.
- YouTube (landscape) or Shorts, Reels and TikTok (vertical), and roughly how long. 25 to 60 s is usual.
- The name for the intro, and the links for the end. Both are optional.

### 3. Find the kills
`montage.py kills "<folder>"` writes `kills.json`. It takes roughly 10 s for a 3 minute recording, and can be stopped
and run again. For a big folder, run it in the background.
- It reads the kill feed (teal bar, yellow portrait), so it needs the normal HUD. If it finds nothing, look at the feed
  with `sheet --view feed`. With the HUD off, unusual colours or a cropped recording, ask the user for times instead.
- Good picks: several kills within about 10 s, aces, clutches, no-scopes, flicks, one-taps and a mix of weapons and
  skins. Skip kills hidden by smoke or walls.
- Offer a shortlist (file, time, what happens) and let the user choose, unless they told you to pick.

### 4. Check each kill you use
`montage.py sheet "<video>" 130.4 130.9 --step 0.05 --view center --out k1.png`, then look at the picture.
`t` is the frame where the hit lands: the hit spark or the head snapping back, not the kill feed bar. The scan is
usually within 0.1 s, and a montage that is 0.1 s off feels off. Also note:
- **Far or small enemy?** Give that kill a `zoom` of 1.6 to 2.0. In landscape, only far kills zoom. Everything else stays
  at one size with camera shake.
- **Hidden, or a messy kill?** Swap it for another one.

### 5. Find the beats
`montage.py beats "<song>"` gives the tempo and the strongest drops. Pick the drop together with the user: they know the
song, and you can't hear it. If kills look right but feel off the beat, `bpm` may be half or double the real one, or
`drop` may be a beat off. Ask the user where the drop is (a time like 0:55) and take the nearest beat:
`first_beat + n * beat_seconds`.

### 6. Write montage.json
- **Beat 0 is the drop.** Put a strong kill exactly there, and build up to it with smaller ones or the intro.
- One kill every 2 to 4 beats at first, closer together as it builds. Use whole beats, or half beats for quick doubles.
- Cut in about 1 beat before a kill (1.5 to 2 for a scoped or far one) and leave at least 1 beat after it.
- Kills far apart in one recording: use the recording again as a new clip, instead of one long fast-forward.
- Vary the weapon, map and cut direction. End on the best kill, with 3 or more beats after it, ideally where the song stops.
- Words on screen only at main moments, such as "1 BULLET LEFT". Too many of them cover the gameplay.
- `"sound": "game"` plays the shot from the recording. It also brings in voice chat at that moment, so warn the user if
  people talk over it, or use `"none"` or their own sound file.

Then run `montage.py check montage.json`, and fix every ERROR. Deal with each WARNING or tell the user about it.

### 7. Preview, look, fix
`montage.py render montage.json --preview` is quick and half size. Then make a sheet of the preview around every kill
time that `check` printed. The hit should land on that time, be in view, and not be under a cut or words. Fix, then show
the user the preview and ask what to change.

### 8. Render
`montage.py render montage.json`. A minute of video takes about 5 minutes or more, so run it in the background. Look at
a sheet of the result, then give them the file, its length and the list of kills.
For a new version, change `output` (v2, v3) so that earlier versions are kept.

## When they give feedback

| They say | Change |
|---|---|
| "Off beat" everywhere | `drop`, by 0.02 to 0.05 s at a time, or a wrong `bpm` |
| "Off beat" on one kill | that kill's `t`: check it frame by frame |
| "Can't see the kill" | more `zoom`, more beats after it, or another kill |
| "Too much shaking or flashing" | lower `power` (0.4 is gentle) |
| "Boring" | kills closer together, fewer beats before each, stronger last kill |
| "Kill sounds too loud" or "too quiet" | `sound_db` on the kill, or `db` in its own sound |
