"""WI-009 C1: what a user pastes becomes a channel ID, or a YouTube page built from a checked handle or name."""

import pytest

from n2watch.channels.links import (
    MAX_LINK_LENGTH,
    ChannelPage,
    InvalidChannelLink,
    channel_url,
    parse_channel_link,
)

CHANNEL_ID = "UCabcdefghijklmnopqrstuv"


@pytest.mark.parametrize(
    "text",
    [
        CHANNEL_ID,
        f"  {CHANNEL_ID}\n",
        f"https://www.youtube.com/channel/{CHANNEL_ID}",
        f"http://youtube.com/channel/{CHANNEL_ID}/videos",
        f"https://m.youtube.com/channel/{CHANNEL_ID}?view=0#top",
        f"youtube.com/channel/{CHANNEL_ID}",
        f"HTTPS://WWW.YOUTUBE.COM/channel/{CHANNEL_ID}",
    ],
)
def test_c1_a_channel_id_in_any_accepted_form_is_the_answer_without_youtube(text: str) -> None:
    assert parse_channel_link(text) == CHANNEL_ID


@pytest.mark.parametrize(
    ("text", "page"),
    [
        ("@examplechannel", "https://www.youtube.com/@examplechannel"),
        ("https://www.youtube.com/@examplechannel", "https://www.youtube.com/@examplechannel"),
        ("youtube.com/@Example.Channel-1/videos", "https://www.youtube.com/@Example.Channel-1"),
        ("https://m.youtube.com/@examplechannel?si=abc", "https://www.youtube.com/@examplechannel"),
        ("https://www.youtube.com/c/SomeName", "https://www.youtube.com/c/SomeName"),
        ("https://www.youtube.com/user/someone/featured", "https://www.youtube.com/user/someone"),
        # Handles may be in any script; the page address carries them encoded.
        ("@新闻频道", "https://www.youtube.com/@%E6%96%B0%E9%97%BB%E9%A2%91%E9%81%93"),
        (
            "https://www.youtube.com/@%E6%96%B0%E9%97%BB%E9%A2%91%E9%81%93",
            "https://www.youtube.com/@%E6%96%B0%E9%97%BB%E9%A2%91%E9%81%93",
        ),
    ],
)
def test_c1_a_handle_or_name_becomes_a_page_on_youtube_built_from_it(text: str, page: str) -> None:
    assert parse_channel_link(text) == ChannelPage(page)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "examplechannel",
        "UCtooshort",
        "UCabcdefghijklmnopqrstuv!",
        "https://www.youtube.com/channel/UCtooshort",
        "https://www.youtube.com/channel/UCabcdefghijklmnopqrstu%2F",
        "@ab",
        "@has space",
        "@a/b",
        "https://www.youtube.com/@a%2Fb",
        "https://example.org/@examplechannel",
        "https://www.youtube.com.example.org/@examplechannel",
        "https://youtube.com@example.org/@examplechannel",
        "https://someone@www.youtube.com/@examplechannel",
        "https://www.youtube.com:8080/@examplechannel",
        "ftp://www.youtube.com/@examplechannel",
        "javascript:alert(1)",
        "https://music.youtube.com/@examplechannel",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://youtu.be/dQw4w9WgXcQ",
        "https://www.youtube.com/shorts/dQw4w9WgXcQ",
        "https://www.youtube.com/playlist?list=PL0123",
        "https://www.youtube.com/",
        "https://www.youtube.com/examplechannel",
        "https://www.youtube.com/c/",
        "https://www.youtube.com/" + "@" + "a" * 31,
        "@" + "a" * MAX_LINK_LENGTH,
    ],
)
def test_c1_anything_else_is_refused(text: str) -> None:
    with pytest.raises(InvalidChannelLink):
        parse_channel_link(text)


def test_c1_a_refusal_says_why_without_repeating_what_was_pasted() -> None:
    pasted = "https://evil.example.org/<script>"

    with pytest.raises(InvalidChannelLink) as refusal:
        parse_channel_link(pasted)

    assert str(refusal.value) == "Only channel links on youtube.com can be followed."
    assert "evil" not in str(refusal.value)


def test_c1_a_video_link_is_refused_with_a_reason_that_helps() -> None:
    with pytest.raises(InvalidChannelLink, match="link to a video"):
        parse_channel_link("https://youtu.be/dQw4w9WgXcQ")


def test_the_channel_url_is_built_from_the_id() -> None:
    assert channel_url(CHANNEL_ID) == f"https://www.youtube.com/channel/{CHANNEL_ID}"
