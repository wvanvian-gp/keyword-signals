"""YouTube comments + transcripts via yt-dlp (free, no API key, no quota).

Keyword-driven and engagement-weighted: search each keyword, pull fast metadata
for every unique video, then fetch comments + transcripts for the top videos by
view count (where the signal is). Emits three row types into one normalized
frame, distinguished by ``metric``:

  * youtube_video       — one row per video (value = view_count)
  * youtube_comment     — one row per comment (text in extra)
  * youtube_transcript  — one row per video with captions (transcript in extra)

Adapted from the haleon-landscape youtube_scraper. If you prefer a managed
Apify actor instead (e.g. blackfalcondata/youtube-data-scraper for transcripts
behind residential IPs), that can be added as an alternate backend.
"""
from __future__ import annotations

from typing import Any, Dict, List

from .base import Source
from ..schema import Record, records_to_frame

DEFAULT_FORMATS = ["{kw}", "{kw} review", "{kw} explained", "does {kw} work", "{kw} results"]


class YouTubeSource(Source):
    name = "youtube"

    def collect(self, keywords: List[str], geos: List[str]):
        import yt_dlp  # lazy import so the package loads without it installed

        o = self.options
        search_n = int(o.get("search_n", 15))
        top_n = int(o.get("top_n", 100))
        max_comments = int(o.get("max_comments", 50))
        include_transcripts = bool(o.get("include_transcripts", True))
        formats = o.get("query_formats", DEFAULT_FORMATS)

        queries = sorted({f.format(kw=kw) for kw in keywords for f in formats})
        # map each video id -> the seed keyword that surfaced it (for attribution)
        found: Dict[str, str] = {}
        query_kw = {f.format(kw=kw): kw for kw in keywords for f in formats}

        records: List[Record] = []

        # ---- Phase 1: search ----
        with yt_dlp.YoutubeDL({"quiet": True, "skip_download": True, "extract_flat": True}) as y:
            for q in queries:
                try:
                    r = y.extract_info(f"ytsearch{search_n}:{q}", download=False)
                    for e in (r.get("entries") or []):
                        if e and e.get("id"):
                            found.setdefault(e["id"], query_kw.get(q, q))
                except Exception as e:  # noqa: BLE001
                    self.log.warning("search failed %r: %s", q, str(e)[:80])
        self.log.info("youtube: %d unique videos from %d queries", len(found), len(queries))

        # ---- Phase 2a: metadata for all videos ----
        views: Dict[str, int] = {}
        with yt_dlp.YoutubeDL({"quiet": True, "skip_download": True}) as y:
            for vid, kw in found.items():
                try:
                    v = y.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False)
                except Exception as e:  # noqa: BLE001
                    self.log.warning("meta failed %s: %s", vid, str(e)[:80])
                    continue
                vc = v.get("view_count") or 0
                views[vid] = vc
                records.append(Record(
                    source=self.name, keyword=kw, geo=None, metric="youtube_video",
                    entity=v.get("title"), value=vc, unit="view_count",
                    period=self._yyyymm(v.get("upload_date")),
                    collected_at=self.collected_at, run_id=self.run_id,
                    extra={"video_id": vid, "channel": v.get("channel"),
                           "like_count": v.get("like_count"), "comment_count": v.get("comment_count"),
                           "duration": v.get("duration"), "upload_date": v.get("upload_date"),
                           "description": (v.get("description") or "")[:5000]},
                ))

        # ---- Phase 2b: comments + transcripts for the top videos ----
        top = sorted(views, key=lambda k: views.get(k, 0), reverse=True)[:top_n]
        copts = {"quiet": True, "skip_download": True, "getcomments": True,
                 "extractor_args": {"youtube": {"max_comments": [str(max_comments)]}}}
        with yt_dlp.YoutubeDL(copts) as y:
            for vid in top:
                kw = found.get(vid, "")
                try:
                    v = y.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False)
                except Exception as e:  # noqa: BLE001
                    self.log.warning("comments failed %s: %s", vid, str(e)[:80])
                    continue
                for c in (v.get("comments") or []):
                    records.append(Record(
                        source=self.name, keyword=kw, geo=None, metric="youtube_comment",
                        entity=v.get("title"), value=c.get("like_count"), unit="comment_like_count",
                        period=None, collected_at=self.collected_at, run_id=self.run_id,
                        extra={"video_id": vid, "text": c.get("text"),
                               "is_reply": c.get("parent") not in (None, "root")},
                    ))
                if include_transcripts:
                    tr = self._transcript(v)
                    if tr:
                        records.append(Record(
                            source=self.name, keyword=kw, geo=None, metric="youtube_transcript",
                            entity=v.get("title"), value=len(tr), unit="transcript_chars",
                            period=None, collected_at=self.collected_at, run_id=self.run_id,
                            extra={"video_id": vid, "transcript": tr},
                        ))
        return records_to_frame(records)

    @staticmethod
    def _yyyymm(upload_date):
        if upload_date and len(str(upload_date)) >= 6:
            s = str(upload_date)
            return f"{s[:4]}-{s[4:6]}"
        return None

    @staticmethod
    def _transcript(info) -> str:
        import requests
        caps = info.get("automatic_captions") or info.get("subtitles") or {}
        track = caps.get("en") or caps.get("en-US") or caps.get("en-GB")
        if not track:
            return ""
        fmt = next((t for t in track if t.get("ext") == "json3"), track[0])
        try:
            r = requests.get(fmt["url"], timeout=20)
            if fmt.get("ext") == "json3":
                segs = [s.get("utf8", "") for ev in r.json().get("events", [])
                        for s in (ev.get("segs") or [])]
                return " ".join(s.strip() for s in segs if s.strip())[:200000]
            return r.text[:200000]
        except Exception:  # noqa: BLE001
            return ""
