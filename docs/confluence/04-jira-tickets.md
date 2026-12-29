# OpenSRE Jira ticket pack

## How to use

These are copy-ready ticket drafts, not Jira issues created in a connected project. Suggested IDs are local references and must be replaced with actual Jira keys. Use the Epic column to create or map epics. Assign owners, sprint and priority in Jira.

Historical entries reconstruct delivered work from the conversation and inspected code. They do not prove that a ticket was previously approved, tested on every platform or deployed. Mark retrospective tickets Done only after attaching the actual commit and acceptance evidence. User-reported EC2 success is operational evidence, not independent production sign-off.

Suggested epics are Foundation, Connectors, Investigation, Automation, Quality, Packaging, Repository, Deployment, Fixes and Documentation. Future items are a backlog.

## Review sequence

- OSRE-037 through OSRE-046 cover the agent, investigation, automation and release enhancements. Check for overlap with the original feature tickets before creating a new issue.
- OSRE-047 through OSRE-054 cover the Windows fixes and targeted verification. Use the [regression summary](README.md#regression-evidence) and [72 test IDs](regression-72.txt) for the review.
- OSRE-034 through OSRE-036 remain open planning items for the parent application, persistent hosting and production acceptance. Record the office commit and staging evidence separately from the source changes.

## Ticket index

| Reference | Epic | Summary | Suggested handling |
| --- | --- | --- | --- |
| OSRE-001 | Foundation | Establish isolated custom development baseline | Retrospective — verify evidence |
| OSRE-002 | Foundation | Remove unused hosted account and web surfaces | Retrospective — verify evidence |
| OSRE-003 | Foundation | Preserve local LLM setup and tool execution | Retrospective — verify evidence |
| OSRE-004 | Connectors | Harden existing diagnostic connectors | Retrospective — verify evidence |
| OSRE-005 | Connectors | Integrate VictoriaMetrics diagnostics | Retrospective — verify evidence |
| OSRE-006 | Connectors | Integrate Aerospike exporter diagnostics | Retrospective — verify evidence |
| OSRE-007 | Connectors | Integrate YugabyteDB metrics diagnostics | Retrospective — verify evidence |
| OSRE-008 | Connectors | Integrate OpenTelemetry collector diagnostics | Retrospective — verify evidence |
| OSRE-009 | Connectors | Integrate Loki diagnostics | Retrospective — verify evidence |
| OSRE-010 | Connectors | Integrate Linux host diagnostics | Retrospective — verify evidence |
| OSRE-011 | Connectors | Integrate DNS diagnostics | Retrospective — verify evidence |
| OSRE-012 | Connectors | Integrate HTTP TCP and TLS diagnostics | Retrospective — verify evidence |
| OSRE-013 | Connectors | Integrate NGINX diagnostics | Retrospective — verify evidence |
| OSRE-014 | Connectors | Integrate Terraform plan diagnostics | Retrospective — verify evidence |
| OSRE-015 | Connectors | Extend AWS diagnostics | Retrospective — verify evidence |
| OSRE-016 | Investigation | Implement hypothesis generation and validation | Retrospective — verify evidence |
| OSRE-017 | Investigation | Implement operator-controlled investigation scope | Retrospective — verify evidence |
| OSRE-018 | Investigation | Build evidence timelines and correlation | Retrospective — verify evidence |
| OSRE-019 | Investigation | Build infrastructure dependency mapping | Retrospective — verify evidence |
| OSRE-020 | Investigation | Implement incident memory and knowledge base | Retrospective — verify evidence |
| OSRE-021 | Automation | Implement opt-in Alertmanager investigations | Retrospective — verify evidence |
| OSRE-022 | Investigation | Implement historical metrics and anomaly checks | Retrospective — verify evidence |
| OSRE-023 | Quality | Strengthen cross-connector intelligence | Retrospective — verify evidence |
| OSRE-024 | Quality | Implement RCA evaluation and review workflow | Retrospective — verify evidence |
| OSRE-025 | Quality | Add incident reporting and remediation verification | Retrospective — verify evidence |
| OSRE-026 | Packaging | Prepare standalone deployment validation | Retrospective — verify evidence |
| OSRE-027 | Repository | Import custom OpenSRE into office repository | Retrospective — verify evidence |
| OSRE-028 | Deployment | Install OpenSRE on RHEL EC2 | Retrospective — verify evidence |
| OSRE-029 | Deployment | Resolve corporate dependency repository access | Retrospective — verify evidence |
| OSRE-030 | Deployment | Validate EC2 LLM and pod RCA | Retrospective — verify evidence |
| OSRE-031 | Fixes | Fix Kubernetes request stalls and source guidance | Retrospective — verify evidence |
| OSRE-032 | Fixes | Fix duplicate Thinking displays and clarify model waits | Retrospective — verify evidence |
| OSRE-033 | Documentation | Publish operational Confluence guides and Jira backlog | Retrospective — verify evidence |
| OSRE-034 | Future | Integrate parent project with an OpenSRE job worker | Backlog |
| OSRE-035 | Future | Deploy and operate a persistent worker service | Backlog |
| OSRE-036 | Future | Complete production acceptance and connector validation | Backlog |
| OSRE-037 | Fixes | Reject unsupported CLI commands and return bounded errors | Ready for evidence review |
| OSRE-038 | Investigation | Discover authorized tools progressively | Ready for evidence review |
| OSRE-039 | Quality | Require independent evidence for root cause decisions | Ready for evidence review |
| OSRE-040 | Investigation | Respect cancellations and preserve the investigation read budget | Ready for evidence review |
| OSRE-041 | Investigation | Map Kubernetes ingress paths to observed workloads | Ready for evidence review |
| OSRE-042 | Investigation | Compare historical metrics across daily and weekly windows | Ready for evidence review |
| OSRE-043 | Investigation | Rank incident memory and enforce recall policy | Ready for evidence review |
| OSRE-044 | Automation | Preview alert groups and measure watcher backlog | Ready for evidence review |
| OSRE-045 | Quality | Compare reviewed outcomes across releases | Ready for evidence review |
| OSRE-046 | Deployment | Validate the installed CLI before enabling a source | Awaiting release evidence |
| OSRE-047 | Fixes | Restore Windows fleet messaging and log ingestion | Ready for evidence review |
| OSRE-048 | Quality | Bound Windows runtime metadata lookup costs | Ready for evidence review |
| OSRE-049 | Quality | Exercise session locks and task persistence across platforms | Ready for evidence review |
| OSRE-050 | Quality | Align CLI and terminal checks with the custom installation | Ready for evidence review |
| OSRE-051 | Connectors | Classify diagnostic error handling and sanitize capacity failures | Ready for evidence review |
| OSRE-052 | Investigation | Expose investigation and incident commands in interactive chat | Ready for evidence review |
| OSRE-053 | Fixes | Stop Windows shell descendants on cancellation and timeout | Ready for evidence review |
| OSRE-054 | Quality | Reproduce and close the 72 reported Windows failures | Ready for evidence review |

## OSRE-001 — Establish isolated custom development baseline

**Issue type** Task

**Epic** Foundation

**Description**

Create opensre-custom from historical commit 1a81e1a1b378ecc9aeb211fcaeecb0f5c93548e4 and preserve upstream history.

**Acceptance criteria**

- Branch ancestry is recorded.
- Custom changes remain isolated.
- Main is unchanged.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-002 — Remove unused hosted account and web surfaces

**Issue type** Task

**Epic** Foundation

**Description**

Remove unnecessary login/signup, gateway and web application paths from standalone CLI while retaining required compatibility code.

**Acceptance criteria**

- Standalone CLI starts without OpenSRE account login.
- LLM files and required compatibility paths remain intact.
- Connector credentials are preserved.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-003 — Preserve local LLM setup and tool execution

**Issue type** Task

**Epic** Foundation

**Description**

Support operator-selected model endpoints and existing interactive shell tools.

**Acceptance criteria**

- Custom OpenAI-compatible setup persists.
- A tool-capable model executes an approved local command.
- Model selection can be changed.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-004 — Harden existing diagnostic connectors

**Issue type** Story

**Epic** Connectors

**Description**

Strengthen read-only defaults, configuration validation, error handling and independent testing.

**Acceptance criteria**

- Unavailable sources return explicit outcomes.
- No credentials are hardcoded.
- Focused failure tests cover changed readers.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-005 — Integrate VictoriaMetrics diagnostics

**Issue type** Story

**Epic** Connectors

**Description**

Provide scoped metrics reading and historical query evidence.

**Acceptance criteria**

- Setup and verification work against a test endpoint.
- Time windows and missing-data outcomes are visible.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-006 — Integrate Aerospike exporter diagnostics

**Issue type** Story

**Epic** Connectors

**Description**

Read Aerospike Prometheus exporter metrics through the native connector framework.

**Acceptance criteria**

- Exporter URL and token are configurable.
- No database write commands run.
- Observations identify available metrics and gaps.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-007 — Integrate YugabyteDB metrics diagnostics

**Issue type** Story

**Epic** Connectors

**Description**

Collect database operational metrics from configured endpoints.

**Acceptance criteria**

- Connection and failure handling are independently testable.
- Evidence does not imply unrestricted SQL access.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-008 — Integrate OpenTelemetry collector diagnostics

**Issue type** Story

**Epic** Connectors

**Description**

Collect collector operational metrics for incident evidence.

**Acceptance criteria**

- Scope and authentication are configurable.
- Documentation distinguishes metrics reading from OTLP ingestion.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-009 — Integrate Loki diagnostics

**Issue type** Story

**Epic** Connectors

**Description**

Add tenant-aware, label-restricted log collection.

**Acceptance criteria**

- Fixed labels are enforced.
- Authentication is preserved.
- Results are bounded and sensitive log content is handled by configured safeguards.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-010 — Integrate Linux host diagnostics

**Issue type** Story

**Epic** Connectors

**Description**

Collect host evidence through Node Exporter.

**Acceptance criteria**

- Exporter configuration is explicit.
- Unsupported metrics remain visible.
- Connector does not claim SSH access.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-011 — Integrate DNS diagnostics

**Issue type** Story

**Epic** Connectors

**Description**

Diagnose configured hostname resolution and expected answers.

**Acceptance criteria**

- Configured resolver and expected answers are honoured.
- No DNS record updates occur.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-012 — Integrate HTTP TCP and TLS diagnostics

**Issue type** Story

**Epic** Connectors

**Description**

Check configured endpoint health, transport and TLS properties.

**Acceptance criteria**

- Targets and pinned addresses are validated.
- Requests are bounded.
- No unrestricted target selection is exposed.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-013 — Integrate NGINX diagnostics

**Issue type** Story

**Epic** Connectors

**Description**

Read NGINX exporter metrics and document separate log access.

**Acceptance criteria**

- Exporter evidence is collected.
- Missing telemetry is explicit.
- Loki access logs require their own setup.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-014 — Integrate Terraform plan diagnostics

**Issue type** Story

**Epic** Connectors

**Description**

Analyse operator-supplied plan JSON for change evidence.

**Acceptance criteria**

- Plan path is configured.
- Output is treated as sensitive.
- No Terraform apply operation runs.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-015 — Extend AWS diagnostics

**Issue type** Story

**Epic** Connectors

**Description**

Expose scoped AWS evidence through existing credential resolution.

**Acceptance criteria**

- Region and credentials are configurable.
- IAM permissions constrain reads.
- No embedded access keys are introduced.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-016 — Implement hypothesis generation and validation

**Issue type** Task

**Epic** Investigation

**Description**

Evaluate candidate causes against collected observations and competing explanations.

**Acceptance criteria**

- Reports cite evidence and counterevidence.
- Insufficient evidence remains inconclusive.
- Repeated observations do not independently establish cause.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-017 — Implement operator-controlled investigation scope

**Issue type** Task

**Epic** Investigation

**Description**

Expose source/tool allowlists, exclusions, read budgets and confirmation.

**Acceptance criteria**

- Denied sources are never queried.
- Exact named instances are enforced.
- Policy applies before model and diagnostic access.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-018 — Build evidence timelines and correlation

**Issue type** Task

**Epic** Investigation

**Description**

Correlate metrics, logs, events and changes using scoped identifiers and timestamps.

**Acceptance criteria**

- Cross-source matching respects time windows and domains.
- Coincidence is not presented as proof.
- Partial evidence is labelled.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-019 — Build infrastructure dependency mapping

**Issue type** Task

**Epic** Investigation

**Description**

Derive resource relationships from collected evidence.

**Acceptance criteria**

- Maps reference evidence.
- Focus stays within selected scope.
- Disabled mapping produces no map.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-020 — Implement incident memory and knowledge base

**Issue type** Task

**Epic** Investigation

**Description**

Save incidents, operator-reviewed outcomes, runbooks and selected recall.

**Acceptance criteria**

- Storage supports search and review.
- Recall is opt-in.
- Source scope is retained.
- Historical notes are not treated as current evidence.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-021 — Implement opt-in Alertmanager investigations

**Issue type** Task

**Epic** Automation

**Description**

Admit matching alerts to bounded investigations with authenticated listener controls.

**Acceptance criteria**

- Matching, authentication, deduplication and retry behaviour are tested.
- Default deployment does not automatically enable a listener.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-022 — Implement historical metrics and anomaly checks

**Issue type** Task

**Epic** Investigation

**Description**

Add day/week comparisons, memory growth, change windows and SLO evidence.

**Acceptance criteria**

- History reads are explicit and budgeted.
- Incomplete samples limit conclusions.
- History-only operation works without the model.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-023 — Strengthen cross-connector intelligence

**Issue type** Task

**Epic** Quality

**Description**

Link compatible evidence across selected services without querying every connector.

**Acceptance criteria**

- Source selection remains under operator control.
- Correlation domains prevent inappropriate joins.
- Reports explain linked observations.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-024 — Implement RCA evaluation and review workflow

**Issue type** Task

**Epic** Quality

**Description**

Provide reviewed incident benchmarks and quality reporting.

**Acceptance criteria**

- Known incidents, healthy controls and incomplete telemetry can be evaluated.
- Incorrect findings can be recorded.
- Scores do not imply universal accuracy.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-025 — Add incident reporting and remediation verification

**Issue type** Task

**Epic** Quality

**Description**

Export incident handoffs and evaluate evidence before and after a change.

**Acceptance criteria**

- Reports preserve uncertainty and evidence references.
- Recommendations are distinct from executed remediation.
- Recovery requires fresh observations.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-026 — Prepare standalone deployment validation

**Issue type** Task

**Epic** Packaging

**Description**

Provide smoke validation and deployment documentation for the custom CLI.

**Acceptance criteria**

- Smoke test runs without real model or infrastructure access.
- Packaging preserves licensing.
- Real-service acceptance remains separate.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-027 — Import custom OpenSRE into office repository

**Issue type** Task

**Epic** Repository

**Description**

Copy source into sigma-sre-utilities/opensre on feat/opensre.

**Acceptance criteria**

- Nested .git, local environments and secrets are excluded.
- Existing office repository content and main are preserved.
- Commit provenance is recorded.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-028 — Install OpenSRE on RHEL EC2

**Issue type** Task

**Epic** Deployment

**Description**

Create a Python 3.12 environment and install dependencies through the approved route.

**Acceptance criteria**

- System Python is preserved.
- pip check and smoke results are recorded.
- Revision and installation user are documented.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-029 — Resolve corporate dependency repository access

**Issue type** Task

**Epic** Deployment

**Description**

Use approved Artifactory configuration after proxy tunnel 403 failures.

**Acceptance criteria**

- Requirements installation completes through approved access.
- No certificate bypass is used to mask proxy rejection.
- Dependency failure logs contain no credentials.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-030 — Validate EC2 LLM and pod RCA

**Issue type** Task

**Epic** Deployment

**Description**

Configure a reachable custom endpoint and validate local cluster diagnostics.

**Acceptance criteria**

- Model tool calling works.
- Approved pod evidence is collected.
- Operator records the observed outcome and deployed revision.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-031 — Fix Kubernetes request stalls and source guidance

**Issue type** Bug

**Epic** Fixes

**Description**

Bound pod list and probe HTTP requests and clarify source-selection errors.

**Acceptance criteria**

- Connection/read timeout parameters are set.
- Named instance errors direct users to preview.
- Credential handling is unchanged.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-032 — Fix duplicate Thinking displays and clarify model waits

**Issue type** Bug

**Epic** Fixes

**Description**

Erase the existing live prompt on busy resize and expose model-step waits.

**Acceptance criteria**

- Resize regressions pass.
- Repainting does not increment model steps.
- Long waits are distinct from tool activity.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-033 — Publish operational Confluence guides and Jira backlog

**Issue type** Task

**Epic** Documentation

**Description**

Document integrations, RHEL installation, complete usage reference and delivery tickets.

**Acceptance criteria**

- Guides match inspected source.
- Deployment claims are distinguished from availability.
- Content is suitable for Confluence and ticket creation.

**Evidence to attach**

Relevant implementation commit or PR, scoped verification results and applicable operator acceptance record. Do not invent dates or validation results.

**Suggested status**

Retrospective draft. Confirm the acceptance evidence before closing.

## OSRE-034 — Integrate parent project with an OpenSRE job worker

**Issue type** Task

**Epic** Future

**Description**

Design a callable investigation interface using scoped CLI execution or an approved service adapter.

**Acceptance criteria**

- Job submit/status/result/cancel contract exists.
- Sources and tools are validated.
- No shell string injection occurs.
- Long jobs have explicit deadlines and concurrency bounds.

**Evidence to attach**

Proposed design, reviewed implementation, scoped tests and deployment acceptance results.

**Suggested status**

Backlog.

## OSRE-035 — Deploy and operate a persistent worker service

**Issue type** Task

**Epic** Future

**Description**

Run the approved worker under systemd or Podman with persistent reports and logs.

**Acceptance criteria**

- Dedicated execution identity, restart behaviour, health checks and shutdown are tested.
- LLM and connector permissions are configured.
- Rollback is exercised.

**Evidence to attach**

Proposed design, reviewed implementation, scoped tests and deployment acceptance results.

**Suggested status**

Backlog.

## OSRE-036 — Complete production acceptance and connector validation

**Issue type** Task

**Epic** Future

**Description**

Validate all required integrations and RCA quality on representative incidents.

**Acceptance criteria**

- Owner records per-connector verification.
- Known incidents and healthy controls are reviewed.
- Broader test failures and gaps are triaged before production sign-off.

**Evidence to attach**

Proposed design, reviewed implementation, scoped tests and deployment acceptance results.

**Suggested status**

Backlog.

## OSRE-037 — Reject unsupported CLI commands and return bounded errors

**Issue type** Bug

**Epic** Fixes

**Description**

Give the agent actionable feedback when it proposes an unavailable command.

**Acceptance criteria**

- Reject invented commands such as `opensre pods` before launch.
- Distinguish a failed command from a successful diagnostic read and bound the returned output.

**Evidence to attach**

Review [663fe8a38](https://github.com/Ankit-Kumar77/opensre/commit/663fe8a38075ade1905b78daa9700520cd94e453), [349d77266](https://github.com/Ankit-Kumar77/opensre/commit/349d772664aa9626b30903ca6abb7ddf3aca8a80). Attach the scoped test output and the acceptance record for the target environment.

**Suggested status**

Ready for evidence review.

## OSRE-038 — Discover authorized tools progressively

**Issue type** Task

**Epic** Investigation

**Description**

Expose relevant diagnostic tools on demand during chat.

**Acceptance criteria**

- Discovery respects the configured source set and loads a bounded page of tools.
- Discovery alone cannot satisfy a request for evidence. An unavailable call prompts tool lookup before retry.

**Evidence to attach**

Review [3622f3213](https://github.com/Ankit-Kumar77/opensre/commit/3622f3213a7354de65e8e2c607c0e82138b04109), [2848a42d5](https://github.com/Ankit-Kumar77/opensre/commit/2848a42d5711f21aa360e34428a08a71d3384cad), [cd9ae9d10](https://github.com/Ankit-Kumar77/opensre/commit/cd9ae9d1002e64b95e88b6d12188af92d790bfdb), [6588360c8](https://github.com/Ankit-Kumar77/opensre/commit/6588360c88c74aece9537e013ee917fe0cce3d91). Attach the scoped test output and the acceptance record for the target environment.

**Suggested status**

Ready for evidence review.

## OSRE-039 — Require independent evidence for root cause decisions

**Issue type** Task

**Epic** Quality

**Description**

Keep uncertain diagnoses visible to the operator.

**Acceptance criteria**

- Incomplete or duplicated evidence cannot establish a confirmed cause.
- Record a known incident and an inconclusive control with the evidence used in each decision.

**Evidence to attach**

Review [f80a9cf7b](https://github.com/Ankit-Kumar77/opensre/commit/f80a9cf7b1651c9f310cbed2d58c96c4d7617bbd). Attach the scoped test output and the acceptance record for the target environment.

**Suggested status**

Ready for evidence review.

## OSRE-040 — Respect cancellations and preserve the investigation read budget

**Issue type** Task

**Epic** Investigation

**Description**

Stop repeated requests from exhausting the operator's read allowance.

**Acceptance criteria**

- A cancelled command stays suppressed for the turn and host concurrency limits remain enforced.
- Repeated denied reads and reads against a paused source do not consume extra slots.

**Evidence to attach**

Review [35bb46186](https://github.com/Ankit-Kumar77/opensre/commit/35bb461860cc3e4b4200f5845beffc2fb3fe3868), [4bbfbed7a](https://github.com/Ankit-Kumar77/opensre/commit/4bbfbed7ad4be85dce8add6860893141cf59f0bc), [75d1f6309](https://github.com/Ankit-Kumar77/opensre/commit/75d1f63090bd8df89a9e714c70555a708f34c864). Attach the scoped test output and the acceptance record for the target environment.

**Suggested status**

Ready for evidence review.

## OSRE-041 — Map Kubernetes ingress paths to observed workloads

**Issue type** Task

**Epic** Investigation

**Description**

Help operators assess possible request exposure from a scoped report.

**Acceptance criteria**

- Join observed Ingress routes to Services in the selected namespace and source.
- Cite the supporting evidence and distinguish a possible path from verified impact.

**Evidence to attach**

Review [658fde262](https://github.com/Ankit-Kumar77/opensre/commit/658fde262a3a55fc897c9047c3bb2223ba7f0fe0), [e1374fa3e](https://github.com/Ankit-Kumar77/opensre/commit/e1374fa3e36826bc58fd131b89125b2ad9c3aab7). Attach the scoped test output and the acceptance record for the target environment.

**Suggested status**

Ready for evidence review.

## OSRE-042 — Compare historical metrics across daily and weekly windows

**Issue type** Task

**Epic** Investigation

**Description**

Add historical evidence to a scoped incident handoff.

**Acceptance criteria**

- Identify consecutive deviations and reject invalid baselines.
- Retain the comparison periods and supporting evidence in the report.

**Evidence to attach**

Review [6d44c7419](https://github.com/Ankit-Kumar77/opensre/commit/6d44c7419f66a2e9a461cc0cb48b4725491df1a6), [979f6d2ba](https://github.com/Ankit-Kumar77/opensre/commit/979f6d2bac9bf411c72b757f4f4065231d2a3b33). Attach the scoped test output and the acceptance record for the target environment.

**Suggested status**

Ready for evidence review.

## OSRE-043 — Rank incident memory and enforce recall policy

**Issue type** Task

**Epic** Investigation

**Description**

Help operators retrieve relevant, reviewed context within scope.

**Acceptance criteria**

- Rank search results within the selected source and age range.
- Enforce configured freshness and review requirements and cite recalled context separately.

**Evidence to attach**

Review [77c15b010](https://github.com/Ankit-Kumar77/opensre/commit/77c15b010f900948ac61315be51a001dcb99fd13), [9250f08af](https://github.com/Ankit-Kumar77/opensre/commit/9250f08afccea993fedf3c53083f9528deb728d7). Attach the scoped test output and the acceptance record for the target environment.

**Suggested status**

Ready for evidence review.

## OSRE-044 — Preview alert groups and measure watcher backlog

**Issue type** Task

**Epic** Automation

**Description**

Show operators the likely investigation load before dispatch.

**Acceptance criteria**

- Preview filters, groups and read ceilings without launching a live investigation.
- Apply the configured group wait and report the backlog for the selected scope.

**Evidence to attach**

Review [30ca2bb9d](https://github.com/Ankit-Kumar77/opensre/commit/30ca2bb9d388c5297a746633e4f9970868b18b63), [d24eaad9f](https://github.com/Ankit-Kumar77/opensre/commit/d24eaad9f66ef742bb8d82924f0273612fdc2041). Attach the scoped test output and the acceptance record for the target environment.

**Suggested status**

Ready for evidence review.

## OSRE-045 — Compare reviewed outcomes across releases

**Issue type** Task

**Epic** Quality

**Description**

Provide an offline review workflow for incident quality.

**Acceptance criteria**

- Show review coverage and list unreviewed reports within scope.
- Compare paired outcomes on the same reviewed cases and record release performance.

**Evidence to attach**

Review [28b42cbaf](https://github.com/Ankit-Kumar77/opensre/commit/28b42cbaf2478bbd393f6d969825736caff1d6e8), [3e24a54af](https://github.com/Ankit-Kumar77/opensre/commit/3e24a54afddf2bd6ba4934c2ec9eb5baa13d04db). Attach the scoped test output and the acceptance record for the target environment.

**Suggested status**

Ready for evidence review.

## OSRE-046 — Validate the installed CLI before enabling a source

**Issue type** Task

**Epic** Deployment

**Description**

Add a repeatable check to the office release process.

**Acceptance criteria**

- Run dependency checks and preflight as the intended runtime user and confirm a denied source performs no read.
- Verify synthetic recovery without a model call. Attach RHEL preflight output and rollback evidence before acceptance.

**Evidence to attach**

Review [530862e67](https://github.com/Ankit-Kumar77/opensre/commit/530862e67c666908b7636e145aa3b79f9bc6e7bf), [51bd8f94a](https://github.com/Ankit-Kumar77/opensre/commit/51bd8f94a94df72771fd2c4ac9e95d93846597a9), [661a98635](https://github.com/Ankit-Kumar77/opensre/commit/661a986352359ddc73bcb5b0ba65f6b1a08831f5). Attach the scoped test output and the acceptance record for the target environment.

**Suggested status**

Awaiting release evidence.

## OSRE-047 — Restore Windows fleet messaging and log ingestion

**Issue type** Bug

**Epic** Fixes

**Description**

Support local filesystem sockets and Windows project paths in fleet monitoring.

**Acceptance criteria**

- Verify local broker exchange without opening a TCP listener.
- Follow rotating logs with platform line endings and resolve project paths in both token readers.

**Evidence to attach**

Review [017a1fd16](https://github.com/Ankit-Kumar77/opensre/commit/017a1fd1634e4176bed4aea131f9a822f5c0db82), [d33263bc8](https://github.com/Ankit-Kumar77/opensre/commit/d33263bc8bf3628067c14522ecc9048bb5ca1028). Attach the scoped test output and the acceptance record for the target environment.

**Suggested status**

Ready for evidence review.

## OSRE-048 — Bound Windows runtime metadata lookup costs

**Issue type** Task

**Epic** Quality

**Description**

Reduce repeat filesystem lookups during session startup.

**Acceptance criteria**

- Run the metadata performance checks without changing latency thresholds.
- Verify cached metadata remains isolated between callers and reflects changes to the lookup context.

**Evidence to attach**

Review [e92250074](https://github.com/Ankit-Kumar77/opensre/commit/e9225007405e740863840c850cf54cc4aafce4ae). Attach the scoped test output and the acceptance record for the target environment.

**Suggested status**

Ready for evidence review.

## OSRE-049 — Exercise session locks and task persistence across platforms

**Issue type** Task

**Epic** Quality

**Description**

Cover concurrent writers and interrupted processes using native filesystem behaviour.

**Acceptance criteria**

- Prove an active writer retains its lock and separate sessions progress independently.
- Verify an interrupted writer releases the lock and task replacement respects platform durability guarantees.

**Evidence to attach**

Review [c5e5b4737](https://github.com/Ankit-Kumar77/opensre/commit/c5e5b4737abca09d09b01a4cc34aaed3c8205fc1). Attach the scoped test output and the acceptance record for the target environment.

**Suggested status**

Ready for evidence review.

## OSRE-050 — Align CLI and terminal checks with the custom installation

**Issue type** Task

**Epic** Quality

**Description**

Test protected uninstall, offline setup and terminal output without requiring a live console.

**Acceptance criteria**

- Verify protected checkout handling, health output and wizard cancellation.
- Preserve truecolor and line endings when buffering and exercise terminal restoration with isolated fixtures.

**Evidence to attach**

Review [08e6ec6ae](https://github.com/Ankit-Kumar77/opensre/commit/08e6ec6ae8e6225b564b22cec3e1c07f79faf095), [a1d1b5554](https://github.com/Ankit-Kumar77/opensre/commit/a1d1b55548b46e62c7c5b3fc0dcc65472f431851). Attach the scoped test output and the acceptance record for the target environment.

**Suggested status**

Ready for evidence review.

## OSRE-051 — Classify diagnostic error handling and sanitize capacity failures

**Issue type** Task

**Epic** Connectors

**Description**

Account for diagnostic tools in the existing error reporting contract.

**Acceptance criteria**

- Classify the 20 client-backed tools that propagate unexpected exceptions. Keep cross-vendor metric resilience explicitly shared.
- Simulate a Kubernetes client exception and verify one sanitized event and an unavailable result using a local capture fixture.

**Evidence to attach**

Review [749327768](https://github.com/Ankit-Kumar77/opensre/commit/749327768d27b6e195794eb815c183cc8ee21f2b). Attach the scoped test output and the acceptance record for the target environment.

**Suggested status**

Ready for evidence review.

## OSRE-052 — Expose investigation and incident commands in interactive chat

**Issue type** Task

**Epic** Investigation

**Description**

Allow operators to start a scoped investigation or inspect saved incidents from the prompt.

**Acceptance criteria**

- Check `/investigate` and `/incidents` help plus quoted queries and explicit read limits.
- Verify launch requires exclusive terminal input and integration removal refreshes only the test store.

**Evidence to attach**

Review [50524365b](https://github.com/Ankit-Kumar77/opensre/commit/50524365bb70043a4ea8c7909491ba3a7fb3bffa). Attach the scoped test output and the acceptance record for the target environment.

**Suggested status**

Ready for evidence review.

## OSRE-053 — Stop Windows shell descendants on cancellation and timeout

**Issue type** Bug

**Epic** Fixes

**Description**

Prevent nested commands from holding open output pipes after a cancelled operation.

**Acceptance criteria**

- Run timeout checks for direct and shell execution within the existing time limit.
- Cancel a nested process and verify the grandchild exits. Validate task outcomes with an in-memory recorder.

**Evidence to attach**

Review [4ee327200](https://github.com/Ankit-Kumar77/opensre/commit/4ee32720068b9ed513020030d99dee61313c750a). Attach the scoped test output and the acceptance record for the target environment.

**Suggested status**

Ready for evidence review.

## OSRE-054 — Reproduce and close the 72 reported Windows failures

**Issue type** Task

**Epic** Quality

**Description**

Record a repeatable regression selection for the custom source revision.

**Acceptance criteria**

- Match the original 72 unique failing IDs against the JUnit cases and record zero failures, errors and skips.
- Attach the summary and repeat command from `docs/confluence/README.md`. Keep production validation open under OSRE-036.

**Evidence to attach**

Review [4ee327200](https://github.com/Ankit-Kumar77/opensre/commit/4ee32720068b9ed513020030d99dee61313c750a), [fa8fcff1e](https://github.com/Ankit-Kumar77/opensre/commit/fa8fcff1ecc82d972f663771b7027d741cb74f73). Both Windows runs passed all 72 selected cases in 36.25 s and 34.42 s respectively. The first run produced the JUnit evidence and the second used the documented selection file.

**Suggested status**

Ready for evidence review.
