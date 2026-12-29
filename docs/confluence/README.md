# OpenSRE operational documentation

Copy each numbered document into a separate Confluence page. Use the integration guide, EC2 setup and user guide as the three operational pages. The Jira pack contains individual copy-ready tickets for reconstructed delivery work and future deployment work.

| Document | Intended use |
| --- | --- |
| [01-integrations.md](01-integrations.md) | Integration capabilities, required inputs, connection commands and scope |
| [02-ec2-setup.md](02-ec2-setup.md) | RHEL 9 installation, approved dependency route, validation and troubleshooting |
| [03-user-guide.md](03-user-guide.md) | Onboarding, models, shell commands, investigations, reports, memory and automation |
| [04-jira-tickets.md](04-jira-tickets.md) | Individual ticket drafts with acceptance criteria and evidence requirements |

These pages cover `opensre-custom` through source commit `4ee327200`. The office copy lives under `sigma-sre-utilities/opensre` on `feat/opensre`. Record the office commit separately when importing the changes.

## Regression evidence

All 72 cases from the previous failure list passed together on Windows with Python 3.13.5 and pytest 9.0.3 in 36.25 seconds. JUnit recorded zero failures, errors or skips. Ruff lint and formatting checks passed and mypy reported no issues across 1,765 source files. This was a targeted rerun. Full-suite, live connector and RHEL acceptance results remain separate.

| Area | Cases passed |
| --- | ---: |
| Fleet sockets, tailing and token readers | 37 |
| CLI health, sync, uninstall and wizard | 11 |
| Runtime metadata and performance | 5 |
| Session locking and task storage | 3 |
| Shell execution, command registry, parity and prompt UI | 11 |
| Shared terminal output and agent view | 3 |
| Integration layout and diagnostic tool classification | 2 |
| **Total** | **72** |

For a repeat run, use the developer checkout containing this guide and its test selection with the test dependencies already installed and Git for Windows shell utilities on PATH. From the repository root run the following command. The [test selection](regression-72.txt) contains only pytest node IDs. It was checked against the original failure list and the successful JUnit results.

```powershell
uv run --no-sync python -m pytest -q '@docs/confluence/regression-72.txt'
```

Attach the test summary to the Jira review. Keep raw logs private and record the OS, Python version and source revision with any rerun.

The operator reported successful pod RCA on EC2. No independent certification of all integrations, production accuracy or persistent background service is implied. Confluence pages and Jira issues have not been published to external services.

Preserve original project licensing and attribution. Configuration examples contain placeholders and synthetic queries. Replace them with approved deployment values.
