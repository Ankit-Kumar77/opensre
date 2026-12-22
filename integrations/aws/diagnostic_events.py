"""CloudWatch alarm state and bounded CloudTrail management events."""

from datetime import UTC, datetime, timedelta
from typing import Any

from integrations.aws.diagnostic_health import token
from integrations.aws.diagnostic_scope import DiagnosticScope


def _time(value: object) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError("Missing UTC timestamp.")
    return value.astimezone(UTC)


def alarm(client: Any, scope: DiagnosticScope) -> dict[str, Any]:
    result = client.describe_alarms(AlarmNames=[scope.target], AlarmTypes=["MetricAlarm"])
    rows = result["MetricAlarms"]
    if len(rows) != 1 or rows[0]["AlarmName"] != scope.target:
        raise ValueError("Metric alarm not found.")
    item = rows[0]
    observation: dict[str, Any] = {"state": token(item["StateValue"])}
    if scope.service:
        observation["service"] = scope.service
    if "StateTransitionedTimestamp" in item:
        observation["transition_utc"] = _time(item["StateTransitionedTimestamp"]).isoformat()
    if "StateUpdatedTimestamp" in item:
        observation["updated_utc"] = _time(item["StateUpdatedTimestamp"]).isoformat()
    return {"aws_alarm": observation}


def trail(client: Any, scope: DiagnosticScope, since: str, until: str) -> dict[str, Any]:
    end = _time(datetime.fromisoformat(until)) if until else datetime.now(UTC)
    start = _time(datetime.fromisoformat(since)) if since else end - timedelta(minutes=30)
    if not timedelta(0) < end - start <= timedelta(days=90):
        raise ValueError("Invalid event window.")
    result = client.lookup_events(
        LookupAttributes=[{"AttributeKey": "ResourceName", "AttributeValue": scope.target}],
        StartTime=start,
        EndTime=end,
        MaxResults=50,
    )
    rows = []
    partial = False
    for item in result["Events"][:50]:
        if not any(r.get("ResourceName") == scope.target for r in item.get("Resources", [])):
            partial = True
            continue
        at = _time(item["EventTime"])
        if not start <= at <= end:
            partial = True
            continue
        access = str(item.get("ReadOnly", "")).lower()
        if access == "true":
            continue
        row = {
            "at": at.isoformat(),
            "action": token(item["EventName"]),
            "origin": token(item.get("EventSource")),
            "access": "write" if access == "false" else "unknown",
        }
        if scope.service:
            row["service"] = scope.service
        rows.append(row)
    truncated = bool(result.get("NextToken")) or len(result["Events"]) > 50
    return {
        "aws_activity": rows,
        "coverage": {
            "examined": min(50, len(result["Events"])),
            "returned": len(rows),
            "more": truncated,
        },
        "partial": partial,
        "truncated": truncated,
        "start": start.isoformat(),
        "end": end.isoformat(),
    }
