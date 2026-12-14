# Valorant Montage for Claude

Give Claude your Valorant recordings and a song. It finds your kills, puts them on the beat, and makes the montage.

[![Five seconds of a Valorant montage: four kills with fast cuts between them (click to watch it all on YouTube)](assets/demo.gif)](https://www.youtube.com/watch?v=jUUTQexMfmY)

**▶ [Watch the full montage with sound on YouTube](https://www.youtube.com/watch?v=jUUTQexMfmY).** It was made with the first version of this
tool. Its freeze-and-rewind intro, lyrics and logo outro were custom extras that aren't included here.

- **Finds your kills** by reading the kill feed in your recordings
- **Finds the tempo and the drop** in your song
- **Every kill lands on a beat**, with slow motion, a flash, camera shake and the real gun sound from your recording
- **Motion-blurred cuts**, and a smooth zoom on far kills
- **Intro with your name** and an outro with your links
- **YouTube (1920x1080) or Shorts, Reels and TikTok (1080x1920)**, at 60 fps

Everything is edited on your own computer, and your recordings are never changed. Claude does look at still pictures from
your clips to check its work, and those go to Anthropic like anything else you show Claude.

## What you need

- **Claude Code**, which comes with a paid Claude plan. Use the **Code** tab in the [Claude desktop app](https://claude.com/download), or
  [Claude Code in a terminal](https://claude.com/claude-code). The normal Claude chat, website and phone app can't do this, because
  the video is made on your computer.
- **Your Valorant recordings**, with the normal game HUD showing
- **A song file** (such as an mp3) that you are allowed to use
- **Python and FFmpeg**, two free programs. Claude checks for them and can help you install them, so you can skip this for now.

Built and tested on Windows. Mac and Linux should work, but haven't been tested.

## Install

### Desktop app (easiest)

1. On this page, click the green **Code** button, then **Download ZIP**, and unzip it.
2. Open the unzipped folder, then open `skills`. Inside is a folder called `valorant-montage`.
3. Copy that folder into the `.claude\skills` folder in your user folder. Make the `skills` folder if it isn't there.
   - Windows: `C:\Users\YOUR-NAME\.claude\skills\valorant-montage`
   - Mac: `/Users/YOUR-NAME/.claude/skills/valorant-montage` (press Cmd+Shift+. to see hidden folders)
4. Start a new session in the **Code** tab.

You did it right if `SKILL.md` is directly inside that `valorant-montage` folder.

### Terminal

You need [Git](https://git-scm.com/downloads). Start Claude Code, and enter these one at a time:

```
/plugin marketplace add NeelModi15506/valorant-montage
/plugin install valorant-montage@valorant-montage
```

### Python and FFmpeg, if you'd rather install them yourself

- Python 3.10 or newer from [python.org](https://www.python.org/downloads/). On Windows, tick **Add python.exe to PATH**.
  Then run `python -m pip install numpy pillow`.
- FFmpeg. Windows: `winget install Gyan.FFmpeg`. Mac: `brew install ffmpeg`. Linux: use your package manager.

## Use

Tell Claude where your clips and song are, and the name you want in the intro:

> Make me a Valorant montage. My clips are in D:\Clips and the song is D:\Music\song.mp3. My name is PLAYER ONE.

Claude may ask a few questions and ask permission to run things. Then it shows you a shortlist of kills and makes a quick
preview. Tell it what to change in normal words:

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
