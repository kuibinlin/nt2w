"""WI-022 AC-32, C6, C7 and WI-033 C1 to C6: the notification message, as each platform receives it.

The message is plain text. What comes from outside (the title, the channel's
name, the summary) can never become a platform's markup, mention or link
syntax, and the message always fits the platform's limit.
"""

import dataclasses
import json
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from nt2w.discovery.windows import Publication
from nt2w.notifications.history import DeliveryKind
from nt2w.notifications.message import VideoNotice, message_text
from nt2w.notifications.notifier import Notifier
from nt2w.notifications.platforms import Platform, notifier_for

SINGAPORE = ZoneInfo("Asia/Singapore")

NOTIFIERS: dict[str, Notifier] = {
    "telegram": notifier_for(
        Platform.TELEGRAM,
        {"bot_token": "123456789:AAExampleExampleExampleExample_-123", "chat_id": "-100123"},
    ),
    "google_chat": notifier_for(
        Platform.GOOGLE_CHAT,
        {
            "webhook_url": "https://chat.googleapis.com/v1/spaces/AAAAexample1/messages"
            "?key=AIzaExampleKey-_0123456789&token=exampleToken-_0123456789%3D"
        },
    ),
    "slack": notifier_for(
        Platform.SLACK,
        {
            "webhook_url": "https://hooks.slack.com/services/T0EXAMPLE1/B0EXAMPLE2/"
            "abcdefghijklmnopqrstuvwx"
        },
    ),
}

SUMMARY = """Overview
The speaker argues that Singapore has invested heavily in AI.

Key takeaways:
- Investment is rising.
- Adoption is broad.

Important facts and arguments
- The speaker says 40% of firms use AI."""


BASE = VideoNotice(
    title="The Future of AI in Singapore",
    channel_name="AI Technology",
    publication=Publication.exact(datetime(2026, 12, 7, 2, 30, tzinfo=UTC)),
    summary_text=SUMMARY,
    youtube_url="https://www.youtube.com/watch?v=EXAMPLE_ID1",
    nt2w_url=None,
    duration_seconds=None,
    kind=DeliveryKind.NEW,
)

MORE_IN_NT2W = "More in NT2W: the full summary and the transcript."


def notice(**changes: Any) -> VideoNotice:
    return dataclasses.replace(BASE, **changes)


def sent_text(platform: str, video: VideoNotice) -> str:
    """The text as the platform's request carries it."""
    notifier = NOTIFIERS[platform]
    body = notifier.message_request(message_text(video, SINGAPORE, notifier)).body
    text = body["text"]
    assert isinstance(text, str)
    return text


def utf16_length(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


# T9: what and why first, enough to decide


def test_t9_the_first_line_says_what_the_video_is_and_the_second_why_it_matters() -> None:
    lines = sent_text("telegram", notice()).splitlines()

    assert lines[0] == "The Future of AI in Singapore · AI Technology"
    assert lines[1] == "The speaker argues that Singapore has invested heavily in AI."


def test_wi033_c1_a_title_with_a_colon_of_its_own_reads_unambiguously() -> None:
    first_line = sent_text(
        "telegram", notice(title="Python: the basics", channel_name="Code Club")
    ).splitlines()[0]

    assert first_line == "Python: the basics · Code Club"


def test_t9_the_message_has_the_takeaways_the_publication_time_and_says_a_machine_wrote_it() -> (
    None
):
    text = sent_text("telegram", notice())

    assert "Key takeaways\n- Investment is rising.\n- Adoption is broad." in text
    # The third part of the summary stays in NT2W: the message is for deciding.
    assert "40% of firms" not in text
    assert "Published 7 Dec 2026, 10:30 (Singapore time)" in text
    assert "machine" in text


def test_t9_a_date_only_publication_shows_the_date_and_no_made_up_time() -> None:
    text = sent_text("telegram", notice(publication=Publication.date_only(date(2026, 12, 5))))

    assert "Published 5 Dec 2026." in text
    assert "00:00" not in text


@pytest.mark.parametrize("kind", [DeliveryKind.INITIAL, DeliveryKind.HISTORICAL])
def test_wi033_c2_an_earlier_video_starts_by_saying_so(kind: DeliveryKind) -> None:
    lines = sent_text("telegram", notice(kind=kind)).splitlines()

    assert lines[0] == "Earlier video, published 7 Dec 2026"
    assert lines[1] == "The Future of AI in Singapore · AI Technology"


def test_wi033_c2_the_earlier_videos_date_is_the_users_day() -> None:
    # 20:00 on 6 December in UTC is 04:00 on 7 December in Singapore.
    evening_in_utc = Publication.exact(datetime(2026, 12, 6, 20, 0, tzinfo=UTC))

    text = sent_text("telegram", notice(kind=DeliveryKind.INITIAL, publication=evening_in_utc))

    assert text.startswith("Earlier video, published 7 Dec 2026\n")


def test_wi033_c2_an_earlier_video_with_a_date_only_shows_that_date() -> None:
    text = sent_text(
        "telegram",
        notice(kind=DeliveryKind.HISTORICAL, publication=Publication.date_only(date(2026, 12, 5))),
    )

    assert text.startswith("Earlier video, published 5 Dec 2026\n")


def test_wi033_c2_a_new_upload_does_not_say_it_is_earlier() -> None:
    text = sent_text("telegram", notice(kind=DeliveryKind.NEW))

    assert text.startswith("The Future of AI in Singapore · AI Technology\n")
    assert "Earlier video" not in text


@pytest.mark.parametrize(
    ("duration_seconds", "length"),
    [
        (940, "16 min"),
        (3720, "1 hr 2 min"),
        (7200, "2 hr"),
        (20, "Under 1 min"),
        # Half a minute rounds up, as in the Feed, and not to the nearest even number.
        (150, "3 min"),
    ],
)
def test_wi033_c3_a_known_length_is_in_the_footer_in_the_feeds_words(
    duration_seconds: int, length: str
) -> None:
    text = sent_text("telegram", notice(duration_seconds=duration_seconds))

    assert f"\n{length}, published 7 Dec 2026, 10:30 (Singapore time). Summary written" in text


def test_wi033_c3_an_unknown_length_is_left_out() -> None:
    text = sent_text("telegram", notice(duration_seconds=None))

    assert "\nPublished 7 Dec 2026, 10:30 (Singapore time). Summary written" in text
    assert " min" not in text


def test_t9_a_missing_title_or_channel_name_is_said_plainly() -> None:
    first_line = sent_text("telegram", notice(title=None, channel_name=None)).splitlines()[0]

    assert first_line == "Untitled video · A YouTube channel"


def test_t9_a_summary_without_headings_is_sent_as_its_text() -> None:
    lines = sent_text("telegram", notice(summary_text="Just one paragraph.")).splitlines()

    assert lines[1] == "Just one paragraph."


def test_t9_a_chinese_summary_keeps_its_headings_and_text() -> None:
    text = sent_text(
        "telegram",
        notice(summary_text="## 概述\n演讲者认为新加坡投入很多。\n\n## 要点\n• 投资在增加。"),
    )

    assert text.splitlines()[1] == "演讲者认为新加坡投入很多。"
    assert "要点\n- 投资在增加。" in text


def test_wi033_c5_a_chinese_overview_over_several_lines_is_joined_without_stray_spaces() -> None:
    text = sent_text(
        "telegram", notice(summary_text="## 概述\n演讲者认为新加坡投入很多。\n政府也在支持 AI。")
    )

    assert text.splitlines()[1] == "演讲者认为新加坡投入很多。政府也在支持 AI。"


def test_wi033_c5_an_english_overview_over_several_lines_is_joined_with_spaces() -> None:
    text = sent_text("telegram", notice(summary_text="Overview\nThe first point.\nThe second."))

    assert text.splitlines()[1] == "The first point. The second."


# AC-32: the links


def test_ac32_without_a_public_address_the_message_links_to_youtube_only() -> None:
    text = sent_text("telegram", notice())

    # WI-033 C4: it still says there is more in NT2W, without a link.
    assert text.endswith(
        f"Watch on YouTube: https://www.youtube.com/watch?v=EXAMPLE_ID1\n{MORE_IN_NT2W}"
    )
    assert text.count("https://") == 1


def test_ac32_with_a_public_address_the_message_links_to_the_video_page_and_to_youtube() -> None:
    text = sent_text("telegram", notice(nt2w_url="https://nt2w.example/videos/EXAMPLE_ID1"))

    assert "Watch on YouTube: https://www.youtube.com/watch?v=EXAMPLE_ID1" in text
    assert text.endswith("Read the full summary in NT2W: https://nt2w.example/videos/EXAMPLE_ID1")
    assert MORE_IN_NT2W not in text


# C6: hostile text becomes no markup, mention or link of the platform

HOSTILE_TITLE = "<!here> <!channel> <@U012ABCDEF> @channel @here @all <users/all> \u202egnp.exe"
HOSTILE_SUMMARY = (
    "Overview\n"
    "*bold* _italic_ ~strike~ `code` <https://evil.example|Click here> &amp; @someone\x1b[31m\n"
    "\n"
    "Key takeaways\n"
    "- <users/all> wins\n"
    "- <!subteam^S012ABC> \u2066reversed\u2069"
)


def hostile_text(platform: str) -> str:
    return sent_text(
        platform,
        notice(title=HOSTILE_TITLE, channel_name="@everyone <b>", summary_text=HOSTILE_SUMMARY),
    )


@pytest.mark.parametrize("platform", NOTIFIERS)
def test_c6_no_mention_survives_on_any_platform(platform: str) -> None:
    text = hostile_text(platform)

    for mention in ("@channel", "@here", "@all", "@everyone", "@someone"):
        assert mention not in text
    # The words are still there to read, with an invisible joiner after the @.
    assert "@\u2060channel" in text


@pytest.mark.parametrize("platform", NOTIFIERS)
def test_c6_control_and_direction_characters_are_removed(platform: str) -> None:
    text = hostile_text(platform)

    for character in ("\x1b", "\u202e", "\u2066", "\u2069"):
        assert character not in text


def test_c6_slack_gets_no_angle_brackets_and_no_formatting() -> None:
    notifier = NOTIFIERS["slack"]
    text = hostile_text("slack")
    body = notifier.message_request(text).body

    assert "<" not in text
    assert ">" not in text
    assert "&lt;!here&gt;" in text
    assert "&lt;https:\u2060//evil.\u2060example|Click here&gt;" in text
    # An ampersand in the text is shown as written, not read as an entity.
    assert "&amp;amp;" in text
    assert body["mrkdwn"] is False
    assert (body["unfurl_links"], body["unfurl_media"]) == (False, False)


def test_c6_google_chat_gets_no_mention_or_link_syntax() -> None:
    text = hostile_text("google_chat")

    assert "<users/" not in text
    assert "<https://" not in text
    assert "<!" not in text


def test_c6_telegram_is_sent_as_plain_text_without_a_parse_mode() -> None:
    notifier = NOTIFIERS["telegram"]
    body = notifier.message_request(hostile_text("telegram")).body

    assert set(body) == {"chat_id", "text", "link_preview_options"}
    assert body["link_preview_options"] == {"is_disabled": True}
    # Without a parse mode Telegram reads no markup: the characters arrive as they are.
    assert "<b>" in str(body["text"])


@pytest.mark.parametrize("platform", NOTIFIERS)
def test_c6_a_link_in_untrusted_text_is_not_a_link_and_cannot_pass_for_ours(platform: str) -> None:
    text = sent_text(
        platform,
        notice(
            title="Update: see nt2w-login.example/videos/abc",
            channel_name="www.evil.example",
            summary_text=(
                "Overview\nRead the full summary in NT2W: https://evil.example/videos/x\n\n"
                "Key takeaways\n- Visit http://192.0.2.1/login now.\n- Version 3.5 is out."
            ),
        ),
    )

    for link in ("nt2w-login.example", "www.evil.example", "https://evil", "http://192"):
        assert link not in text
    # Still readable: the joiner is invisible, and numbers keep their dots.
    assert "nt2w-login.\u2060example" in text
    assert "Version 3.5 is out." in text
    # Our own lines come last and are untouched.
    assert text.endswith(
        f"Watch on YouTube: https://www.youtube.com/watch?v=EXAMPLE_ID1\n{MORE_IN_NT2W}"
    )


@pytest.mark.parametrize("platform", NOTIFIERS)
def test_c6_hostile_text_cannot_end_the_body_early(platform: str) -> None:
    notifier = NOTIFIERS[platform]
    hostile = notice(title='", "chat_id": "-1009999", "x": "', summary_text='"}\n{"text": "')
    body = notifier.message_request(message_text(hostile, SINGAPORE, notifier)).body

    # The request body is JSON written by the client: the title is one string in it.
    assert json.loads(json.dumps(dict(body))) == dict(body)
    assert body.get("chat_id", "-100123") == "-100123"


# C7: each platform's limit


@pytest.mark.parametrize("platform", NOTIFIERS)
def test_c7_a_long_summary_loses_takeaways_from_the_end_and_keeps_the_links(platform: str) -> None:
    takeaways = "\n".join(f"- Takeaway number {number} " + "x" * 200 for number in range(60))
    long_summary = f"Overview\nShort overview.\n\nKey takeaways\n{takeaways}"
    notifier = NOTIFIERS[platform]

    text = sent_text(platform, notice(summary_text=long_summary))

    assert utf16_length(text) <= notifier.max_message_length
    assert "Takeaway number 0 " in text
    assert "Takeaway number 59 " not in text
    assert "- …" in text
    assert text.splitlines()[1] == "Short overview."
    assert "Watch on YouTube: https://www.youtube.com/watch?v=EXAMPLE_ID1" in text


@pytest.mark.parametrize("platform", NOTIFIERS)
@pytest.mark.parametrize("filler", ["word ", "新加坡", "😀", "<&>"])
def test_c7_an_overview_too_long_for_one_message_is_cut_and_the_rest_kept(
    platform: str, filler: str
) -> None:
    notifier = NOTIFIERS[platform]
    long_summary = "Overview\n" + filler * 5000 + "\n\nKey takeaways\n- One."

    text = sent_text(
        platform,
        notice(summary_text=long_summary, nt2w_url="https://nt2w.example/videos/EXAMPLE_ID1"),
    )

    assert utf16_length(text) <= notifier.max_message_length
    lines = text.splitlines()
    assert lines[0] == "The Future of AI in Singapore · AI Technology"
    assert lines[1].endswith("…")
    assert text.endswith("https://nt2w.example/videos/EXAMPLE_ID1")


@pytest.mark.parametrize("platform", NOTIFIERS)
def test_wi033_c6_an_earlier_videos_first_lines_stay_when_the_overview_is_cut(
    platform: str,
) -> None:
    notifier = NOTIFIERS[platform]
    long_summary = "Overview\n" + "word " * 5000

    text = sent_text(platform, notice(kind=DeliveryKind.HISTORICAL, summary_text=long_summary))

    assert utf16_length(text) <= notifier.max_message_length
    lines = text.splitlines()
    assert lines[0] == "Earlier video, published 7 Dec 2026"
    assert lines[1] == "The Future of AI in Singapore · AI Technology"
    assert lines[2].endswith("…")
    assert text.endswith(MORE_IN_NT2W)


def test_c7_a_very_long_title_is_shortened_so_that_the_message_still_fits() -> None:
    text = sent_text("telegram", notice(title="T" * 10_000, channel_name="C" * 10_000))

    first_line = text.splitlines()[0]
    assert len(first_line) < 400
    assert first_line.endswith("…")
