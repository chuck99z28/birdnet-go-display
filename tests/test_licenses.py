"""License filtering for Xeno-canto and Wikimedia Commons."""

from __future__ import annotations

from birdnet_go_display.licenses import is_allowed_license, is_nd_license, normalize_license
from birdnet_go_display.songs import filter_commons_files, filter_xenocanto_recordings


def test_nd_licenses_are_rejected() -> None:
    assert is_nd_license("https://creativecommons.org/licenses/by-nd/4.0/")
    assert is_nd_license("CC BY-NC-ND 4.0")
    assert is_allowed_license("https://creativecommons.org/licenses/by-nd/4.0/") is False
    assert is_allowed_license("CC BY-NC-ND 4.0") is False


def test_allowed_families_are_accepted() -> None:
    assert normalize_license("https://creativecommons.org/licenses/by-nc-sa/4.0/") == "CC BY-NC-SA"
    assert is_allowed_license("https://creativecommons.org/licenses/by/4.0/")
    assert is_allowed_license("CC BY-SA 4.0")
    assert is_allowed_license("CC0")
    assert is_allowed_license("Public Domain")
    assert is_allowed_license("CC BY-NC 3.0")


def test_xenocanto_filter_drops_nd_and_unknown() -> None:
    recordings = [
        {"id": "1", "lic": "https://creativecommons.org/licenses/by-nc-sa/4.0/"},
        {"id": "2", "lic": "https://creativecommons.org/licenses/by-nd/4.0/"},
        {"id": "3", "lic": "https://creativecommons.org/licenses/by-nc-nd/4.0/"},
        {"id": "4", "lic": ""},
    ]
    kept = filter_xenocanto_recordings(recordings)
    assert [item["id"] for item in kept] == ["1"]


def test_commons_filter_keeps_only_safe_licenses() -> None:
    pages = [
        {
            "title": "File:safe.ogg",
            "imageinfo": [{"extmetadata": {"LicenseShortName": {"value": "CC BY-SA 4.0"}}}],
        },
        {
            "title": "File:nd.ogg",
            "imageinfo": [{"extmetadata": {"LicenseShortName": {"value": "CC BY-ND 4.0"}}}],
        },
    ]
    kept = filter_commons_files(pages)
    assert [page["title"] for page in kept] == ["File:safe.ogg"]
