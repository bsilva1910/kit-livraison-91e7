"""The time of Paris in the image (consigne du 29/10/2026: on IA Project Hub, a zip dropped at 17:56 was shown at 16:56, the
container ran in UTC). The rule is written in the image, read without any file of time zones."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
IMAGES = [image for image in ("Dockerfile", "docker/demo/Dockerfile") if (ROOT / image).is_file()]


@pytest.mark.exigence("EX-050")
@pytest.mark.skipif(not hasattr(time, "tzset"), reason="time.tzset is Unix only, like the server")
@pytest.mark.parametrize("image", IMAGES)
def test_the_image_tells_the_time_of_paris_summer_and_winter(image: str, monkeypatch: pytest.MonkeyPatch) -> None:
    rule = next(
        word.split("=", 1)[1]
        for line in (ROOT / image).read_text(encoding="utf-8").splitlines()
        for word in line.split()
        if word.startswith("TZ=")
    )

    def paris(utc: str) -> str:
        return datetime.fromtimestamp(datetime.fromisoformat(utc).replace(tzinfo=UTC).timestamp()).strftime("%H:%M")

    monkeypatch.setenv("TZ", rule)
    time.tzset()
    try:  # winter, summer, and the change of the last Sunday of March
        assert [paris(x) for x in ("2026-10-29T16:56:00", "2026-07-01T10:00:00", "2026-03-29T00:59:00", "2026-03-29T01:00:00")] == [
            "17:56",
            "12:00",
            "01:59",
            "03:00",
        ]
    finally:
        monkeypatch.undo()
        time.tzset()
