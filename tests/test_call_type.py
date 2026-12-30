"""Optional Call Type stays off by default and degrades without a runtime."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from birdnet_go_display.call_type import CallTypeClassifier, is_alarm_call


def test_call_type_off_by_default(client: TestClient) -> None:
    payload = client.get("/api/admin/config").json()
    assert payload["config"]["call_type_enabled"] is False
    assert payload["call_type"]["enabled"] is False
    snapshot = client.get("/api/display").json()
    cards = snapshot["recent"] + snapshot["special"]
    assert cards
    assert all(card["is_alarm"] is False for card in cards)


def test_classifier_falls_back_without_model(tmp_path: Path) -> None:
    classifier = CallTypeClassifier(tmp_path / "models", tmp_path / "audio")
    status = classifier.ensure_ready(True)
    assert status["enabled"] is True
    assert classifier.classify("Bubo virginianus", "alarm call") == "Alarm"
    assert is_alarm_call("distress") is True
    disabled = classifier.status(False)
    assert disabled["ready"] is False
