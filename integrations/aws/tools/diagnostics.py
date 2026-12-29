"""Read-only tools with operator-supplied authentication and target identity."""

from collections.abc import Sequence
from typing import Any, ClassVar

from core.domain.types.tools import ToolSurface
from core.tool import BaseTool, EvidenceType, SideEffectLevel
from integrations.aws.diagnostic_scope import DiagnosticScope
from integrations.aws.diagnostics import read


class _ScopedRead:
    kind: ClassVar[str]
    requires: ClassVar[Sequence[str]] = ("aws",)
    evidence_type: ClassVar[EvidenceType | None] = EvidenceType.TOPOLOGY
    side_effect_level: ClassVar[SideEffectLevel | None] = SideEffectLevel.READ_ONLY
    injected_params: ClassVar[Sequence[str]] = ("scope",)
    input_schema: ClassVar[dict[str, Any]] = {
        "type": "object",
        "properties": {},
        "required": [],
        "additionalProperties": False,
    }
    outputs: ClassVar[dict[str, str]] = {
        "health": "Bounded health observations for one operator-selected target."
    }

    def is_available(self, sources: dict[str, Any]) -> bool:
        return self.extract_params(sources)["scope"] is not None

    def extract_params(self, sources: dict[str, Any]) -> dict[str, Any]:
        return {"scope": DiagnosticScope.resolve(sources.get("aws"), self.kind)}

    def run(
        self, scope: DiagnosticScope | None = None, since: str = "", until: str = "", **_kwargs: Any
    ) -> dict[str, Any]:
        if not isinstance(scope, DiagnosticScope) or scope.kind != self.kind:
            return {
                "available": False,
                "source": "aws",
                "error": "Check the AWS diagnostic policy and selected instance.",
            }
        return read(scope, since=since, until=until)


class EC2Status(_ScopedRead, BaseTool):
    source = "aws"
    surfaces = (ToolSurface.ACTION, ToolSurface.CHAT)
    name = "aws_ec2_status"
    use_cases = [
        "Check an unreachable instance for failed host or guest checks and scheduled maintenance."
    ]
    kind = "ec2"
    description = "Read the configured EC2 instance state, system and instance status checks and scheduled event codes."


class EKSHealth(_ScopedRead, BaseTool):
    source = "aws"
    surfaces = (ToolSurface.ACTION, ToolSurface.CHAT)
    name = "aws_eks_health"
    use_cases = ["Check control plane issues when Kubernetes API access degrades."]
    kind = "eks"
    description = "Check the selected EKS control plane, Kubernetes version and cluster issue codes. Workloads require separate evidence."


class RDSHealth(_ScopedRead, BaseTool):
    source = "aws"
    surfaces = (ToolSurface.ACTION, ToolSurface.CHAT)
    name = "aws_rds_health"
    use_cases = [
        "Investigate database availability, pending modifications or replica state changes."
    ]
    kind = "rds"
    description = "Check the selected RDS instance status, database engine, pending changes count and replica states."


class TargetHealth(_ScopedRead, BaseTool):
    source = "aws"
    surfaces = (ToolSurface.ACTION, ToolSurface.CHAT)
    name = "aws_target_health"
    use_cases = ["Identify unhealthy load balancer targets and their reported health reasons."]
    kind = "elbv2"
    description = (
        "Count registered targets by health and reason for one selected ELBv2 target group."
    )


class ScalingHealth(_ScopedRead, BaseTool):
    source = "aws"
    surfaces = (ToolSurface.ACTION, ToolSurface.CHAT)
    name = "aws_scaling_health"
    use_cases = ["Investigate a gap between desired Auto Scaling capacity and healthy members."]
    kind = "autoscaling"
    description = "Compare Auto Scaling capacity settings with member lifecycle and health counts. Capacity units may differ from instance counts."


aws_ec2_status = EC2Status()
aws_eks_health = EKSHealth()
aws_rds_health = RDSHealth()
aws_target_health = TargetHealth()
aws_scaling_health = ScalingHealth()


class AlarmState(_ScopedRead, BaseTool):
    source = "aws"
    surfaces = (ToolSurface.ACTION, ToolSurface.CHAT)
    name = "aws_alarm_state"
    use_cases = ["Verify whether the configured CloudWatch alarm is still firing or lacks data."]
    kind = "cloudwatch"
    evidence_type = EvidenceType.EVENTS
    description = "Read the current state of the configured CloudWatch metric alarm. A state update may occur without a transition."
    outputs = {"aws_alarm": "Current state and last transition and update times when provided."}


class ResourceActivity(_ScopedRead, BaseTool):
    source = "aws"
    surfaces = (ToolSurface.ACTION, ToolSurface.CHAT)
    name = "aws_resource_activity"
    use_cases = ["Compare recorded CloudTrail change attempts with the incident timeline."]
    kind = "cloudtrail"
    evidence_type = EvidenceType.EVENTS
    description = (
        "Look up CloudTrail management events for the configured resource name, excluding known read-only events. "
        "Checks the first 50 events in the investigation window or the last 30 minutes in chat. "
        "An API attempt does not establish success, deployment or causality."
    )
    outputs = {
        "aws_activity": "Event names, timestamps and origins.",
        "coverage": "Examined and retained event counts.",
    }


aws_alarm_state = AlarmState()
aws_resource_activity = ResourceActivity()
