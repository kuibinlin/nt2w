"""WI-016 C3: what a user types for a destination is checked before anything is saved or sent.

Only the platforms' own HTTPS hosts, in their exact shapes, are accepted;
every refusal names the field and never repeats what was typed.
"""

import pytest

from nt2w.notifications.notifier import InvalidDestination
from nt2w.notifications.platforms import Platform, notifier_for

# Made-up credentials in each platform's format.
BOT_TOKEN = "123456789:AAExampleExampleExampleExample_-123"
SLACK_URL = "https://hooks.slack.com/services/T0EXAMPLE1/B0EXAMPLE2/abcdefghijklmnopqrstuvwx"
GOOGLE_CHAT_URL = (
    "https://chat.googleapis.com/v1/spaces/AAAAexample1/messages"
    "?key=AIzaExampleKey-_0123456789&token=exampleToken-_0123456789%3D"
)


def refusal(platform: Platform, fields: dict[str, str]) -> dict[str, str]:
    with pytest.raises(InvalidDestination) as raised:
        notifier_for(platform, fields)
    return raised.value.errors


# Accepted forms


def test_c3_a_telegram_bot_token_and_a_numeric_or_named_chat_are_accepted() -> None:
    for chat_id in ("-1001234567890", "123456789", "@example_channel"):
        notifier = notifier_for(Platform.TELEGRAM, {"bot_token": BOT_TOKEN, "chat_id": chat_id})
        assert notifier.credentials() == {"bot_token": BOT_TOKEN, "chat_id": chat_id}


def test_c3_webhook_urls_are_accepted_with_surrounding_space_and_any_letter_case_in_the_host() -> (
    None
):
    slack = notifier_for(
        Platform.SLACK,
        {"webhook_url": f"  {SLACK_URL.replace('hooks.slack.com', 'Hooks.Slack.COM')}\n"},
    )
    google_chat = notifier_for(Platform.GOOGLE_CHAT, {"webhook_url": GOOGLE_CHAT_URL})

    # Rebuilt from their parts by us; the host is always the platform's, in lower case.
    assert slack.credentials() == {"webhook_url": SLACK_URL}
    assert google_chat.credentials() == {"webhook_url": GOOGLE_CHAT_URL}


# Hostile webhook URLs: other hosts, tricks with the address, wrong shapes

HOSTILE_SLACK_URLS = [
    "http://hooks.slack.com/services/T0EXAMPLE1/B0EXAMPLE2/abcdefghijklmnopqrstuvwx",
    "https://hooks.slack.com.evil.example/services/T0EXAMPLE1/B0EXAMPLE2/abcdefghijklmnopqrstuvwx",
    "https://evil.example/services/T0EXAMPLE1/B0EXAMPLE2/abcdefghijklmnopqrstuvwx",
    "https://hooks.slack.com@evil.example/services/T0EXAMPLE1/B0EXAMPLE2/abcdefghijklmnopqrstuvwx",
    "https://user:password@hooks.slack.com/services/T0EXAMPLE1/B0EXAMPLE2/abcdefghijklmnopqrstuvwx",
    "https://evil.example#@hooks.slack.com/services/T0EXAMPLE1/B0EXAMPLE2/abcdefghijklmnopqrstuvwx",
    "https://evil.example\\@hooks.slack.com/services/T0EXAMPLE1/B0EXAMPLE2/abcdefghijklmnopqrstuvwx",
    "https://hooks.slack.com:8443/services/T0EXAMPLE1/B0EXAMPLE2/abcdefghijklmnopqrstuvwx",
    "https://hooks.slack.com:443/services/T0EXAMPLE1/B0EXAMPLE2/abcdefghijklmnopqrstuvwx",
    "https://hooks.slack.com./services/T0EXAMPLE1/B0EXAMPLE2/abcdefghijklmnopqrstuvwx",
    "https://127.0.0.1/services/T0EXAMPLE1/B0EXAMPLE2/abcdefghijklmnopqrstuvwx",
    "https://[::1]/services/T0EXAMPLE1/B0EXAMPLE2/abcdefghijklmnopqrstuvwx",
    "https://2130706433/services/T0EXAMPLE1/B0EXAMPLE2/abcdefghijklmnopqrstuvwx",
    "https://169.254.169.254/services/T0EXAMPLE1/B0EXAMPLE2/abcdefghijklmnopqrstuvwx",
    "https://localhost/services/T0EXAMPLE1/B0EXAMPLE2/abcdefghijklmnopqrstuvwx",
    # Look-alikes: a Cyrillic "а", a full-width stop, and the IDNA form of a look-alike.
    "https://hooks.slаck.com/services/T0EXAMPLE1/B0EXAMPLE2/abcdefghijklmnopqrstuvwx",
    "https://hooks.slack。com/services/T0EXAMPLE1/B0EXAMPLE2/abcdefghijklmnopqrstuvwx",
    "https://hooks.xn--slck-5qd.com/services/T0EXAMPLE1/B0EXAMPLE2/abcdefghijklmnopqrstuvwx",
    # The right host, but not an incoming webhook's path, or more than one.
    "https://hooks.slack.com/services/T0EXAMPLE1/B0EXAMPLE2/abcdefghijklmnopqrstuvwx/extra",
    "https://hooks.slack.com/services/T0EXAMPLE1/B0EXAMPLE2/../../api/evil",
    "https://hooks.slack.com/services/T0EXAMPLE1/B0EXAMPLE2/%2e%2e%2fevil",
    "https://hooks.slack.com/services/T0EXAMPLE1/B0EXAMPLE2/abcdefghijklmnopqrstuvwx?redirect=https://evil.example",
    "https://hooks.slack.com/services/T0EXAMPLE1/B0EXAMPLE2/abcdefghijklmnopqrstuvwx#fragment",
    "https://hooks.slack.com/workflows/T0EXAMPLE1/A0EXAMPLE2/1234/abcdefghijklmnopqrstuvwx",
    "https://hooks.slack.com/services/T0EXAMPLE1/B0EXAMPLE2/abc\tdefghijklmnopqrstuvwx",
    "https://hooks.slack.com/services/T0EXAMPLE1/B0EXAMPLE2/abc\x00defghijklmnopqrstuvwx",
    "https://hooks.slack.com/services/T0EXAMPLE1/B0EXAMPLE2/" + "a" * 2000,
    "hooks.slack.com/services/T0EXAMPLE1/B0EXAMPLE2/abcdefghijklmnopqrstuvwx",
    "//hooks.slack.com/services/T0EXAMPLE1/B0EXAMPLE2/abcdefghijklmnopqrstuvwx",
    "file:///etc/passwd",
    "javascript:alert(1)",
    GOOGLE_CHAT_URL,
    "",
]


@pytest.mark.parametrize("url", HOSTILE_SLACK_URLS)
def test_c3_a_slack_webhook_url_off_the_platforms_host_or_shape_is_refused(url: str) -> None:
    errors = refusal(Platform.SLACK, {"webhook_url": url})

    assert list(errors) == ["webhook_url"]
    if url.strip():
        assert url.strip() not in errors["webhook_url"]


@pytest.mark.parametrize(
    ("platform", "name", "starts"),
    [
        (Platform.SLACK, "Slack", "https://hooks.slack.com/services/"),
        (Platform.GOOGLE_CHAT, "Google Chat", "https://chat.googleapis.com/"),
    ],
)
def test_wi037_c6_a_url_on_another_host_is_refused_naming_the_start_the_form_shows(
    platform: Platform, name: str, starts: str
) -> None:
    errors = refusal(platform, {"webhook_url": "https://example.org/hook"})

    # The form's hint says the same: "It starts with <starts>".
    assert errors["webhook_url"] == (f"Only {name} webhook URLs starting {starts} are accepted.")


HOSTILE_GOOGLE_CHAT_URLS = [
    GOOGLE_CHAT_URL.replace("https://", "http://"),
    GOOGLE_CHAT_URL.replace("chat.googleapis.com", "chat.googleapis.com.evil.example"),
    GOOGLE_CHAT_URL.replace("chat.googleapis.com", "evil.example"),
    GOOGLE_CHAT_URL.replace("chat.googleapis.com", "chat.googleapis.com@evil.example"),
    GOOGLE_CHAT_URL.replace("chat.googleapis.com", "chat.googleapis.com:8080"),
    GOOGLE_CHAT_URL.replace("chat.googleapis.com", "www.googleapis.com"),
    GOOGLE_CHAT_URL.replace("chat.googleapis.com", "chat.googleapis.com​"),
    GOOGLE_CHAT_URL.replace("chat.googleapis.com", "10.0.0.1"),
    GOOGLE_CHAT_URL.replace("/messages", "/messages/../../evil"),
    GOOGLE_CHAT_URL.replace("/v1/spaces/", "/v1/users/"),
    GOOGLE_CHAT_URL + "&url=https://evil.example",
    GOOGLE_CHAT_URL + "&token=second",
    GOOGLE_CHAT_URL.split("&token=")[0],
    "https://chat.googleapis.com/v1/spaces/AAAAexample1/messages",
    SLACK_URL,
]


@pytest.mark.parametrize("url", HOSTILE_GOOGLE_CHAT_URLS)
def test_c3_a_google_chat_webhook_url_off_the_platforms_host_or_shape_is_refused(url: str) -> None:
    errors = refusal(Platform.GOOGLE_CHAT, {"webhook_url": url})

    assert list(errors) == ["webhook_url"]
    assert url not in errors["webhook_url"]


@pytest.mark.parametrize(
    "bot_token",
    [
        "",
        "not a token",
        "123456789:short",
        "123456789:AAExampleExampleExampleExample_-123/../../evil",
        "123456789:AAExampleExampleExampleExample_-123?x=1",
        "123456789:AAExampleExampleExampleExample_-123#",
        "123456789:AAExampleExampleExampleExample%2F123",
        "abc:AAExampleExampleExampleExample_-123",
        "123456789:AAExampleExampleExampleExample_-12３",
        "@evil.example:AAExampleExampleExampleExample_-123",
    ],
)
def test_c3_a_telegram_bot_token_not_in_telegrams_format_is_refused(bot_token: str) -> None:
    errors = refusal(Platform.TELEGRAM, {"bot_token": bot_token, "chat_id": "-1001234567890"})

    assert list(errors) == ["bot_token"]
    if bot_token:
        assert bot_token not in errors["bot_token"]


@pytest.mark.parametrize(
    "chat_id", ["", "--100", "12a", "@a", "@bad-name", "@" + "a" * 40, "1" * 30, "chat"]
)
def test_c3_a_telegram_chat_id_that_is_neither_a_number_nor_a_public_name_is_refused(
    chat_id: str,
) -> None:
    errors = refusal(Platform.TELEGRAM, {"bot_token": BOT_TOKEN, "chat_id": chat_id})

    assert list(errors) == ["chat_id"]


def test_c3_missing_and_unexpected_fields_are_refused_without_naming_the_unexpected_one() -> None:
    assert refusal(Platform.TELEGRAM, {"bot_token": BOT_TOKEN}) == {"chat_id": "Enter the chat ID."}
    errors = refusal(Platform.SLACK, {"webhook_url": SLACK_URL, "https://evil.example": "x"})
    assert list(errors) == ["fields"]
    assert "evil" not in errors["fields"]


def test_c3_every_problem_with_a_telegram_destination_is_reported_at_once() -> None:
    assert set(refusal(Platform.TELEGRAM, {"bot_token": "x", "chat_id": "y"})) == {
        "bot_token",
        "chat_id",
    }


def test_c2_the_hint_shows_only_the_last_four_characters_of_the_secret() -> None:
    telegram = notifier_for(
        Platform.TELEGRAM, {"bot_token": BOT_TOKEN, "chat_id": "-1001234567890"}
    )
    slack = notifier_for(Platform.SLACK, {"webhook_url": SLACK_URL})
    google_chat = notifier_for(Platform.GOOGLE_CHAT, {"webhook_url": GOOGLE_CHAT_URL})

    assert telegram.hint() == "Chat -1001234567890, bot token ending …-123"
    assert slack.hint() == "Webhook ending …uvwx"
    assert google_chat.hint() == "Space AAAAexample1, webhook ending …789="
    for notifier, secret in (
        (telegram, BOT_TOKEN.split(":")[1]),
        (slack, "abcdefghijklmnopqrstuvwx"),
        (google_chat, "exampleToken-_0123456789="),
    ):
        assert secret[:-4] not in notifier.hint()
