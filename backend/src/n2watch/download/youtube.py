"""Fetching a video's audio from YouTube: the seam between the download stage and yt-dlp.

`AudioSource` is what the stage asks; `YtDlpAudioSource` asks YouTube through
yt-dlp, and tests give a fake. YouTube is asked for the video's details once:
they are checked, and the same result is then downloaded (spec section 19.2).

Ported from Dongle's `pipeline/download.py`. Its tests fake yt-dlp, as these
do; the yt-dlp side has not been run against YouTube in N2Watch (WI-011).
"""

import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Protocol

from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError as YtDlpError

from n2watch.download.checks import VideoDetails
from n2watch.download.failures import DownloadFailed, FailureReason, classify_youtube_error
from n2watch.download.video_ids import watch_url

type ProgressCallback = Callable[[float], None]
type Approve = Callable[[VideoDetails], None]

SOURCE_STEM = "source"
# Files yt-dlp writes while it works and removes when it is done.
_UNFINISHED_SUFFIXES = frozenset({".part", ".ytdl"})


class AudioSource(Protocol):
    def download(
        self,
        video_id: str,
        folder: Path,
        approve: Approve,
        on_progress: ProgressCallback | None = None,
    ) -> Path:
        """Fetch the video's details, pass them to `approve`, then download its audio into `folder`.

        `approve` refuses a video by raising; nothing is downloaded then.
        `on_progress` is called with the fraction done, inside the download:
        anything it raises stops the download, so a failed progress write must
        be caught there (spec section 19.9).

        Returns:
            The downloaded file, in whatever format YouTube served.

        Raises:
            DownloadFailed: YouTube refused, or the download did not complete.
        """
        ...


class YtDlpAudioSource:
    def __init__(
        self,
        socket_timeout_seconds: int,
        download_timeout_seconds: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._socket_timeout_seconds = socket_timeout_seconds
        self._download_timeout_seconds = download_timeout_seconds
        self._clock = clock

    def download(
        self,
        video_id: str,
        folder: Path,
        approve: Approve,
        on_progress: ProgressCallback | None = None,
    ) -> Path:
        url = watch_url(video_id)
        deadline = self._clock() + self._download_timeout_seconds
        try:
            with YoutubeDL(self._options(folder, deadline, on_progress)) as youtube:
                details: dict[str, Any] = youtube.extract_info(url, download=False)
                approve(video_details(details))
                youtube.process_ie_result(details, download=True)
        except YtDlpError as error:
            raise classify_youtube_error(str(error)) from None
        return _downloaded_file(folder)

    def _options(
        self, folder: Path, deadline: float, on_progress: ProgressCallback | None
    ) -> dict[str, Any]:
        return {
            # Audio only. "best" is the fallback for a video with no audio-only
            # stream; whatever arrives is converted and deleted with the folder.
            "format": "bestaudio/best",
            "outtmpl": str(folder / f"{SOURCE_STEM}.%(ext)s"),
            "noplaylist": True,
            # Never reuse a file an earlier attempt left behind.
            "overwrites": True,
            # Our own FFmpeg step reads any container; yt-dlp need not fix it up first.
            "fixup": "never",
            # Bounds silence; the progress hook bounds the whole download.
            "socket_timeout": self._socket_timeout_seconds,
            # A worker's user has no home folder to cache in.
            "cachedir": False,
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "logger": _Silent(),
            "progress_hooks": [self._progress_hook(deadline, on_progress)],
        }

    def _progress_hook(
        self, deadline: float, on_progress: ProgressCallback | None
    ) -> Callable[[dict[str, Any]], None]:
        """Stop a download that runs past its deadline, and report the fraction done.

        A throttled download that never falls silent for the socket timeout
        would otherwise hold its worker indefinitely (spec section 17.3).
        """

        def hook(status: dict[str, Any]) -> None:
            if self._clock() > deadline:
                raise DownloadFailed(
                    FailureReason.DOWNLOAD_FAILED,
                    f"the download took longer than {self._download_timeout_seconds} s",
                )
            if on_progress is None:
                return
            if status.get("status") == "finished":
                on_progress(1.0)
                return
            total = status.get("total_bytes") or status.get("total_bytes_estimate")
            done = status.get("downloaded_bytes")
            if status.get("status") == "downloading" and total and done is not None:
                on_progress(min(done / total, 1.0))

        return hook


def video_details(details: Mapping[str, Any]) -> VideoDetails:
    """The checks' view of yt-dlp's details, with each value's type checked, since yt-dlp has none."""
    live_status = "is_live" if details.get("is_live") is True else _text(details.get("live_status"))
    return VideoDetails(
        live_status=live_status,
        duration_seconds=_number(details.get("duration")),
        availability=_text(details.get("availability")),
        language=spoken_language(details),
    )


def spoken_language(details: Mapping[str, Any]) -> str | None:
    """The spoken language as YouTube labels it, such as "en"; None when YouTube does not say.

    First the language of the original audio track: a dubbed video also lists
    its dubs, and yt-dlp ranks the original highest. Else the language of the
    captions YouTube made by speech recognition (the "-orig" track, "en-orig").
    """
    formats = details.get("formats")
    labelled = [
        stream
        for stream in (formats if isinstance(formats, list) else [])
        if isinstance(stream, Mapping) and _text(stream.get("language"))
    ]
    if labelled:
        original = max(labelled, key=_language_preference)
        return _text(original.get("language"))
    captions = details.get("automatic_captions")
    for name in captions if isinstance(captions, Mapping) else {}:
        if isinstance(name, str) and name.endswith("-orig"):
            return name.removesuffix("-orig")
    return None


def _language_preference(stream: Mapping[str, Any]) -> float:
    preference = _number(stream.get("language_preference"))
    return -1.0 if preference is None else preference


def _downloaded_file(folder: Path) -> Path:
    files = [
        path
        for path in folder.glob(f"{SOURCE_STEM}.*")
        if path.is_file() and path.suffix not in _UNFINISHED_SUFFIXES
    ]
    if len(files) != 1:
        raise DownloadFailed(
            FailureReason.DOWNLOAD_FAILED, f"expected one audio file, found {len(files)}"
        )
    return files[0]


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


class _Silent:
    """A logger for yt-dlp that drops its messages: failures arrive as exceptions."""

    def debug(self, message: str) -> None:
        pass

    def warning(self, message: str) -> None:
        pass

    def error(self, message: str) -> None:
        pass
