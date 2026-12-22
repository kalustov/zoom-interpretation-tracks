"""
Zoom interpretation tracks: detect languages, rename, build a multi-language MKV.

Usage (from the folder with the recording, venv activated):
    python zoom_tracks.py detect            # inventory + language detection (no changes)
    python zoom_tracks.py rename            # rename interpretation files to interp_<lang>.m4a
    python zoom_tracks.py build             # build MKV, original audio fills interpreter pauses
    python zoom_tracks.py build --plain     # build MKV without filling pauses (pure copy, fast)

Requires ffmpeg and ffprobe in PATH.
"""
import argparse
import json
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

SR = 16000
ISO3 = {"en": "eng", "zh": "zho", "ar": "ara", "es": "spa", "pt": "por", "fr": "fra",
        "ru": "rus", "de": "deu", "it": "ita", "ja": "jpn", "ko": "kor", "tr": "tur",
        "uk": "ukr", "hi": "hin", "id": "ind", "sw": "swa", "nl": "nld", "pl": "pol"}
NATIVE = {"en": "English", "zh": "中文", "ar": "العربية", "es": "Español", "pt": "Português",
          "fr": "Français", "ru": "Русский", "de": "Deutsch", "it": "Italiano", "ja": "日本語",
          "ko": "한국어", "tr": "Türkçe", "uk": "Українська", "hi": "हिन्दी",
          "id": "Bahasa Indonesia", "sw": "Kiswahili", "nl": "Nederlands", "pl": "Polski"}


def duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True)
    return float(json.loads(out.stdout)["format"]["duration"])


def load_chunk(path: Path, start: float, length: float) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(start), "-t", str(length),
                          "-i", str(path), "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0


def find_files(folder: Path):
    videos = [p for p in folder.glob("*.mp4")]
    if len(videos) != 1:
        sys.exit(f"Expected exactly one .mp4 in {folder}, found: {[v.name for v in videos]}")
    interp = sorted(p for p in folder.glob("*.m4a")
                    if "interpret" in p.name.lower() or p.name.lower().startswith("interp_"))
    others = sorted(p for p in folder.glob("*.m4a") if p not in interp)
    return videos[0], interp, others


def detect(folder: Path, model_size: str, n_chunks: int):
    from faster_whisper import WhisperModel

    video, interp, others = find_files(folder)
    print("\nInventory:")
    for p in [video, *others, *interp]:
        print(f"  {p.name:<65} {duration(p):10.1f} s  {p.stat().st_size / 1e6:8.1f} MB")

    print(f"\nLoading Whisper model '{model_size}' (first run downloads it)...")
    model = WhisperModel(model_size, device="cpu", compute_type="int8")

    results = {}
    tracks = [("ORIGINAL (video)", video)] + [(p.name, p) for p in interp]
    for label, path in tracks:
        dur = duration(path)
        votes, probs = Counter(), defaultdict(list)
        for k in range(n_chunks):
            start = dur * (k + 0.5) / n_chunks
            audio = load_chunk(path, start, 30)
            if audio.size == 0 or np.sqrt(np.mean(audio ** 2)) < 0.003:
                continue  # silence
            _, info = model.transcribe(audio, beam_size=1)
            votes[info.language] += 1
            probs[info.language].append(info.language_probability)
        if not votes:
            print(f"  {label}: no speech found")
            continue
        lang, n = votes.most_common(1)[0]
        detail = ", ".join(f"{l}:{c}" for l, c in votes.most_common())
        print(f"  {label:<65} -> {lang} ({NATIVE.get(lang, lang)})  "
              f"votes {n}/{sum(votes.values())}  [{detail}]  "
              f"avg prob {np.mean(probs[lang]):.2f}")
        if path != video:
            results[path.name] = lang

    langs = list(results.values())
    dupes = [l for l, c in Counter(langs).items() if c > 1]
    if dupes:
        print(f"\nWARNING: same language detected for several tracks: {dupes}. Check by ear.")
    (folder / "languages.json").write_text(json.dumps(results, indent=2, ensure_ascii=False),
                                           encoding="utf-8")
    print("\nSaved to languages.json. Edit it if something is wrong, then run: rename")


def rename(folder: Path):
    mapping = json.loads((folder / "languages.json").read_text(encoding="utf-8"))
    targets = {old: f"interp_{lang}.m4a" for old, lang in mapping.items()}
    if len(set(targets.values())) != len(targets):
        sys.exit("Two tracks would get the same name. Fix languages.json first.")
    new_map = {}
    for old, new in targets.items():
        src, dst = folder / old, folder / new
        if old != new:
            if dst.exists():
                sys.exit(f"{new} already exists, stopping.")
            src.rename(dst)
            print(f"  {old}  ->  {new}")
        new_map[new] = mapping[old]
    (folder / "languages.json").write_text(json.dumps(new_map, indent=2, ensure_ascii=False),
                                           encoding="utf-8")


def build(folder: Path, plain: bool, out_name: str, threshold: float, release: int):
    video, _, _ = find_files(folder)
    mapping = json.loads((folder / "languages.json").read_text(encoding="utf-8"))
    items = sorted(mapping.items(), key=lambda kv: kv[0])
    cmd = ["ffmpeg", "-y", "-i", str(video)]
    for name, _ in items:
        cmd += ["-i", str(folder / name)]
    n = len(items)

    if plain:
        cmd += ["-map", "0:v", "-map", "0:a"] + sum((["-map", f"{i}:a"] for i in range(1, n + 1)), [])
        cmd += ["-c", "copy"]
    else:
        parts = [f"[0:a]asplit={n + 1}[orig]" + "".join(f"[o{i}]" for i in range(1, n + 1))]
        for i in range(1, n + 1):
            parts.append(f"[{i}:a]asplit=2[t{i}][s{i}];"
                         f"[o{i}][s{i}]sidechaincompress=threshold={threshold}:ratio=20:"
                         f"attack=10:release={release}[d{i}];"
                         f"[t{i}][d{i}]amix=inputs=2:normalize=0[m{i}]")
        cmd += ["-filter_complex", ";".join(parts), "-map", "0:v", "-map", "[orig]"]
        cmd += sum((["-map", f"[m{i}]"] for i in range(1, n + 1)), [])
        cmd += ["-c:v", "copy", "-c:a", "aac", "-b:a", "128k"]

    cmd += ["-metadata:s:a:0", "title=Original", "-disposition:a:0", "default"]
    for i, (_, lang) in enumerate(items, start=1):
        cmd += [f"-metadata:s:a:{i}", f"language={ISO3.get(lang, lang)}",
                f"-metadata:s:a:{i}", f"title={NATIVE.get(lang, lang)}",
                f"-disposition:a:{i}", "0"]
    cmd.append(str(folder / out_name))
    print("Running ffmpeg...")
    subprocess.run(cmd, check=True)
    print(f"Done: {out_name}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["detect", "rename", "build"])
    ap.add_argument("--folder", default=".", type=Path)
    ap.add_argument("--model", default="small", help="tiny/base/small/medium (default small)")
    ap.add_argument("--chunks", type=int, default=8, help="30-s samples per track (default 8)")
    ap.add_argument("--plain", action="store_true", help="build without filling pauses")
    ap.add_argument("--out", default="meeting_multilang.mkv")
    ap.add_argument("--threshold", type=float, default=0.02)
    ap.add_argument("--release", type=int, default=1500)
    a = ap.parse_args()
    folder = a.folder.resolve()
    if a.action == "detect":
        detect(folder, a.model, a.chunks)
    elif a.action == "rename":
        rename(folder)
    else:
        build(folder, a.plain, a.out, a.threshold, a.release)


if __name__ == "__main__":
    main()
