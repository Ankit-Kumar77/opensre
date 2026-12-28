# OpenSRE Jira ticket pack

## How to use

These are copy-ready ticket drafts, not Jira issues created in a connected project. Suggested IDs are local references and must be replaced with actual Jira keys. Use the Epic column to create or map epics. Assign owners, sprint and priority in Jira.

Historical entries reconstruct delivered work from the conversation and inspected code. They do not prove that a ticket was previously approved, tested on every platform or deployed. Mark retrospective tickets Done only after attaching the actual commit and acceptance evidence. User-reported EC2 success is operational evidence, not independent production sign-off.

Suggested epics are Foundation, Connectors, Investigation, Automation, Quality, Packaging, Repository, Deployment, Fixes and Documentation. Future items are a backlog.

## Ticket index

| Reference | Epic | Summary | Suggested handling |
| --- | --- | --- | --- |
| OSRE-001 | Foundation | Establish isolated custom development baseline | Retrospective â€” verify evidence |
| OSRE-002 | Foundation | Remove unused hosted account and web surfaces | Retrospective â€” verify evidence |
| OSRE-003 | Foundation | Preserve local LLM setup and tool execution | Retrospective â€” verify evidence |
| OSRE-004 | Connectors | Harden existing diagnostic connectors | Retrospective â€” verify evidence |
| OSRE-005 | Connectors | Integrate VictoriaMetrics diagnostics | Retrospective â€” verify evidence |
| OSRE-006 | Connectors | Integrate Aerospike exporter diagnostics | Retrospective â€” verify evidence |
| OSRE-007 | Connectors | Integrate YugabyteDB metrics diagnostics | Retrospective â€” verify evidence |
| OSRE-008 | Connectors | Integrate OpenTelemetry collector diagnostics | Retrospective â€” verify evidence |
| OSRE-009 | Connectors | Integrate Loki diagnostics | Retrospective â€” verify evidence |
| OSRE-010 | Connectors | Integrate Linux host diagnostics | Retrospective â€” verify evidence |
| OSRE-011 | Connectors | Integrate DNS diagnostics | Retrospective â€” verify evidence |
| OSRE-012 | Connectors | Integrate HTTP TCP and TLS diagnostics | Retrospective â€” verify evidence |
| OSRE-013 | Connectors | Integrate NGINX diagnostics | Retrospective â€” verify evidence |
| OSRE-014 | Connectors | Integrate Terraform plan diagnostics | Retrospective â€” verify evidence |
| OSRE-015 | Connectors | Extend AWS diagnostics | Retrospective â€” verify evidence |
| OSRE-016 | Investigation | Implement hypothesis generation and validation | Retrospective â€” verify evidence |
| OSRE-017 | Investigation | Implement operator-controlled investigation scope | Retrospective â€” verify evidence |
| OSRE-018 | Investigation | Build evidence timelines and correlation | Retrospective â€” verify evidence |
| OSRE-019 | Investigation | Build infrastructure dependency mapping | Retrospective â€” verify evidence |
| OSRE-020 | Investigation | Implement incident memory and knowledge base | Retrospective â€” verify evidence |
| OSRE-021 | Automation | Implement opt-in Alertmanager investigations | Retrospective â€” verify evidence |
| OSRE-022 | Investigation | Implement historical metrics and anomaly checks | Retrospective â€” verify evidence |
| OSRE-023 | Quality | Strengthen cross-connector intelligence | Retrospective â€” verify evidence |
| OSRE-024 | Quality | Implement RCA evaluation and review workflow | Retrospective â€” verify evidence |
| OSRE-025 | Quality | Add incident reporting and remediation verification | Retrospective â€” verify evidence |
| OSRE-026 | Packaging | Prepare standalone deployment validation | Retrospective â€” verify evidence |
| OSRE-027 | Repository | Import custom OpenSRE into office repository | Retrospective â€” verify evidence |
| OSRE-028 | Deployment | Install OpenSRE on RHEL EC2 | Retrospective â€” verify evidence |
| OSRE-029 | Deployment | Resolve corporate dependency repository access | Retrospective â€” verify evidence |
| OSRE-030 | Deployment | Validate EC2 LLM and pod RCA | Retrospective â€” verify evidence |
| OSRE-031 | Fixes | Fix Kubernetes request stalls and source guidance | Retrospective â€” verify evidence |
| OSRE-032 | Fixes | Fix duplicate Thinking displays and clarify model waits | Retrospective â€” verify evidence |
| OSRE-033 | Documentation | Publish operational Confluence guides and Jira backlog | Retrospective â€” verify evidence |
| OSRE-034 | Future | Integrate parent project with an OpenSRE job worker | Backlog |
| OSRE-035 | Future | Deploy and operate a persistent worker service | Backlog |
| OSRE-036 | Future | Complete production acceptance and connector validation | Backlog |

## OSRE-001 â€” Establish isolated custom development baseline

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

## OSRE-002 â€” Remove unused hosted account and web surfaces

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

## OSRE-003 â€” Preserve local LLM setup and tool execution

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

## OSRE-004 â€” Harden existing diagnostic connectors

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

## OSRE-005 â€” Integrate VictoriaMetrics diagnostics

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

## OSRE-006 â€” Integrate Aerospike exporter diagnostics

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

## OSRE-007 â€” Integrate YugabyteDB metrics diagnostics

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

## OSRE-008 â€” Integrate OpenTelemetry collector diagnostics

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

## OSRE-009 â€” Integrate Loki diagnostics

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

## OSRE-010 â€” Integrate Linux host diagnostics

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

## OSRE-011 â€” Integrate DNS diagnostics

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

## OSRE-012 â€” Integrate HTTP TCP and TLS diagnostics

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

## OSRE-013 â€” Integrate NGINX diagnostics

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

## OSRE-014 â€” Integrate Terraform plan diagnostics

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

## OSRE-015 â€” Extend AWS diagnostics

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

## OSRE-016 â€” Implement hypothesis generation and validation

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

## OSRE-017 â€” Implement operator-controlled investigation scope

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

## OSRE-018 â€” Build evidence timelines and correlation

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

## OSRE-019 â€” Build infrastructure dependency mapping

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

## OSRE-020 â€” Implement incident memory and knowledge base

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

## OSRE-021 â€” Implement opt-in Alertmanager investigations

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

## OSRE-022 â€” Implement historical metrics and anomaly checks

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

## OSRE-023 â€” Strengthen cross-connector intelligence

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

## OSRE-024 â€” Implement RCA evaluation and review workflow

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

## OSRE-025 â€” Add incident reporting and remediation verification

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

## OSRE-026 â€” Prepare standalone deployment validation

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

## OSRE-027 â€” Import custom OpenSRE into office repository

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

## OSRE-028 â€” Install OpenSRE on RHEL EC2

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

## OSRE-029 â€” Resolve corporate dependency repository access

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

## OSRE-030 â€” Validate EC2 LLM and pod RCA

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

## OSRE-031 â€” Fix Kubernetes request stalls and source guidance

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

## OSRE-032 â€” Fix duplicate Thinking displays and clarify model waits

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

## OSRE-033 â€” Publish operational Confluence guides and Jira backlog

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

## OSRE-034 â€” Integrate parent project with an OpenSRE job worker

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

## OSRE-035 â€” Deploy and operate a persistent worker service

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

## OSRE-036 â€” Complete production acceptance and connector validation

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
