"""No live identities or network access for policy and credential tests."""

import json
from contextlib import closing
from unittest.mock import patch

import boto3
import pytest
from botocore.stub import Stubber

from config.constants.aws import AWS_DIAGNOSTICS_ENV
from integrations.aws.diagnostic_scope import DiagnosticScope
from integrations.aws.diagnostic_session import verified_client

_ACCOUNT = "123456789012"
_REGION = "us-west-2"
_POLICY = {"account": _ACCOUNT, "region": _REGION, "targets": {"ec2": "i-0123456789abcdef0"}}
_SOURCE = {
    "region": _REGION,
    "credentials": {
        "access_key_id": "fixture",
        "secret_access_key": "private",
        "session_token": "temporary",
    },
}


def test_policy_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    for raw in (
        "",
        "{}",
        json.dumps({**_POLICY, "region": "us-east-1"}),
        json.dumps({**_POLICY, "targets": {"ec2": "*"}}),
        json.dumps({**_POLICY, "targets": {"ec2": "i-01234567", "unknown": "any"}}),
        json.dumps(_POLICY).replace('{"account"', '{"account":"000000000000","account"'),
    ):
        monkeypatch.setenv(AWS_DIAGNOSTICS_ENV, raw)
        assert DiagnosticScope.resolve(_SOURCE, "ec2") is None
    monkeypatch.setenv(AWS_DIAGNOSTICS_ENV, json.dumps(_POLICY))
    assert DiagnosticScope.resolve(_SOURCE, "rds") is None
    assert DiagnosticScope.resolve({"region": _REGION}, "ec2") is None
    assert (
        DiagnosticScope.resolve(
            {"region": _REGION, "role_arn": "arn:aws:iam::000000000000:role/reader"}, "ec2"
        )
        is None
    )


def test_account_mismatch_stops_before_resource_access(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(AWS_DIAGNOSTICS_ENV, json.dumps(_POLICY))
    scope = DiagnosticScope.resolve(_SOURCE, "ec2")
    assert scope and "private" not in repr(scope)
    with patch("integrations.aws.diagnostic_session.boto3.session.Session") as factory:
        session = factory.return_value
        session.client.return_value.get_caller_identity.return_value = {"Account": "000000000000"}
        with pytest.raises(PermissionError):
            verified_client(scope)
        assert [c.args[0] for c in session.client.call_args_list] == ["sts"]
        assert factory.call_args.kwargs["aws_session_token"] == "temporary"


def test_assumed_credentials_checked_before_use(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(AWS_DIAGNOSTICS_ENV, json.dumps(_POLICY))
    scope = DiagnosticScope.resolve(
        {
            "region": _REGION,
            "role_arn": f"arn:aws:iam::{_ACCOUNT}:role/reader",
            "external_id": "fixture",
        },
        "ec2",
    )
    assert scope
    with (
        patch("integrations.aws.diagnostic_session.base_session") as base,
        patch("integrations.aws.diagnostic_session.boto3.session.Session") as factory,
    ):
        assume = base.return_value.client.return_value.assume_role
        assume.return_value = {
            "Credentials": {
                "AccessKeyId": "assumed",
                "SecretAccessKey": "secret",
                "SessionToken": "tmp",
            }
        }
        session = factory.return_value
        session.client.return_value.get_caller_identity.return_value = {"Account": _ACCOUNT}
        verified_client(scope)
        assert assume.call_args.kwargs["ExternalId"] == "fixture"
        assert factory.call_args.kwargs["aws_access_key_id"] == "assumed"
        assert [c.args[0] for c in session.client.call_args_list] == ["sts", "ec2"]
        assert all(
            c.kwargs["region_name"] == _REGION
            and c.kwargs["config"].ignore_configured_endpoint_urls
            for c in session.client.call_args_list
        )


def test_sdk_lifecycle_and_endpoint_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(AWS_DIAGNOSTICS_ENV, json.dumps(_POLICY))
    monkeypatch.setenv("AWS_ENDPOINT_URL", "https://override.invalid")
    scope = DiagnosticScope.resolve(_SOURCE, "ec2")
    assert scope
    session = boto3.session.Session(
        aws_access_key_id="fixture", aws_secret_access_key="fixture", region_name=_REGION
    )
    create = session.client

    def client(name: str, **kwargs: object) -> object:
        actual = create(name, **kwargs)
        assert "override.invalid" not in actual.meta.endpoint_url
        if name == "sts":
            stub = Stubber(actual)
            stub.add_response("get_caller_identity", {"Account": _ACCOUNT}, {})
            stub.activate()
        return actual

    with (
        patch.object(session, "client", side_effect=client),
        patch("integrations.aws.diagnostic_session.boto3.session.Session", return_value=session),
        closing(verified_client(scope)) as ec2,
    ):
        assert ec2.meta.region_name == _REGION
