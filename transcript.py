"""Turns a video's captions into a transcript file, without downloading the video."""
import json
import os
import re
from html import unescape

from yt_dlp.utils import sanitize_filename

FORMATS = ("TXT", "TIMED", "SRT")
NO_CAPTIONS = "This video has no captions, so there is no transcript to save."
_SOURCE_TYPES = ("json3", "vtt", "srt")
_TIME = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{3})")


class NoCaptions(RuntimeError):
    pass


def _tracks(info):
    """The captions that can be read, as ({language: track} by a person, {language: track} automatic)."""
    def usable(tracks):
        found = {}
        for language, formats in (tracks or {}).items():
            by_type = {f.get("ext"): f for f in formats or [] if f.get("url")}
            best = next((by_type[t] for t in _SOURCE_TYPES if t in by_type), None)
            if best and language != "live_chat":
                found[language] = best
        return found

    return usable(info.get("subtitles")), usable(info.get("automatic_captions"))


def languages(info):
    """
    Every language a transcript can be saved in, the likeliest first: written by a person, then
    the automatic captions of what is spoken, then the site's own translations of those.
    """
    manual, auto = _tracks(info)
    originals = {name[:-5] for name in auto if name.endswith("-orig")}
    listed = [{"code": code, "name": track.get("name") or code, "note": ""} for code, track in manual.items()]
    listed += [{"code": code, "name": (track.get("name") or code).replace(" (Original)", ""), "note": "automatic"}
               for code, track in auto.items() if code.endswith("-orig")]
    listed += sorted(({"code": code, "name": track.get("name") or code, "note": "auto translated"}
                      for code, track in auto.items()
                      if not code.endswith("-orig") and code not in originals and code not in manual),
                     key=lambda item: item["name"])
    return listed


def pick_track(info, language=None):
    """
    Returns (language, track). With no language asked for, it is the captions closest to what is
    spoken: written by a person before automatic, and the video's own language before a translation.
    """
    manual, auto = _tracks(info)
    if language:
        for tracks, name in ((manual, language), (auto, language), (auto, f"{language}-orig")):
            if name in tracks:
                return name, tracks[name]
        raise NoCaptions("This video has no captions in that language. Choose another one.")

    spoken = str(info.get("language") or "").split("-")[0]
    original = next((name for name in auto if name.endswith("-orig")), None)

    def same(tracks):
        return next((name for name in tracks if spoken and name.split("-")[0] == spoken), None)

    for tracks, name in ((manual, same(manual)), (auto, original), (auto, same(auto)),
                         (manual, "en" if "en" in manual else next(iter(manual), None)),
                         (auto, "en" if "en" in auto else None)):
        if name:
            return name, tracks[name]
    raise NoCaptions(NO_CAPTIONS)


def _seconds(match):
    hours, minutes, seconds, millis = match.groups()
    return int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds) + int(millis) / 1000


def parse_json3(text):
    cues = []
    for event in json.loads(text).get("events") or []:
        line = " ".join("".join(seg.get("utf8", "") for seg in event.get("segs") or []).split())
        if line:
            start = event.get("tStartMs", 0) / 1000
            cues.append((start, start + event.get("dDurationMs", 0) / 1000, line))
    return cues


def parse_vtt(text):
    """Reads VTT or SRT. Rolling captions repeat the line above, which is kept only once."""
    cues, previous = [], []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        lines = block.split("\n")
        at = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if at is None:
            continue
        times = [_seconds(m) for m in _TIME.finditer(lines[at])]
        if len(times) < 2:
            continue
        spoken = [" ".join(unescape(re.sub(r"<[^>]*>", "", line)).split()) for line in lines[at + 1:]]
        spoken = [line for line in spoken if line]
        fresh = [line for line in spoken if line not in previous]
        previous = spoken or previous
        if fresh:
            cues.append((times[0], times[1], " ".join(fresh)))
    return cues


def _clock(seconds):
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def _stamp(seconds):
    millis = round(seconds * 1000)
    hours, millis = divmod(millis, 3600000)
    minutes, millis = divmod(millis, 60000)
    secs, millis = divmod(millis, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def render(cues, style):
    if style == "SRT":
        blocks = []
        for number, (start, end, line) in enumerate(cues, 1):
            # Rolling captions stay on screen into the next one; an SRT file should not overlap.
            if number < len(cues):
                end = min(end, cues[number][0])
            blocks.append(f"{number}\n{_stamp(start)} --> {_stamp(max(end, start))}\n{line}\n")
        return "\n".join(blocks)
    if style == "TIMED":
        return "".join(f"[{_clock(start)}] {line}\n" for start, _, line in cues)
    # Plain text: a new paragraph after a pause, or at a sentence end once one has grown long.
    paragraphs, current, last_end = [], "", None
    for start, end, line in cues:
        long_enough = len(current) > 400 and current.endswith((".", "?", "!", "۔", "؟"))
        if current and (start - last_end > 3 or long_enough or len(current) > 900):
            paragraphs.append(current)
            current = ""
        current = f"{current} {line}".strip()
        last_end = end
    return "\n\n".join(paragraphs + [current]) + "\n"


def save(ydl, info, style, output_path, site_folders=False, clip_range=None):
    """Writes the transcript of an already-read video. Returns the path, never replacing a file."""
    style, _, language = str(style).partition(":")  # "TXT" or "TXT:ur"
    style = style.upper() if style.upper() in FORMATS else "TXT"
    chosen, track = pick_track(info, language or None)
    text = ydl.urlopen(track["url"]).read().decode("utf-8", "replace")
    cues = parse_json3(text) if track["ext"] == "json3" else parse_vtt(text)
    if clip_range:
        first, last = clip_range
        cues = [cue for cue in cues if cue[1] > first and cue[0] < last]
    if not cues:
        raise NoCaptions(NO_CAPTIONS)

    if site_folders:
        output_path = os.path.join(output_path, sanitize_filename(info.get("extractor_key") or "Other"))
    os.makedirs(output_path, exist_ok=True)
    stem = sanitize_filename(str(info.get("title") or "video")).encode("utf-8")[:150].decode("utf-8", "ignore")
    label = f"transcript {sanitize_filename(chosen)}" if language else "transcript"
    name, ext = f"{stem} ({label})", "srt" if style == "SRT" else "txt"
    path, number = os.path.join(output_path, f"{name}.{ext}"), 1
    while True:
        try:
            # The byte-order mark makes every Windows editor read Urdu, Arabic and Hindi correctly.
            with open(path, "x", encoding="utf-8-sig", newline="\r\n") as f:
                f.write(render(cues, style))
            return path
        except FileExistsError:
            number += 1
            path = os.path.join(output_path, f"{name} ({number}).{ext}")
