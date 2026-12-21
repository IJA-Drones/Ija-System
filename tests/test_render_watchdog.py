from urllib.error import HTTPError
from unittest.mock import Mock

import pytest

from scripts import render_watchdog


@pytest.fixture
def watchdog(monkeypatch):
    monkeypatch.setenv("WATCHDOG_HEALTH_URL", "https://system.example/healthz")
    monkeypatch.setenv("RENDER_DEPLOY_HOOK_URL", "https://render.example/deploy")
    monkeypatch.setenv("WATCHDOG_RETRIES", "7")
    monkeypatch.setenv("WATCHDOG_RETRY_DELAY_SECONDS", "30")
    probe = Mock()
    deploy = Mock(return_value=True)
    pause = Mock()
    monkeypatch.setattr(render_watchdog, "_request", probe)
    monkeypatch.setattr(render_watchdog, "_trigger_render_deploy", deploy)
    monkeypatch.setattr(render_watchdog.time, "sleep", pause)
    return probe, deploy, pause


def test_wrong_health_endpoint_does_not_trigger_a_deploy(watchdog):
    probe, deploy, pause = watchdog
    probe.side_effect = HTTPError("https://system.example/healthz", 404, "Not Found", None, None)

    assert render_watchdog.main() == 2
    probe.assert_called_once()
    pause.assert_not_called()
    deploy.assert_not_called()


def test_brief_gateway_failure_recovers_without_a_deploy(watchdog):
    probe, deploy, pause = watchdog
    probe.side_effect = [(502, "")] * 5 + [(200, "ok")]

    assert render_watchdog.main() == 0
    assert pause.call_count == 5
    deploy.assert_not_called()


def test_sustained_unavailability_triggers_only_one_deploy(watchdog, monkeypatch):
    probe, deploy, pause = watchdog
    probe.side_effect = [(502, "")] * 7 + [(200, "ok")]
    record = Mock(return_value=True)
    monkeypatch.setattr(render_watchdog, "_record_watchdog_event", record)

    assert render_watchdog.main() == 0
    assert pause.call_count == 6
    deploy.assert_called_once()
    event = record.call_args.args[2]
    assert event["status"] == "redeploy_triggered"
    assert event["failures"] == 7
