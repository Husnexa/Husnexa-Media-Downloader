import json

import pytest

import download_queue
import transcript


def track(ext="json3", name=None):
    return [{"ext": ext, "url": f"https://example.com/{ext}", "name": name}]


INFO = {
    "language": "en",
    "title": "Sample: a/b?",
    "subtitles": {"de": track(name="German"), "live_chat": track()},
    "automatic_captions": {"en-orig": track(name="English (Original)"), "en": track(name="English"),
                           "ur": track(name="Urdu"), "de": track(name="German")},
}


def test_languages_list_the_real_ones_first_and_once():
    listed = transcript.languages(INFO)
    assert [(item["code"], item["note"]) for item in listed] == [
        ("de", ""), ("en-orig", "automatic"), ("ur", "auto translated")]
    assert listed[1]["name"] == "English"


def test_spoken_language_beats_a_translation_written_by_a_person():
    assert transcript.pick_track(INFO)[0] == "en-orig"


def test_a_chosen_language_is_used_or_refused():
    assert transcript.pick_track(INFO, "ur")[0] == "ur"
    with pytest.raises(transcript.NoCaptions):
        transcript.pick_track(INFO, "fr")


def test_no_captions():
    with pytest.raises(transcript.NoCaptions):
        transcript.pick_track({"subtitles": {}, "automatic_captions": {}})


def test_json3_and_the_three_styles():
    cues = transcript.parse_json3(json.dumps({"events": [
        {"tStartMs": 0, "dDurationMs": 5000, "segs": [{"utf8": "Hello "}, {"utf8": "there."}]},
        {"tStartMs": 2000, "dDurationMs": 10, "segs": [{"utf8": "\n"}]},
        {"tStartMs": 3000, "dDurationMs": 2000, "segs": [{"utf8": "Again"}]},
        {"tStartMs": 3725000, "dDurationMs": 1000, "segs": [{"utf8": "Later"}]},
    ]}))
    assert transcript.render(cues, "TXT") == "Hello there. Again\n\nLater\n"
    assert transcript.render(cues, "TIMED") == "[00:00] Hello there.\n[00:03] Again\n[1:02:05] Later\n"
    assert "00:00:00,000 --> 00:00:03,000\nHello there." in transcript.render(cues, "SRT")


def test_rolling_vtt_lines_are_kept_once():
    cues = transcript.parse_vtt(
        "WEBVTT\n\n00:00.000 --> 00:02.000\none<00:00.500><c> two</c>\n\n"
        "00:02.000 --> 00:04.000\none two\nthree &amp; four\n")
    assert [cue[2] for cue in cues] == ["one two", "three & four"]


def test_save_never_replaces_and_names_the_language(tmp_path):
    class Ydl:
        def urlopen(self, url):
            class Reply:
                def read(self):
                    return json.dumps({"events": [{"tStartMs": 0, "dDurationMs": 900,
                                                   "segs": [{"utf8": "سلام"}]}]}).encode()
            return Reply()

    first = transcript.save(Ydl(), INFO, "TXT:ur", str(tmp_path))
    second = transcript.save(Ydl(), INFO, "TXT:ur", str(tmp_path))
    assert first != second and first.endswith("(transcript ur).txt")
    assert open(first, encoding="utf-8-sig").read() == "سلام\n"
    with pytest.raises(transcript.NoCaptions):
        transcript.save(Ydl(), INFO, "SRT", str(tmp_path), clip_range=(100, 200))


def test_queue_accepts_a_transcript_with_or_without_a_language():
    for given, kept in (("txt", "TXT"), ("srt:en-orig", "SRT:en-orig"), ("TIMED:zh-Hans", "TIMED:zh-Hans")):
        assert download_queue.normalize_request("https://example.com/v", "transcript", given)[2] == kept
    for bad in ("PDF", "TXT:../x"):
        with pytest.raises(ValueError):
            download_queue.normalize_request("https://example.com/v", "transcript", bad)
