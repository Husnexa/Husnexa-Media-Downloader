"""Background download queue that runs one job at a time."""
import json
import os
import re
import threading
import uuid

MAX_URL_LENGTH = 2048
MAX_FINISHED_JOBS = 30
AUDIO_QUALITIES = ("MP3", "M4A", "WAV")
TRANSCRIPT_QUALITIES = ("TXT", "TIMED", "SRT")
FINISHED_STATUSES = ("done", "failed", "cancelled")
_LANGUAGE = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{1,12}){0,3}$")
_URL_REGEX = re.compile(r"^https?://[^\s<>\"]+$", re.IGNORECASE)


def normalize_request(url, media_type="video", quality="best"):
    """Validates a download request, returning (url, media_type, quality) or raising ValueError."""
    url = str(url or "").strip()
    if len(url) > MAX_URL_LENGTH or not _URL_REGEX.match(url):
        raise ValueError("That is not a valid web link.")
    if media_type == "audio":
        quality = str(quality or "MP3").upper()
        if quality not in AUDIO_QUALITIES:
            raise ValueError("Unsupported audio format.")
    elif media_type == "video":
        quality = str(quality or "best").lower()
        if quality != "best" and not quality.isdigit():
            raise ValueError("Unsupported video quality.")
    elif media_type == "transcript":
        style, _, language = str(quality or "TXT").partition(":")  # the language is optional: "TXT:ur"
        quality = f"{style.upper()}:{language}" if language else style.upper()
        if style.upper() not in TRANSCRIPT_QUALITIES or (language and not _LANGUAGE.match(language)):
            raise ValueError("Unsupported transcript format.")
    else:
        raise ValueError("Unsupported media type.")
    return url, media_type, quality


class DownloadQueue:
    """Runs queued jobs on a daemon thread, holding gate for the length of each job.

    run_job takes a job dict and returns the download result dict.
    on_change takes the list of public job dicts after every state change.
    """

    def __init__(self, run_job, on_change=None, gate=None):
        self._run_job = run_job
        self._on_change = on_change
        self._gate = gate or threading.Lock()
        self._jobs = []
        self._wake = threading.Condition()
        self._state_file = None
        self._saved = None
        self._save_lock = threading.Lock()
        threading.Thread(target=self._worker, daemon=True).start()

    def add(self, url, media_type="video", quality="best", title=None, options=None, thumbnail=""):
        """Queues a job. A matching job that is still pending is returned instead of a duplicate."""
        url, media_type, quality = normalize_request(url, media_type, quality)
        with self._wake:
            for job in self._jobs:
                if (job["status"] in ("queued", "downloading") and job["url"] == url
                        and job["media_type"] == media_type and job["quality"] == quality
                        and job["options"] == (options or {})):
                    return self._public(job)
            job = {
                "id": uuid.uuid4().hex,
                "url": url,
                "media_type": media_type,
                "quality": quality,
                "title": title or "",
                "thumbnail": thumbnail or "",
                "status": "queued",
                "error": "",
                "percent": 0,
                "speed": "",
                "eta": "",
                "size": "",
                "options": options or {},
            }
            self._jobs.append(job)
            self._wake.notify_all()
            public = self._public(job)
        self._changed()
        return public

    def remove(self, job_id):
        """Removes a job unless it is downloading right now."""
        with self._wake:
            kept = [j for j in self._jobs if j["id"] != job_id or j["status"] == "downloading"]
            removed = len(kept) != len(self._jobs)
            self._jobs = kept
        if removed:
            self._changed()
        return removed

    def clear_finished(self):
        with self._wake:
            self._jobs = [j for j in self._jobs if j["status"] not in FINISHED_STATUSES]
        self._changed()

    def update(self, job_id, **fields):
        with self._wake:
            for job in self._jobs:
                if job["id"] == job_id:
                    job.update(fields)
                    break
            else:
                return
        self._changed()

    def snapshot(self):
        with self._wake:
            return [self._public(j) for j in self._jobs]

    @staticmethod
    def _public(job):
        return {k: v for k, v in job.items() if k != "options"}

    def persist_to(self, path):
        """Brings back the downloads left in path, then keeps the unfinished ones written there."""
        try:
            with open(path, "r", encoding="utf-8") as f:
                entries = json.load(f)
        except (OSError, ValueError):
            entries = []
        with self._save_lock:
            self._state_file = path
        for entry in entries if isinstance(entries, list) else []:
            try:
                self.add(entry["url"], entry["media_type"], entry["quality"], title=str(entry.get("title") or ""),
                         options=dict(entry.get("options") or {}), thumbnail=str(entry.get("thumbnail") or ""))
            except (KeyError, TypeError, ValueError):
                continue  # one unreadable entry must not lose the rest

    def stop_saving(self):
        """Freezes the saved list, so downloads cancelled by closing the app are kept for next time."""
        with self._save_lock:
            self._state_file = None

    def _save(self):
        with self._save_lock:
            if not self._state_file:
                return
            keys = ("url", "media_type", "quality", "title", "thumbnail", "options")
            with self._wake:
                text = json.dumps([{k: j[k] for k in keys} for j in self._jobs
                                   if j["status"] in ("queued", "downloading")])
            if text == self._saved:
                return  # progress updates do not change what is saved
            try:
                with open(self._state_file + ".tmp", "w", encoding="utf-8") as f:
                    f.write(text)
                os.replace(self._state_file + ".tmp", self._state_file)
                self._saved = text
            except OSError:
                pass

    def _changed(self):
        self._save()
        if self._on_change:
            try:
                self._on_change(self.snapshot())
            except Exception:
                pass

    def _next_job(self):
        return next((j for j in self._jobs if j["status"] == "queued"), None)

    def _prune_finished(self):
        finished = [j for j in self._jobs if j["status"] in FINISHED_STATUSES]
        for job in finished[:max(0, len(finished) - MAX_FINISHED_JOBS)]:
            self._jobs.remove(job)

    def _worker(self):
        while True:
            with self._wake:
                while not self._next_job():
                    self._wake.wait()
            with self._gate:
                with self._wake:
                    job = self._next_job()
                    if not job:
                        continue
                    job["status"] = "downloading"
                self._changed()
                self._finish(job)

    def _finish(self, job):
        try:
            result = self._run_job(dict(job)) or {}
        except Exception as e:
            result = {"error": str(e)}
        fields = {}
        if result.get("cancelled"):
            fields["status"] = "cancelled"
        elif result.get("error"):
            fields.update(status="failed", error=str(result["error"]))
        else:
            fields["status"] = "done"
            fields.update(percent=100, speed="", eta="")
        if result.get("title"):
            fields["title"] = result["title"]
        with self._wake:
            job.update(fields)
            self._prune_finished()
        self._changed()
