"""Targeted control-plane checks. Never forward raw SDK records or free-form messages."""

import re
from collections import Counter
from typing import Any

from integrations.aws.diagnostic_scope import DiagnosticScope


def token(value: object) -> str:
    return (
        value
        if isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_.:-]{1,96}", value)
        else "unknown"
    )


def _one(rows: list[dict[str, Any]], field: str, target: str) -> dict[str, Any]:
    if len(rows) != 1 or rows[0][field] != target:
        raise ValueError("Unexpected AWS result scope.")
    return rows[0]


def _ec2(client: Any, target: str) -> dict[str, Any]:
    result = client.describe_instance_status(InstanceIds=[target], IncludeAllInstances=True)
    row = _one(result["InstanceStatuses"], "InstanceId", target)
    return {
        "state": token(row["InstanceState"]["Name"]),
        "system": token(row.get("SystemStatus", {}).get("Status")),
        "instance": token(row.get("InstanceStatus", {}).get("Status")),
        "scheduled_events": [token(e.get("Code")) for e in row.get("Events", [])[:10]],
        "events_omitted": max(0, len(row.get("Events", [])) - 10),
    }


def _eks(client: Any, target: str) -> dict[str, Any]:
    cluster = client.describe_cluster(name=target)["cluster"]
    if cluster["name"] != target:
        raise ValueError
    issues = cluster.get("health", {}).get("issues", [])
    return {
        "control_plane": token(cluster["status"]),
        "version": token(cluster.get("version")),
        "issue_codes": [token(item.get("code")) for item in issues[:10]],
        "issues_omitted": max(0, len(issues) - 10),
    }


def _rds(client: Any, target: str) -> dict[str, Any]:
    result = client.describe_db_instances(DBInstanceIdentifier=target)
    row = _one(result["DBInstances"], "DBInstanceIdentifier", target)
    return {
        "state": token(row["DBInstanceStatus"]),
        "engine": token(row.get("Engine")),
        "pending_modifications": len(row.get("PendingModifiedValues", {})),
        "replica_statuses": [token(item.get("Status")) for item in row.get("StatusInfos", [])[:10]],
    }


def _elb(client: Any, target: str) -> dict[str, Any]:
    rows = client.describe_target_health(TargetGroupArn=target)["TargetHealthDescriptions"]
    states = Counter(token(r["TargetHealth"]["State"]) for r in rows)
    reasons = Counter(
        token(r["TargetHealth"]["Reason"]) for r in rows if r["TargetHealth"].get("Reason")
    )
    return {"registered": len(rows), "states": dict(states), "reasons": dict(reasons)}


def _scaling(client: Any, target: str) -> dict[str, Any]:
    response = client.describe_auto_scaling_groups(AutoScalingGroupNames=[target])
    group = _one(response["AutoScalingGroups"], "AutoScalingGroupName", target)
    members = group["Instances"]
    return {
        "minimum": int(group["MinSize"]),
        "maximum": int(group["MaxSize"]),
        "desired_capacity": int(group["DesiredCapacity"]),
        "capacity_unit": token(group.get("DesiredCapacityType", "units")),
        "members": len(members),
        "lifecycle": dict(Counter(token(m["LifecycleState"]) for m in members)),
        "health": dict(Counter(token(m["HealthStatus"]) for m in members)),
        "suspended_processes": [
            token(s["ProcessName"]) for s in group.get("SuspendedProcesses", [])[:20]
        ],
    }


_READERS = {"ec2": _ec2, "eks": _eks, "rds": _rds, "elbv2": _elb, "autoscaling": _scaling}


def health(client: Any, scope: DiagnosticScope) -> dict[str, Any]:
    result = _READERS[scope.kind](client, scope.target)
    return {
        "health": result,
        "partial": bool(result.get("events_omitted") or result.get("issues_omitted")),
    }
