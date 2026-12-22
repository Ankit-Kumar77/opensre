"""Verify the exact credentials used by a resource read before building its client."""

from contextlib import closing
from typing import Any

import boto3
from botocore.config import Config

from integrations.aws.diagnostic_scope import DiagnosticScope
from integrations.aws.env import base_session


def verified_client(scope: DiagnosticScope) -> Any:
    auth = scope.auth
    # The installed botocore stubs omit the SDK endpoint override safeguard.
    options = Config(  # type: ignore[call-arg]
        connect_timeout=3,
        read_timeout=5,
        retries={"total_max_attempts": 2, "mode": "standard"},
        ignore_configured_endpoint_urls=True,
    )
    if auth.role_arn:
        base = base_session(region=auth.region)
        args = {"RoleArn": auth.role_arn, "RoleSessionName": "OpenSREDiagnostics"}
        if auth.external_id:
            args["ExternalId"] = auth.external_id
        with closing(base.client("sts", region_name=auth.region, config=options)) as sts:
            assumed = sts.assume_role(**args)["Credentials"]
        key, secret, token = (
            assumed["AccessKeyId"],
            assumed["SecretAccessKey"],
            assumed["SessionToken"],
        )
        if not token:
            raise ValueError("Incomplete role credentials.")
    elif auth.credentials:
        key = auth.credentials.access_key_id
        secret = auth.credentials.secret_access_key
        token = auth.credentials.session_token or None
    else:
        raise ValueError("Missing AWS credentials.")
    if not key or not secret:
        raise ValueError("Incomplete credentials.")
    session = boto3.session.Session(
        aws_access_key_id=key,
        aws_secret_access_key=secret,
        aws_session_token=token,
        region_name=auth.region,
    )
    with closing(session.client("sts", region_name=auth.region, config=options)) as sts:
        if sts.get_caller_identity().get("Account") != scope.account:
            raise PermissionError("AWS account mismatch.")
    # Service names come from the validated diagnostic policy.
    return session.client(scope.kind, region_name=auth.region, config=options)  # type: ignore[call-overload]
