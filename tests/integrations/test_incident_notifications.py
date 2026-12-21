"""Exercise fixed destinations with offline Slack and SMTP transports."""

import ssl
from http import HTTPStatus
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from integrations import slack, smtp
from integrations.slack import delivery as slack_delivery
from integrations.smtp import delivery as smtp_delivery


def test_fixed_destination_tls_and_redirect_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    config = {
        "host": "mail.invalid",
        "from_address": "operator@example.invalid",
        "default_to": "team@example.invalid",
    }
    for invalid in (dict(config, security="none"), dict(config, default_to="")):
        with pytest.raises(ValueError):
            smtp.incident_notice_sender(invalid)
    client = Mock()
    monkeypatch.setattr(smtp_delivery.smtplib, "SMTP", Mock(return_value=client))
    email = smtp.incident_notice_sender(config)
    config["default_to"] = "elsewhere@example.invalid"
    assert email("Receipt")
    context = client.starttls.call_args.kwargs["context"]
    assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
    assert client.send_message.call_args.args[0]["To"] == "team@example.invalid"
    with pytest.raises(ValueError):
        slack.incident_notice_sender({"webhook_url": "https://example.invalid/"})
    post = Mock(return_value=SimpleNamespace(ok=True, status_code=HTTPStatus.TEMPORARY_REDIRECT))
    monkeypatch.setattr(slack_delivery, "post_json", post)
    send = slack.incident_notice_sender(
        {"webhook_url": "https://hooks.slack.com/services/test-only"}
    )
    assert not send("Receipt")
    assert post.call_args.kwargs["follow_redirects"] is False
