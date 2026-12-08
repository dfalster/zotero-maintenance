"""Options that carry a value the code branches on: a count and a launchd schedule."""

from __future__ import annotations

import pytest

from zotero_maintenance import cli


@pytest.mark.parametrize("command", ["find-dois", "fill-dates", "fill-metadata", "fill-abstracts"])
def test_limit_must_be_a_positive_number(command):
    p = cli.build_parser()
    # `--limit 0` used to read as "no limit" and process the whole library; a negative value
    # sliced the list from the wrong end.
    for bad in ("0", "-2", "abc"):
        with pytest.raises(SystemExit):
            p.parse_args([command, "--limit", bad])
    assert p.parse_args([command, "--limit", "3"]).limit == 3
    assert p.parse_args([command]).limit is None


def test_schedule_refuses_a_day_or_hour_launchd_would_never_fire_on():
    p = cli.build_parser()
    for bad in (["--weekday", "7"], ["--weekday", "-1"], ["--hour", "24"], ["--hour", "-1"]):
        with pytest.raises(SystemExit):
            p.parse_args(["schedule", "install", *bad])
    args = p.parse_args(["schedule", "install", "--weekday", "5", "--hour", "7"])
    assert (args.weekday, args.hour) == (5, 7)
    defaults = p.parse_args(["schedule", "status"])
    assert (defaults.weekday, defaults.hour) == (0, 7)
