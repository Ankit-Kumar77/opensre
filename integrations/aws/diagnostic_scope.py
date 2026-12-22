"""Bind one selected AWS source to an explicit account, region and named targets."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any

from config.constants.aws import AWS_DIAGNOSTICS_ENV
from integrations.config_models import AWSIntegrationConfig

_PATTERNS = {
    "ec2": r"i-[0-9a-f]{8}(?:[0-9a-f]{9})?",
    "eks": r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,99}",
    "rds": r"[a-zA-Z][a-zA-Z0-9-]{0,62}",
    "autoscaling": r"[a-zA-Z0-9_.:/+=@-]{1,255}",
    "cloudwatch": r"[a-zA-Z0-9_.:/+=@ -]{1,255}",
    "cloudtrail": r"[a-zA-Z0-9_.:/+=@-]{1,255}",
    "elbv2": r"arn:aws(?:-us-gov|-cn)?:elasticloadbalancing:([a-z0-9-]+):([0-9]{12}):targetgroup/[a-zA-Z0-9-]{1,32}/[0-9a-f]{16}",
}


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    data = dict(pairs)
    if len(pairs) != len(data):
        raise ValueError("Duplicate AWS policy key.")
    return data


@dataclass(frozen=True, slots=True, repr=False)
class DiagnosticScope:
    auth: AWSIntegrationConfig
    account: str
    kind: str
    target: str
    service: str

    @classmethod
    def resolve(cls, source: object, kind: str) -> DiagnosticScope | None:
        """Never use ambient credentials as a substitute for a missing source."""
        raw = os.getenv(AWS_DIAGNOSTICS_ENV, "")
        if not raw or len(raw) > 8192 or not isinstance(source, (dict, AWSIntegrationConfig)):
            return None
        try:
            policy = json.loads(raw, object_pairs_hook=_unique)
            if not isinstance(policy, dict) or policy.keys() - {
                "account",
                "region",
                "targets",
                "service",
            }:
                return None
            account = policy.get("account")
            region = policy.get("region")
            targets = policy.get("targets")
            service = policy.get("service", "")
            if (
                not isinstance(account, str)
                or not re.fullmatch(r"[0-9]{12}", account)
                or not isinstance(region, str)
                or not re.fullmatch(r"[a-z]{2}(?:-[a-z]+){1,3}-[0-9]+", region)
                or not isinstance(service, str)
                or (service and not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.:-]{0,127}", service))
                or not isinstance(targets, dict)
                or kind not in targets
            ):
                return None
            for key, value in targets.items():
                if (
                    key not in _PATTERNS
                    or not isinstance(value, str)
                    or value.strip() != value
                    or not value
                ):
                    return None
                match = re.fullmatch(_PATTERNS[key], value)
                if not match or (key == "elbv2" and match.groups() != (region, account)):
                    return None
                if value.startswith("arn:"):
                    fields = value.split(":", 5)
                    if len(fields) != 6 or fields[4] != account or fields[3] not in ("", region):
                        return None
            auth = (
                source
                if isinstance(source, AWSIntegrationConfig)
                else AWSIntegrationConfig.model_validate(
                    {k: v for k, v in source.items() if k in AWSIntegrationConfig.model_fields}
                )
            )
            if auth.region != region:
                return None
            if auth.role_arn:
                if not re.fullmatch(
                    r"arn:aws(?:-us-gov|-cn)?:iam::" + account + r":role/[\w+=,.@/-]+",
                    auth.role_arn,
                ):
                    return None
            elif (
                not auth.credentials
                or not auth.credentials.access_key_id
                or not auth.credentials.secret_access_key
            ):
                return None
            return cls(auth, account, kind, targets[kind], service)
        except (ValueError, RecursionError):
            return None
