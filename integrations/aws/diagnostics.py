"""Perform one verified, explicit read per tool invocation."""

from contextlib import closing
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from integrations.aws.diagnostic_events import alarm, trail
from integrations.aws.diagnostic_health import health
from integrations.aws.diagnostic_scope import DiagnosticScope
from integrations.aws.diagnostic_session import verified_client


def read(scope: DiagnosticScope, *, since: str = "", until: str = "") -> dict[str, Any]:
    try:
        with closing(verified_client(scope)) as client:
            if scope.kind == "cloudwatch":
                observations = alarm(client, scope)
            elif scope.kind == "cloudtrail":
                observations = trail(client, scope, since, until)
            else:
                observations = health(client, scope)
        return {
            "available": True,
            "source": "aws",
            "region": scope.auth.region,
            "kind": scope.kind,
            **observations,
        }
    except PermissionError:
        error = "AWS account check failed. No diagnostic request was made."
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code")
        if code in {"AccessDenied", "AccessDeniedException", "UnauthorizedOperation"}:
            error = "AWS denied access. Check the selected role and diagnostic permissions."
        elif code in {"Throttling", "ThrottlingException", "RequestLimitExceeded"}:
            error = "AWS throttled the diagnostic read."
        else:
            error = "AWS diagnostic unavailable. Check the resource and selected identity."
    except (BotoCoreError, ValueError, TypeError, KeyError, IndexError, AttributeError, OSError):
        error = "AWS diagnostic unavailable. Check connectivity, identity and target scope."
    return {"available": False, "source": "aws", "error": error}
