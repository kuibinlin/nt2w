"""WI-011 C1 to C3 and C6: the yt-dlp adapter, with yt-dlp replaced by a fake: no network, no YouTube.

Ported from Dongle's `tests/unit/pipeline/test_download.py` (spec §19.12, "Download").
"""

from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Self

import pytest
from yt_dlp.utils import DownloadError

from nt2w.download import youtube
from nt2w.download.checks import VideoDetails
from nt2w.download.failures import DownloadFailed, FailureReason
from nt2w.download.youtube import YtDlpAudioSource, spoken_language, video_details

VIDEO_ID = "dQw4w9WgXcQ"
DETAILS: dict[str, Any] = {
    "id": VIDEO_ID,
    "live_status": "not_live",
    "duration": 600,
    "availability": "public",
    "formats": [{"format_id": "251", "language": "en", "language_preference": 10}],
}


@dataclass
class FakeYoutubeDL:
    """Stands in for yt_dlp.YoutubeDL: canned details, a small file written on download."""

    details: dict[str, Any] = field(default_factory=lambda: dict(DETAILS))
    details_error: str | None = None
    download_error: str | None = None
    written_suffixes: tuple[str, ...] = (".webm",)
    options: dict[str, Any] = field(default_factory=dict)
    asked_urls: list[str] = field(default_factory=list)
    downloaded: bool = False

    def __call__(self, options: dict[str, Any]) -> Self:
        self.options = options
        return self

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def extract_info(self, url: str, download: bool) -> dict[str, Any]:
        assert download is False
        self.asked_urls.append(url)
        if self.details_error:
            raise DownloadError(self.details_error)
        return self.details

    def process_ie_result(self, details: dict[str, Any], download: bool) -> dict[str, Any]:
        assert download is True and details is self.details
        self.downloaded = True
        if self.download_error:
            raise DownloadError(self.download_error)
        for hook in self.options.get("progress_hooks", []):
            hook({"status": "downloading", "downloaded_bytes": 25, "total_bytes": 100})
            hook({"status": "finished"})
        template = self.options["outtmpl"]
        for suffix in self.written_suffixes:
            Path(template.replace(".%(ext)s", suffix)).write_bytes(b"fake audio")
        return details


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeYoutubeDL]:
    fake = FakeYoutubeDL()
    monkeypatch.setattr(youtube, "YoutubeDL", fake)
    yield fake


def accept(_: VideoDetails) -> None:
    pass


def download(folder: Path, approve: youtube.Approve = accept, **options: Any) -> Path:
    source = YtDlpAudioSource(socket_timeout_seconds=20, download_timeout_seconds=600)
    return source.download(VIDEO_ID, folder, approve, **options)


def test_c1_only_the_canonical_watch_url_reaches_yt_dlp(
    fake: FakeYoutubeDL, tmp_path: Path
) -> None:
    download(tmp_path)

    assert fake.asked_urls == [f"https://www.youtube.com/watch?v={VIDEO_ID}"]


def test_c1_a_hostile_id_never_reaches_yt_dlp(fake: FakeYoutubeDL, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="not a YouTube video ID"):
        YtDlpAudioSource(20, 600).download("--exec=sh x", tmp_path, accept)

    assert fake.asked_urls == []


def test_downloads_the_audio_into_the_given_folder_once_with_safe_options(
    fake: FakeYoutubeDL, tmp_path: Path
) -> None:
    path = download(tmp_path)

    assert path == tmp_path / "source.webm"
    assert fake.options["format"] == "bestaudio/best"
    assert fake.options["outtmpl"] == str(tmp_path / "source.%(ext)s")
    assert fake.options["noplaylist"] is True
    assert fake.options["overwrites"] is True
    assert fake.options["socket_timeout"] == 20
    assert not {"cookiefile", "cookiesfrombrowser", "postprocessors"} & fake.options.keys()


def test_c2_the_details_are_approved_before_anything_is_downloaded(
    fake: FakeYoutubeDL, tmp_path: Path
) -> None:
    seen: list[tuple[VideoDetails, bool]] = []

    download(tmp_path, approve=lambda details: seen.append((details, fake.downloaded)))

    assert seen == [(VideoDetails("not_live", 600.0, "public", "en"), False)]


def test_c2_a_refused_video_is_not_downloaded(fake: FakeYoutubeDL, tmp_path: Path) -> None:
    def refuse(_: VideoDetails) -> None:
        raise DownloadFailed(FailureReason.LIVE)

    with pytest.raises(DownloadFailed):
        download(tmp_path, approve=refuse)

    assert not fake.downloaded
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    ("error_text", "reason", "retryable"),
    [
        ("ERROR: [youtube] dQw4w9WgXcQ: Private video. Sign in", FailureReason.PRIVATE, False),
        ("ERROR: [youtube] dQw4w9WgXcQ: Video unavailable", FailureReason.UNAVAILABLE, False),
        (
            "ERROR: [youtube] dQw4w9WgXcQ: Sign in to confirm you're not a bot",
            FailureReason.BLOCKED_AS_BOT,
            True,
        ),
        (
            "ERROR: unable to download video data: HTTP Error 403",
            FailureReason.DOWNLOAD_FAILED,
            True,
        ),
        ("ERROR: [youtube] dQw4w9WgXcQ: Premieres in 10 hours", FailureReason.UPCOMING, False),
    ],
)
@pytest.mark.parametrize("stage", ["details", "download"])
def test_c3_yt_dlps_errors_become_classified_failures(
    fake: FakeYoutubeDL,
    tmp_path: Path,
    stage: str,
    error_text: str,
    reason: FailureReason,
    retryable: bool,
) -> None:
    if stage == "details":
        fake.details_error = error_text
    else:
        fake.download_error = error_text

    with pytest.raises(DownloadFailed) as caught:
        download(tmp_path)

    assert (caught.value.reason, caught.value.retryable) == (reason, retryable)


@pytest.mark.parametrize("written", [(), (".webm", ".m4a")], ids=["no-file", "two-files"])
def test_c3_a_download_without_exactly_one_audio_file_is_retryable(
    fake: FakeYoutubeDL, tmp_path: Path, written: tuple[str, ...]
) -> None:
    fake.written_suffixes = written

    with pytest.raises(DownloadFailed) as caught:
        download(tmp_path)

    assert caught.value.reason == FailureReason.DOWNLOAD_FAILED
    assert caught.value.retryable


def test_a_file_yt_dlp_left_unfinished_is_not_taken_for_the_audio(
    fake: FakeYoutubeDL, tmp_path: Path
) -> None:
    fake.written_suffixes = (".webm.part", ".m4a")

    assert download(tmp_path) == tmp_path / "source.m4a"


def test_c6_progress_is_reported_as_fractions(fake: FakeYoutubeDL, tmp_path: Path) -> None:
    fractions: list[float] = []

    download(tmp_path, on_progress=fractions.append)

    assert fractions == [0.25, 1.0]


def test_progress_needs_no_listener(fake: FakeYoutubeDL, tmp_path: Path) -> None:
    assert download(tmp_path) == tmp_path / "source.webm"


def test_a_download_running_past_its_deadline_is_stopped_and_retryable(
    fake: FakeYoutubeDL, tmp_path: Path
) -> None:
    """A throttled download never falls silent for the socket timeout (spec §17.3)."""
    moments = iter([0.0, 599.0, 601.0])
    source = YtDlpAudioSource(20, download_timeout_seconds=600, clock=lambda: next(moments))
    fractions: list[float] = []

    with pytest.raises(DownloadFailed) as caught:
        source.download(VIDEO_ID, tmp_path, accept, fractions.append)

    assert (caught.value.reason, caught.value.retryable) == (FailureReason.DOWNLOAD_FAILED, True)
    assert caught.value.detail == "the download took longer than 600 s"
    assert fractions == [0.25]


@pytest.mark.parametrize(
    ("details", "language"),
    [
        ({"formats": [{"language": "zh-Hans"}]}, "zh-Hans"),
        (
            {
                "formats": [
                    {"language": "en", "language_preference": -1},
                    {"language": "zh-TW", "language_preference": 10},
                    {"language": None},
                ]
            },
            "zh-TW",
        ),
        (
            {"formats": [{"language": "fr"}, {"language": "en", "language_preference": 0}]},
            "en",
        ),
        ({"formats": [{"vcodec": "none"}], "automatic_captions": {"fr": [], "ja-orig": []}}, "ja"),
        ({"formats": [{"language": ""}], "automatic_captions": {"en": []}}, None),
        ({}, None),
        ({"formats": "not a list", "automatic_captions": ["not a mapping"]}, None),
    ],
    ids=[
        "audio-track",
        "dubbed-original-ranks-first",
        "preference-zero-beats-none",
        "speech-recognition-captions",
        "no-label",
        "nothing",
        "unexpected-types",
    ],
)
def test_c2_the_language_label_comes_from_the_original_track_then_the_orig_captions(
    details: dict[str, Any], language: str | None
) -> None:
    assert spoken_language(details) == language


@pytest.mark.parametrize(
    ("details", "expected"),
    [
        ({"is_live": True, "live_status": "not_live"}, VideoDetails("is_live", None, None, None)),
        (
            {"live_status": "is_upcoming", "duration": 12.5},
            VideoDetails("is_upcoming", 12.5, None, None),
        ),
        (
            {"duration": True, "availability": 3, "live_status": ""},
            VideoDetails(None, None, None, None),
        ),
        ({"duration": "600"}, VideoDetails(None, None, None, None)),
    ],
    ids=["is-live-flag", "upcoming", "wrong-types", "duration-as-text"],
)
def test_details_of_an_unexpected_type_are_treated_as_missing(
    details: dict[str, Any], expected: VideoDetails
) -> None:
    """yt-dlp has no types: a value of the wrong type is not given, never a crash."""
    assert video_details(details) == expected
