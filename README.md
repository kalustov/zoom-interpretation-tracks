# zoom-interpretation-tracks

Turn a Zoom cloud recording with simultaneous interpretation into **one video file with a selectable audio track per language**.

Zoom saves the video and each interpretation channel as separate files, and the interpretation files don't say which language they contain. This tool:

1. **detects** the language of every interpretation track (using [faster-whisper](https://github.com/SYSTRAN/faster-whisper)),
2. **renames** the files to `interp_<lang>.m4a`,
3. **builds** an MKV with the original video, the original audio and every interpretation as separate, labelled audio tracks. By default the original audio fills the pauses in each interpretation track (ducked while the interpreter speaks).

Players such as VLC, mpv or MPC-HC let you switch the language via *Audio → Audio Track*.

## Requirements

- Python 3.9+
- [ffmpeg](https://ffmpeg.org/) (with `ffprobe`) in `PATH`
- About 0.5 GB of disk space for the Whisper `small` model (downloaded on first run)

Install ffmpeg:

| OS | Command |
|---|---|
| Windows | `winget install Gyan.FFmpeg` (open a new terminal afterwards) |
| Fedora | `sudo dnf install ffmpeg` (from RPM Fusion) |
| Ubuntu / Debian | `sudo apt install ffmpeg` |
| macOS | `brew install ffmpeg` |

## Installation

```bash
git clone https://github.com/kalustov/zoom-interpretation-tracks.git
cd zoom-interpretation-tracks
python -m venv .venv
```

Activate the virtual environment:

- Windows (PowerShell): `.venv\Scripts\Activate.ps1`
- Linux / macOS: `source .venv/bin/activate`

Then install the dependencies:

```bash
pip install -r requirements.txt
```

## Preparing the files

1. In the Zoom web portal open the recording and download:
   - the video (**Shared screen with speaker view**, `.mp4`),
   - every **Audio only – Interpretation** file (`.m4a`).
2. If the recording was **trimmed** in Zoom, restore the original first (open the recording → *Restore* below the player). A trimmed video is shorter than the interpretation files and will be out of sync.
3. Put the files into one folder: the repository folder or any other folder (see [Working folder](#working-folder)). There must be **exactly one `.mp4`** in the folder. Interpretation files are recognised by `interpret` in their name.

Media files and `languages.json` are listed in `.gitignore`, so they are never committed.

## Usage

```bash
python zoom_tracks.py detect    # inventory + language detection, changes nothing
python zoom_tracks.py rename    # rename interpretation files to interp_<lang>.m4a
python zoom_tracks.py build     # build meeting_multilang.mkv
```

### Working folder

All commands accept `--folder PATH`: the folder that holds the source files (the `.mp4` and the interpretation `.m4a` files). `languages.json` and the output MKV are written to the same folder. Without `--folder`, the current folder is used.

```bash
python zoom_tracks.py detect --folder D:\Zoom\2026-12-10
python zoom_tracks.py rename --folder D:\Zoom\2026-12-10
python zoom_tracks.py build  --folder D:\Zoom\2026-12-10
```

This way the recordings can stay outside the repository, one folder per meeting.

### `detect`

Prints every file with its duration and size, then takes 8 samples of 30 s from each track and detects their language. Example output:

```
interpret_separate3.m4a  -> es (Español)  votes 7/8  [es:7, en:1]  avg prob 0.97
```

A single vote for another language is normal: when the interpreter is silent, the floor audio may leak into the channel. If two tracks get the same language, the script warns you.

The result is saved to `languages.json`. **Check it and correct it by hand if needed** before renaming.

Options: `--model medium` (more accurate, slower), `--chunks 12` (more samples).

### `rename`

Renames files according to `languages.json` and updates the file. Stops without changing anything if two files would get the same name or a target name already exists.

### `build`

- Copies the video without re-encoding.
- Track 1: **Original**, default track.
- One track per language, labelled with the ISO 639-2 code and the native language name (中文, العربية, Español, …).
- Mixes the original under each interpretation and turns it down while the interpreter speaks ("ducking"). Audio is re-encoded to AAC 128 kbit/s, so this takes a few minutes for a 2-hour meeting.

Options:

| Option | Default | Meaning |
|---|---|---|
| `--plain` | off | No mixing; copy all tracks as they are (seconds, no re-encoding) |
| `--out NAME` | `meeting_multilang.mkv` | Output file name inside the working folder (overwritten if it exists) |
| `--threshold X` | `0.02` | Lower → original is ducked at quieter interpreter speech |
| `--release MS` | `1500` | How long the interpreter must be silent before the original comes back |

Tip: test the ducking settings on a short piece before the full run. Cut a few minutes from the finished file, e.g. `ffmpeg -ss 00:40:00 -t 300 -i meeting_multilang.mkv -map 0 -c copy test.mkv`.

## Trimming the result without re-encoding

```bash
ffmpeg -ss 00:12:30 -to 02:05:00 -i meeting_multilang.mkv -map 0 -c copy -avoid_negative_ts make_zero meeting_final.mkv
```

The cut lands on the nearest keyframe, so it can be off by a second or two. `-map 0` keeps all audio tracks.

## Notes

- Web players and most video platforms (including YouTube) only play the first audio track. For uploads, make one file per language.
- Interpreters naturally lag the speaker by 2–5 seconds. That is not a sync problem.
- All interpretation files of one Zoom recording have the same length as the untrimmed video. Compare durations in the `detect` output to spot a trimmed video.

## License

[MIT](LICENSE)
