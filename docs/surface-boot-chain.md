# How the standalone CLI starts

The command-line entrypoint in [surfaces/entrypoint.py](../surfaces/entrypoint.py)
sets standalone defaults before loading configuration. It supplies a shell launcher
to the CLI. Both the interactive shell and individual commands use local settings.

[bootstrap/process.py](../bootstrap/process.py) defines the profiles and their boot order.

| Profile | Used for |
| --- | --- |
| `CLI_PROFILE` | CLI environment loading. Terminal startup installs product adapters. |
| `EMBEDDED_PROFILE` | Calling the agent from Python with host-managed logging. |
| `SCHEDULER_WORKER_PROFILE` | Running the dedicated scheduler with `opensre cron start --service`. |
| `SCHEDULED_COMMAND_PROFILE` | Executing a scheduled command. |

The shell can receive external alerts when the [optional listener](/api) is enabled.
No project, account session or web frontend starts with the CLI.
