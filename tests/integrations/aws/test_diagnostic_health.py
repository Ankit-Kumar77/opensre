"""Check exact service parameters and bounded evidence with local SDK stubs."""

import json
from datetime import UTC, datetime
from typing import Any
from unittest.mock import patch

import boto3
import pytest
from botocore.stub import Stubber

from config.constants.aws import AWS_DIAGNOSTICS_ENV
from integrations.aws.diagnostic_scope import DiagnosticScope
from integrations.aws.diagnostics import read

_REGION = "us-west-2"
_ACCOUNT = "123456789012"
_GROUP = f"arn:aws:elasticloadbalancing:{_REGION}:{_ACCOUNT}:targetgroup/api/0123456789abcdef"


@pytest.mark.parametrize(
    ("kind", "target", "operation", "params", "payload", "expected"),
    [
        (
            "ec2",
            "i-01234567",
            "describe_instance_status",
            {"InstanceIds": ["i-01234567"], "IncludeAllInstances": True},
            {
                "InstanceStatuses": [
                    {
                        "InstanceId": "i-01234567",
                        "InstanceState": {"Name": "running"},
                        "InstanceStatus": {"Status": "impaired"},
                        "Events": [{"Code": "instance-reboot", "Description": "private"}],
                    }
                ]
            },
            ("instance", "impaired"),
        ),
        (
            "eks",
            "api",
            "describe_cluster",
            {"name": "api"},
            {
                "cluster": {
                    "name": "api",
                    "status": "ACTIVE",
                    "endpoint": "private",
                    "health": {"issues": [{"code": "AccessDenied", "message": "private"}]},
                }
            },
            ("issue_codes", ["AccessDenied"]),
        ),
        (
            "rds",
            "db",
            "describe_db_instances",
            {"DBInstanceIdentifier": "db"},
            {
                "DBInstances": [
                    {
                        "DBInstanceIdentifier": "db",
                        "DBInstanceStatus": "modifying",
                        "MasterUsername": "private",
                        "PendingModifiedValues": {"MasterUserPassword": "private"},
                    }
                ]
            },
            ("pending_modifications", 1),
        ),
        (
            "elbv2",
            _GROUP,
            "describe_target_health",
            {"TargetGroupArn": _GROUP},
            {
                "TargetHealthDescriptions": [
                    {
                        "Target": {"Id": "private"},
                        "TargetHealth": {
                            "State": "unhealthy",
                            "Reason": "Target.Timeout",
                            "Description": "private",
                        },
                    }
                ]
            },
            ("states", {"unhealthy": 1}),
        ),
        (
            "autoscaling",
            "api",
            "describe_auto_scaling_groups",
            {"AutoScalingGroupNames": ["api"]},
            {
                "AutoScalingGroups": [
                    {
                        "AutoScalingGroupName": "api",
                        "MinSize": 1,
                        "MaxSize": 4,
                        "DesiredCapacity": 2,
                        "DefaultCooldown": 300,
                        "AvailabilityZones": ["private"],
                        "HealthCheckType": "EC2",
                        "CreatedTime": datetime.now(UTC),
                        "Instances": [
                            {
                                "InstanceId": "private",
                                "AvailabilityZone": "private",
                                "LifecycleState": "Pending",
                                "HealthStatus": "Healthy",
                                "ProtectedFromScaleIn": False,
                            }
                        ],
                    }
                ]
            },
            ("lifecycle", {"Pending": 1}),
        ),
    ],
)
def test_scoped_health(
    kind: str,
    target: str,
    operation: str,
    params: dict[str, Any],
    payload: dict[str, Any],
    expected: tuple[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        AWS_DIAGNOSTICS_ENV,
        json.dumps({"account": _ACCOUNT, "region": _REGION, "targets": {kind: target}}),
    )
    scope = DiagnosticScope.resolve(
        {
            "region": _REGION,
            "credentials": {"access_key_id": "fixture", "secret_access_key": "private"},
        },
        kind,
    )
    assert scope
    client = boto3.session.Session(
        aws_access_key_id="fixture", aws_secret_access_key="private", region_name=_REGION
    ).client(kind)
    with (
        Stubber(client) as stub,
        patch("integrations.aws.diagnostics.verified_client", return_value=client),
    ):
        stub.add_response(operation, payload, params)
        result = read(scope)
        assert result["health"][expected[0]] == expected[1] and "private" not in str(result)
        stub.assert_no_pending_responses()
