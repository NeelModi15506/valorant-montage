# Valorant Montage for Claude

Give Claude your Valorant recordings and a song. It finds your kills, puts them on the beat, and makes the montage.

- **Finds your kills** by reading the kill feed in your recordings
- **Finds the tempo and the drop** in your song
- **Every kill lands on a beat**, with slow motion, a flash, camera shake and the real gun sound from your recording
- **Motion-blurred cuts**, and a smooth zoom on far kills
- **Intro with your name** and an outro with your links
- **YouTube (1920x1080) or Shorts, Reels and TikTok (1080x1920)**, at 60 fps

Everything is edited on your own computer, and your recordings are never changed. Claude does look at still pictures from
your clips to check its work, and those go to Anthropic like anything else you show Claude.

## What you need

- [Claude Code](https://claude.com/claude-code), in the terminal or the Code tab of the desktop app
- [Git](https://git-scm.com/downloads), for the two install commands below. Windows: `winget install Git.Git`, then open a new terminal. Not needed if you install by hand.
- Python 3.10 or newer, with two packages: `python -m pip install numpy pillow`
- FFmpeg. Windows: `winget install Gyan.FFmpeg`. Mac: `brew install ffmpeg`. Linux: use your package manager.
- Recordings with the normal Valorant HUD, and a song file you are allowed to use

Built and tested on Windows. Mac and Linux should work, but haven't been tested.

## Install

In Claude Code in a terminal:

```
/plugin marketplace add NeelModi15506/valorant-montage
/plugin install valorant-montage@valorant-montage
```

Or by hand: download this repository (green **Code** button, then **Download ZIP**) and copy the folder
`skills/valorant-montage` into `.claude/skills/` in your user folder. Then start a new session.

## Use

Just ask:

> Make me a Valorant montage. My clips are in D:\Clips and the song is D:\Music\song.mp3. My name is PLAYER ONE.

Claude shows you a shortlist of kills, makes a quick preview, and changes it until you like it:

> The second kill is hard to see. Make the last one land on the drop.

## Good to know

- **Music:** a copyrighted song can get your video claimed, muted or blocked. No music is included here.
- **Voice chat:** kill sounds come from your recording, so talking over a kill can be heard. Ask Claude to turn it off.
- **No kills found?** The scan needs the kill feed at the top right in its normal colours. You can always give Claude the times.
- **Rendering** takes about 5 minutes or more for each minute of video. Previews are faster.

## Without Claude

The script also works by itself. See [the edit format](skills/valorant-montage/references/edit-format.md).

```
python skills/valorant-montage/scripts/montage.py --help
```

## Credits

Thank you to the people behind these projects.

**This tool runs on:**

- [FFmpeg](https://github.com/FFmpeg/FFmpeg): reads your recordings, and writes the video and sound
- [NumPy](https://github.com/numpy/numpy): finds the kills and the beats, and mixes the sound
- [Pillow](https://github.com/python-pillow/Pillow): draws the zooms, motion blur, flashes and words

**Used in the project this tool grew out of** (not needed to use it):

- [HyperFrames](https://github.com/heygen-com/hyperframes) by HeyGen and [GSAP](https://github.com/greensock/GSAP): the animated intro, words and outro of the original montages
- [graphify](https://github.com/Graphify-Labs/graphify): mapped the original code
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper): captions in the Shorts maker it started from

Made by GamingGod with [Claude Code](https://claude.com/claude-code). None of these projects' code is copied into this
repository, and they don't endorse it. Each has its own licence.

## Licence

MIT, see [LICENSE](LICENSE). This is a fan-made tool. It isn't made or endorsed by Riot Games or Anthropic. Valorant is a trademark of Riot Games.
