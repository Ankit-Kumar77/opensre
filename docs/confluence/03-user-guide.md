# OpenSRE user guide

## Purpose

Use the custom OpenSRE CLI to investigate infrastructure and application incidents, collect evidence, evaluate competing explanations and prepare reports. Conclusions require operator review. Missing, partial or contradictory evidence should remain visible.

The office installation was reported working for RCA. This does not establish validation of every connector, command or production incident type.

## How chat finds tools

Ask a direct question such as `Inspect pod readiness in namespace staging and summarize unhealthy pods.` Check the target cluster and namespace before approving a read.

With more than 18 tools available and more than six tools eligible for discovery, chat keeps the action controls visible and loads connector tools on demand. The model can call `discover_tools` to list sources or search by source, tool name or capability. Each search page loads up to six tools for the next step of the current turn. Smaller catalogs stay visible in full.

Discovery reads local tool descriptions only. It cannot connect a new source, run a diagnostic or grant permission. Look for a successful read before relying on an investigation result. If a source is missing, check `/onboard` and the integration configuration. The scoped `opensre investigate` command keeps its existing source and read limits.

## Start and configure

```bash
source .venv/bin/activate
opensre
```

Run /help for installed shell commands. Run opensre --help outside the shell for CLI commands. Shell slash commands and CLI subcommands are different interfaces.

| Command | Purpose |
| --- | --- |
| /onboard | Opens the setup wizard to configure the runtime, LLM and selected integrations. Revisit it to replace endpoint details. |
| /model | Opens the provider/model menu. |
| /model show | Shows the current provider and selected models. |
| /model set <provider> [model] | Changes the provider and reasoning model. |
| /model toolcall set <model> | Selects the active provider's tool-calling model. |
| /model restore [provider] | Restores that provider's default reasoning model. It does not delete credentials. |
| /auto off | Requests approval before tool execution. |
| /trust off | Disables the session trust override. Use with approval controls. |
| /health | Checks integration and agent health. Can contact services. |
| /doctor | Diagnoses the runtime environment. |
| /version | Displays the installed version and runtime. |
| /exit | Exits the interactive session. |

General chat approval controls are separate from investigation policy. Review /auto and /trust at session start rather than assuming a default.

## Resume or remove a saved chat

Run `/sessions` inside OpenSRE and note the session ID. Type `/resume` to pick a recent conversation or `/resume ID_PREFIX` to open one directly. Use more ID characters if the prefix is ambiguous. For example, `/resume checkout latency` matches the full phrase in recent session names. Use an ID for older sessions. The picker excludes sessions with no saved messages or context. Look for the `resumed session` message and confirm the `(current)` marker in `/sessions`.

`/clear` clears the display. `/history clear` clears prompt history. Neither removes a saved chat transcript. To remove one transcript, close any session using it with `/exit`. Run the following in the same Linux or macOS virtual environment, under the same user and with the same `OPENSRE_HOME` setting.

```bash
sessions_dir="$(python -c 'from core.agent_harness.session.persistence.paths import sessions_dir; print(sessions_dir().resolve())')" && ls -1 "$sessions_dir"
```

Match the ID to exactly one full filename. Replace `FULL_SESSION_ID` below with that full ID. Review the path at the confirmation prompt before accepting. Omit wildcards.

```bash
rm -i -- "${sessions_dir:?}/FULL_SESSION_ID.jsonl"
```

This permanently removes one local transcript. Reopen the CLI and run `/sessions` to verify. Saved incident records, exported reports, memory, prompt history and backups are separate. Follow your retention policy for each.

## Investigate using local tools

Example request in interactive chat:

> Use local kubectl to investigate pods in the payments namespace. Collect readiness, restarts, recent events and relevant logs. Compare healthy and failing pods. Cite evidence and state uncertainty. Ask before making changes.

The shell can run local commands subject to permission controls. It uses the EC2 user's tools, environment and access. Kubernetes integration setup is optional for this local path. Shell capabilities can perform changes when authorised, so connector read-only guarantees do not apply to arbitrary shell commands.

## Investigate using configured connectors

Run these from the Linux terminal.

```bash
opensre integrations list
opensre integrations verify kubernetes
opensre investigate --list-sources
opensre investigate --source kubernetes --minutes 30 --max-reads 6 --confirm-reads "Why are checkout pods restarting?"
```

Add relevant sources explicitly. Multiple configured instances require the exact service:instance selector displayed by the preview.

```bash
opensre --json investigate --source kubernetes --source victoriametrics --max-reads 8 "Investigate checkout latency and pod health." > investigation.json
```

Use the JSON form for automation only when its read-confirmation policy permits noninteractive execution. Interactive approval cannot be answered by a background process.

### Run the same commands inside chat

Type each line directly at the OpenSRE prompt. A bare `/investigate` or `/incidents` displays help. The interactive shell reserves the terminal for the command so that approvals and follow-up questions go to the correct prompt. Without exclusive terminal input the handler returns instructions instead of launching a child process.

```text
/investigate --list-sources
/investigate --source kubernetes --tool kubernetes_list_pods --max-reads 1 --confirm-reads "Which pods are unready?"
/incidents search "checkout"
/incidents show ENTRY_ID
```

Replace `kubernetes` with the exact permitted selector and `ENTRY_ID` with an ID returned by search. Quote multi-word questions. The pod example allows one list read. Logs and events require separate authorization. Incident search reads saved entries. Save a new entry explicitly with `--remember TITLE` when permitted. For scripts use the terminal CLI shown above.

## Investigation controls

| Option | Purpose |
| --- | --- |
| --source SERVICE | Restricts the run to selected sources. Repeat for multiple sources. |
| --exclude-source SERVICE | Excludes a source. |
| --tool NAME | Restricts diagnostic tools. Repeat as needed. |
| --minutes N | Sets the incident lookback ending now. Default is 30 minutes, bounded by policy. |
| --max-reads N | Caps diagnostic attempts. Default policy limit is 16. |
| --confirm-reads | Requests approval for diagnostic reads. |
| --list-sources | Previews permitted sources and tools without diagnostic reads or model calls. |
| --report FILE.md | Writes a new Markdown handoff. |
| --no-dependency-map | Disables dependency mapping for the run. |
| --dependency-focus ID | Focuses the map on an exact resource ID already in selected scope. |
| --correlate-within SECONDS | Limits automatic evidence time-gap matching. |
| --remember TITLE | Saves a local incident summary. |
| --recall ID | Explicitly supplies selected saved context to the model. |
| --interactive or -i | Starts a scoped follow-up investigation session. |

The local investigation.toml policy can restrict sources, tools, reads, elapsed time and consecutive source failures. Inspect docs/custom-investigations.mdx before setting policy. These controls do not automatically restrict general shell chat.

### Trace a Kubernetes request path

Use the configured Kubernetes namespace. The operator needs list access to Ingresses, Services and pods. Review the source and tool names with `opensre investigate --list-sources`.

```bash
opensre investigate --source kubernetes --confirm-reads --max-reads 3 \
  --tool kubernetes_list_ingresses --tool kubernetes_list_services \
  --tool kubernetes_list_pods --report routes.md \
  "Map Ingress routes through Services to pods and nodes. Identify non-ready pods."
```

The model chooses the reads within that scope. The map joins HTTP rule backends to observed Services in the same source and namespace. Default backends are outside this view. Use `--dependency-focus` with an exact node ID to inspect paths up to three hops. Follow D references to relationships and E references to evidence in the Markdown handoff. A route indicates possible exposure. Check request errors or latency to verify user impact.

## Follow-up sessions and reports

```bash
opensre investigate -i --source kubernetes --minutes 30 --max-reads 6 --confirm-reads
```

Use /scope to inspect scope, /compare for comparisons, /report incident.md for a handoff and /exit to finish. These commands belong to the scoped investigation session and may differ from general chat commands.

Reports can include observations, evidence references, hypotheses, uncertainty, timeline, dependency links, impact indicators and remediation recommendations. A temporal association or dependency edge alone does not prove causation.

### Cancellations and read limits

In chat, cancelling a shell or CLI command blocks the same command for the rest of that turn. Changing the shell display mode does not reset the decision. Start a new turn to reconsider it.

In a scoped investigation, the first denial uses one read slot. Repeating the same source, tool and arguments cannot trigger a second prompt or consume another slot. A source paused after consecutive failures also stops consuming slots. Other permitted sources can use the remaining budget. Check the JSON metrics `denial_replays_blocked` and `circuit_skips` for skipped attempts. These limits reset with each investigation.

### Reviewing an investigation

In chat, a catalog search alone cannot satisfy the tool evidence requirement for a session goal. The goal reviewer receives outcome labels for failed, pending and completed calls. It can ask for a correction within the existing review limit.

In scoped investigations, read the evidence IDs beside the probable cause. Each basis observation must be complete and come from a tool other than the proposed test tool. Each confirming or refuting check must cite complete, fresh observations from that test tool. Partial reads can still inform the summary. If a check is unverified, review the reported gap and narrow the next read before acting. These checks validate citation provenance. An engineer still needs to assess whether the data supports the explanation.

## Historical metrics and recovery

```bash
opensre investigate --source victoriametrics --history-only --minutes 60 --history-query 'avg(checkout_cpu_usage_ratio)' --compare day --compare week
```

Each comparison reports the longest deviation and any deviation still present at the end of the window. Three or more consecutive samples above the band or below it count as sustained. A return inside the band or a direction change ends the sequence. Duration spans the first to last observed sample, so a single spike spans zero seconds.

With both `--compare day` and `--compare week`, `history.baseline_agreement` describes the latest samples common to both comparisons. `mixed` means the two windows disagree on direction or only one sees a deviation. `insufficient` means one or both comparisons could not be validated. A sustained deviation can coexist with a normal median. Check actual user impact before drawing conclusions. No extra reads are required.

Replace the example metric with one actually present in the backend. Historical reads are opt-in. --memory checks a gauge for sustained growth. --capacity-limit sets an upper threshold. --change-at compares before and after an explicit timestamp. --slo-target evaluates a success fraction against a percentage target. Missing samples or incomplete windows limit conclusions. History-only analysis does not need a model.

## Incident memory, knowledge and accuracy review

```bash
opensre investigate --source kubernetes --remember "Checkout readiness incident" "Investigate checkout readiness."
opensre incidents search "checkout"
opensre incidents show ENTRY_ID
opensre incidents confirm ENTRY_ID --cause "Operator-verified cause" --remediation "Verified remediation"
opensre incidents --source kubernetes add --kind runbook --title "Readiness checks" --body "Compare probe configuration with the last working release."
opensre investigate --source kubernetes --recall ENTRY_ID "Check whether the earlier failure pattern has returned."
opensre incidents review ENTRY_ID --verdict incorrect
opensre --json incidents quality
```

### Find relevant notes before recall

```bash
opensre incidents --source kubernetes search --ranked --since-days 30 --limit 5 "checkout probe timeout"
opensre incidents --source kubernetes show ENTRY_ID
```

Search is local. Replace `ENTRY_ID` with a returned ID. Ranked search counts distinct matching words across the title, notes, confirmed cause and fix. Ties favor confirmed outcomes, then operator notes or accurate reviews, then title matches and recency. Incorrect and unsupported reports are excluded from ranked results. Omit `--ranked` for literal search. `--since-days` filters by creation time from 1 to 3650 days and defaults to all ages.

Optional top-level settings in `investigation.toml` can restrict model recall without deleting local records. Both are off by default.

```toml
memory_require_review = true
memory_max_age_days = 90
```

With review required, generated reports need an `accurate` verdict. Confirming a cause alone does not review a report. Operator notes remain eligible. The age limit applies to all entries from creation time and accepts 1 to 3650 days. Check effective limits with `opensre investigate --list-sources`. Recall remains explicit. JSON and Markdown identify the selected records, their review and confirmation status and whether notes were shortened.

Saved notes do not establish the cause of a new incident. Recall is explicit. Reviewed benchmark cases can evaluate RCA quality through opensre incidents benchmark. Use its --help for the required case format. Retention is controlled through opensre incidents prune and must follow the team's retention policy.

### Review coverage and compare releases

```bash
opensre incidents --source kubernetes quality --rates --since-days 30
opensre incidents --source kubernetes search --unreviewed --since-days 30 --limit 20
opensre --json incidents --source kubernetes benchmark candidate/cases.json --baseline previous/cases.json
```

The optional `--since-days` window covers reports created in the last 1 to 3650 days. Omit it for all ages. Coverage divides the reviewed count by all accessible generated reports. Verdict rates use reviewed reports only. An empty denominator gives `null` in JSON and `n/a` in the terminal. Review a representative sample to limit bias.

Keep each release manifest beside its own reviewed JSON reports. The comparison requires identical case IDs, expectations, source sets and tool sets. Independently verify the windows, read limits, model versions and incident conditions. Deltas subtract the previous result from the candidate. Rate changes are absolute fractions. Inspect individual regressions even when the total pass rate is unchanged. A changed failure is a case that failed both runs for different reasons.

Exit code 0 requires all candidate cases to pass. Code 1 indicates a candidate failure. Code 2 indicates invalid inputs, mismatched cases or a policy error. No live reads or model requests are made.

## Automatic investigations

An opt-in Alertmanager watcher can admit matching alerts, restrict sources and tools, investigate and store results. A listener token, network access controls and an explicitly configured running process are required.

```bash
opensre incidents --source kubernetes watch --match cluster=staging --match severity=critical --tool kubernetes_list_pods --tool kubernetes_get_events --port 9099 --check
```

### Preview an alert delivery

Save one sanitized Alertmanager webhook body as `alerts.json`. Use the normal watcher credentials and integration settings. Run the following from the project environment.

```bash
opensre incidents --source kubernetes watch \
  --match cluster=staging --match severity=critical \
  --tool kubernetes_list_pods --tool kubernetes_get_events \
  --port 9099 --group-wait 30 --max-reads 4 \
  --check --preview-alerts alerts.json
```

The preview validates one complete delivery up to 1 MiB and 128 alerts. It shows matching firing and resolved episode counts, firing groups and the maximum diagnostic reads for those groups. Duplicate episodes count once and resolutions win within the sample. The estimate assumes an empty queue. It ignores live receipts and later deliveries. Preview does not bind a port, start a model, read diagnostics, queue alerts or send notifications.

Remove both `--check` and `--preview-alerts alerts.json` to start the watcher. `--group-wait` defaults to 5 seconds and accepts 5 to 300 seconds. Leave at least five seconds before expiry, which is the shorter of the lookback and ten minutes. The oldest pending member determines eligibility. Newer members can join that group before dispatch. Resolutions cancel only pending episodes. Changing the wait preserves the existing queue and duplicate receipts.

The `investigating` event includes `queue_wait_seconds` for the oldest member and `pending_episodes` remaining in this watcher scope. Polling, cooldown and active work can delay dispatch. Keep normal paging active because pending groups can expire.

Use `--check` for configuration validation only. Follow docs/custom-investigations.mdx for listener authentication, delivery, retry and optional notifications. Do not enable automatic production investigations before testing known incidents and healthy controls.

## Replace a custom LLM endpoint

Run /onboard again and supply the replacement endpoint and model. Verify /model show afterwards. Switching configuration is distinct from deleting saved credentials. From the terminal, opensre auth logout custom-openai removes the saved custom provider key, but does not remove its endpoint/model values. Complete removal also requires clearing CUSTOM_OPENAI_BASE_URL, CUSTOM_OPENAI_MODEL, CUSTOM_OPENAI_REASONING_MODEL, CUSTOM_OPENAI_CLASSIFICATION_MODEL and CUSTOM_OPENAI_TOOLCALL_MODEL from the active environment configuration and selection metadata from the setup store. Check service environment overrides before restarting.

Print configuration paths without printing credentials:

```bash
python - <<'PY'
from config.local_env import get_project_env_path
from config.setup_store import get_store_path
print("Environment file", get_project_env_path())
print("Setup store", get_store_path())
PY
```

## General shell command reference

The table below is extracted from the installed branch's command definitions. Commands backed by external services or optional facilities require their own setup. A catalog entry is not evidence that the office deployment has enabled it. Use /help <command> for current argument details.

| Command | Purpose | Usage examples |
| --- | --- | --- |
| /? | Shortcut for /help. |  |
| /alerts | Show alert listener status. |  |
| /auth | Log in to LLM providers and inspect local auth state. | `/auth`, `/auth status`, `/auth login deepseek`, `/auth logout deepseek` |
| /auto | Set tool-approval autonomy: off, low, med, or high. | `/auto`, `/auto med`, `/auto high` |
| /cancel | Cancel a running task by id. | `/cancel <task_id>` |
| /choose | Open the pending interactive selection menu queued by the agent. | `/choose` |
| /clear | Clear the screen and re-render the banner. |  |
| /compact | Compact the current session context into a replayable summary entry. | `/compact` |
| /config | Show or edit local OpenSRE config. | `/config show`, `/config set <key> <value>` |
| /context | Show accumulated infra context. |  |
| /cost | Show token usage and session cost. |  |
| /cron | Manage cron-driven scheduled deliveries. | `/cron list`, `/cron add --name <name>`, `/cron remove <id>`, `/cron run <id>`, `/cron logs <id>` |
| /debug | run targeted runtime diagnostics |  |
| /demo | Pick a guided demo that runs on real repositories from this machine. | `/demo` |
| /doctor | Run full environment diagnostic. |  |
| /effort | Set REPL reasoning effort. | `/effort <low\|medium\|high\|xhigh\|max>` |
| /exit | Exit the interactive shell. |  |
| /fleet | Show and manage registered local AI agents. | `/fleet`, `/fleet budget`, `/fleet bus`, `/fleet claim`, `/fleet conflicts`, `/fleet kill`, `/fleet release`, `/fleet trace`, `/fleet wait`, `/fleet graph` |
| /goal | Show, set, pause, resume, edit, or clear the multi-step goal. | `/goal`, `/goal show`, `/goal set [--max-turns N] <condition>`, `/goal pause`, `/goal resume`, `/goal edit <condition>`, `/goal clear` |
| /guardrails | Manage sensitive information guardrail rules. | `/guardrails audit`, `/guardrails init`, `/guardrails rules`, `/guardrails test` |
| /health | Show integration and agent health. |  |
| /help | Show available commands. | `/help`, `/help <command>`, `/help <category>` |
| /history | Manage command history. | `/history`, `/history clear`, `/history off`, `/history on`, `/history retention <N>` |
| /incidents | Search and manage saved incident records. | `/incidents`, `/incidents search "checkout"`, `/incidents show ENTRY_ID` |
| /investigate | Run a scoped investigation. | `/investigate`, `/investigate --list-sources` |
| /integrations | Manage integrations. | `/integrations`, `/integrations list`, `/integrations verify`, `/integrations verify <service>`, `/integrations show <service>` |
| /login | Shortcut for LLM provider login. | `/login`, `/login chatgpt`, `/login claude`, `/login deepseek` |
| /loops | List, create, run, and debug recurring prompt loops. |  |
| /mcp | Manage MCP servers. | `/mcp`, `/mcp list`, `/mcp connect`, `/mcp disconnect` |
| /memory | List and manage the agent's long-term memory. | `/memory`, `/memory show <name>`, `/memory forget <name>`, `/memory path` |
| /messaging | Manage messaging security and identities. | `/messaging pair`, `/messaging allow`, `/messaging revoke`, `/messaging status` |
| /model | Show or change active LLM settings. | `/model`, `/model show`, `/model set <provider> [model] [--toolcall-model <model>]`, `/model restore [provider]`, `/model toolcall set <model>` |
| /new | Start a new session while keeping the current conversation context. |  |
| /onboard | Run the interactive onboarding wizard. | `/onboard`, `/onboard local_llm` |
| /posthog | Schedule and run automated PostHog per-metric summary reports. | `/posthog report run`, `/posthog report schedule list`, `/posthog report schedule add`, `/posthog report schedule run <id>`, `/posthog report schedule remove <id>` |
| /privacy | Show history persistence, redaction status, and threat model. |  |
| /quit | Alias for /exit. |  |
| /remote | Connect to and trigger a remote deployed agent. | `/remote health`, `/remote ops`, `/remote pull`, `/remote trigger` |
| /remote-sync | Mirror your sessions and memory to your own object store. |  |
| /resume | Resume a previous session by restoring its conversation context. | `/resume <session-id-prefix>`, `/resume <session-id-prefix>:<entry-id-prefix>` |
| /sentry | Schedule and run automated Sentry morning digests or uptime watches. | `/sentry digest run`, `/sentry digest schedule list`, `/sentry digest schedule add`, `/sentry digest schedule run <id>`, `/sentry digest schedule remove <id>`, `/sentry uptime check`, `/sentry uptime watch list`, `/sentry uptime watch add`, `/sentry uptime watch run <id>`, `/sentry uptime watch remove <id>` |
| /sessions | List recent REPL sessions. | `/sessions` |
| /setup | Configure your LLM provider and model, then open the shell. | `/setup` |
| /status | Show session status. |  |
| /stop | Show how to stop in-flight turns and background tasks. |  |
| /tasks | List recent and in-flight shell tasks. | `/tasks` |
| /theme | Choose and persist the interactive shell color theme. | `/theme`, `/theme <name>` |
| /tools | List registered tools. | `/tools`, `/tools list` |
| /trust | Manage trust mode. | `/trust`, `/trust on`, `/trust off` |
| /uninstall | Show how this checkout protects local data. |  |
| /update | Show how to manage updates for this checkout. |  |
| /verbose | Manage verbose logging. | `/verbose`, `/verbose on`, `/verbose off` |
| /verify | Verify configured integration connectivity. | `/verify`, `/verify <service>` |
| /version | Print version, Python, and OS info. |  |
| /work | List and manage durable human work items. | `/work`, `/work list [open\|active\|blocked\|deferred\|completed\|all] [project]`, `/work add <title> [--project <name>] [--priority <low\|normal\|high\|urgent>]`, `/work done <id-or-title> [more...]`, `/work next [project]`, `/work path` |

## Practical incident workflow

1. Confirm the environment, cluster, namespace and time window.
2. Preview sources and verify only the required connections.
3. Start with a bounded read-only investigation.
4. Review tool approvals and evidence quality.
5. Ask for competing causes, counterevidence and missing checks.
6. Review impact and recommendations with the incident owner.
7. Export the report, apply approved remediation separately, then verify recovery.
8. Confirm or correct the saved incident outcome for future evaluation.

## Troubleshooting and limits

A source-selection error occurs before a diagnostic read. Verify the exact selector and policy. Repeated Thinking displays can be stale terminal redraws, while a long model request is a separate problem. Updated shell builds erase the live prompt on resize and show prolonged model waits.

On Windows, cancelling a shell run or reaching its timeout now attempts to stop child processes that hold the output stream open. If a task remains visible, check `/tasks` and verify its status before repeating an operation. A cancellation cannot undo a completed action.

Run deployment preflight and an approved staging investigation on the actual Linux release. Keep the results for production review. The parent project API and worker remain separate deployment work.
