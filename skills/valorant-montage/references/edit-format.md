# montage.json

Paths can be absolute, or relative to the folder `montage.json` is in. On Windows write them with `/`.
Times are seconds (`130.63`) or text (`"2:10.63"`).
**Beats count from the drop**: 0 is the drop, -4 is four beats before it, and halves are fine.

```json
{
  "song": { "file": "song.mp3", "bpm": 123, "drop": 55.0 },
  "format": "landscape",
  "output": "montage-v1.mp4",
  "color": "#ff4655",
  "intro": { "name": "PLAYER ONE", "file": "D:/Clips/ace.mp4", "t": "1:02", "beats": 10 },
  "clips": [
    { "file": "D:/Clips/ace.mp4", "in": -1,
      "kills": [ { "t": "1:15.20", "beat": 0, "power": 1 }, { "t": "1:17.05", "beat": 3 } ] },
    { "file": "D:/Clips/op.mp4", "in": 5, "cut": "spin",
      "kills": [ { "t": "2:10.63", "beat": 7, "power": 1, "zoom": 1.85 } ] }
  ],
  "end": 11,
  "text": [ { "text": "1 BULLET LEFT", "from": 5, "to": 7 } ],
  "outro": { "lines": ["PLAYER ONE", "youtube.com/@playerone"], "seconds": 4 }
}
```

## Top level

| Key | Needed | Meaning |
|---|---|---|
| `song` | yes | `file`, `bpm`, and `drop`: the second in the song that is beat 0 |
| `clips` | yes | The clips in order, see below |
| `end` | yes | The beat where the gameplay ends. It fades to black there. |
| `format` | | `landscape` (1920x1080, default) or `vertical` (1080x1920) |
| `output` | | File name, default `montage.mp4`. An earlier file with the same name is replaced. |
| `color` | | Glow colour of all words, default `#ff4655` |
| `font` | | A `.ttf` or `.otf` file. Default: Impact or another heavy font on the computer. |
| `intro` | | The name lands letter by letter on the beat over dark, blurred gameplay. `name`; `file` and `t` (the gameplay behind it); `beats` (its length, default 8). It ends where the first clip starts. |
| `text` | | Words on screen: `text`, `from`, `to` (beats). Optional: `size` (90), `x` and `y` (0 to 1, default .5 and .2), `color`. Keep them off the crosshair (.5, .5). |
| `outro` | | `lines` on black while the song fades, for `seconds` (default 4). The first line is the biggest. |

Without an intro, the video starts with the first clip.

## A clip

| Key | Needed | Meaning |
|---|---|---|
| `file` | yes | The recording. The same file can be used in several clips. |
| `in` | yes | The beat it cuts in. It stays until the next clip's `in`, or `end`. |
| `kills` | yes | At least one, in order |
| `cut` | | How it comes in: `right`, `left`, `up`, `spin`, `zoom` (best in vertical) or `none`. Default: they take turns. |
| `before` | | Seconds of the recording shown before the first kill. Default: the time there is, at normal speed. |
| `after` | | Seconds of the recording shown after the last kill. Default: 85% of the time there is. |

Between kills the recording speeds up or slows down by itself, so that each kill lands on its beat in slow motion.

## A kill

| Key | Needed | Meaning |
|---|---|---|
| `t` | yes | The second in the recording where the hit lands |
| `beat` | yes | The beat it lands on |
| `power` | | Strength of the flash and shake, default .9. Use 1 for big ones. 0 is for a moment that isn't a kill, such as a defuse: no flash and no sound. |
| `zoom` | | Landscape: only for far kills, 1.6 to 2.0. Vertical: 1.84 by default, which fills the screen. |
| `sound` | | `"game"` (default: the shot from the recording), `"none"`, or `{ "file": "ace.wav", "at": 0, "len": 1.3, "db": 0 }` |
| `sound_db` | | With `"game"`: louder (3) or quieter (-3) |
