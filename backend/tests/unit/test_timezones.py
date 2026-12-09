"""Which time zones a user may choose (WI-021 C2), against a tz database made for the test.

The machine's own tz database cannot show the rule everywhere: macOS still
ships old aliases such as "Singapore", while Debian 13 and Ubuntu 24.04 have
dropped them. Here Asia/Singapore is a current zone, and its alias loads too.
"""

from collections.abc import Iterator
from pathlib import Path
from zoneinfo import TZPATH, ZoneInfo, reset_tzpath

import pytest

from nt2w.accounts import timezones

ONLY_SINGAPORE_IS_CURRENT = "# country\tcoordinates\tzone\nSG\t+0117+10351\tAsia/Singapore\n"


def real_zone_file(name: str) -> Path:
    return next(file for directory in TZPATH if (file := Path(directory) / name).is_file())


@pytest.fixture
def tz_database_with_an_old_alias(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    copies = {"Asia/Singapore": "Asia/Singapore", "Singapore": "Asia/Singapore", "UTC": "UTC"}
    for name, source in copies.items():
        zone = tmp_path / name
        zone.parent.mkdir(exist_ok=True)
        zone.write_bytes(real_zone_file(source).read_bytes())
    (tmp_path / "zone.tab").write_text(ONLY_SINGAPORE_IS_CURRENT, encoding="utf-8")

    # The module took its copy of TZPATH when it was imported, and it reads
    # the tz database once per process: point both at the made-up one.
    monkeypatch.setattr(timezones, "TZPATH", (str(tmp_path),))
    timezones._offered.cache_clear()
    reset_tzpath(to=[tmp_path])
    yield
    reset_tzpath()
    timezones._offered.cache_clear()


def test_c2_an_old_alias_is_not_offered_even_though_it_loads(
    tz_database_with_an_old_alias: None,
) -> None:
    assert ZoneInfo.no_cache("Singapore").key == "Singapore"

    assert timezones.offered_timezones() == ["Asia/Singapore", "UTC"]
    assert timezones.is_offered_timezone("Asia/Singapore")
    assert not timezones.is_offered_timezone("Singapore")
