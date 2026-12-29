# OpenSRE setup on EC2 running RHEL 9

## Deployment record

The operator reported successful installation and RCA on EC2. This page documents the installation workflow and recovery from dependency-download failures. The instance identity, deployment commit, LLM endpoint and integration verification results must be recorded by the deployment owner. Continuous API or worker hosting has not been established by this installation.

Office repository layout is sigma-sre-utilities/opensre on branch feat/opensre. The development source is the personal fork's opensre-custom branch. These branch names belong to different repositories.

## Prerequisites

- EC2 running RHEL 9 with Python 3.12 packages available in approved repositories.
- Sudo access for OS packages and Git access to the office repository.
- Approved package repository access, including Artifactory authentication if needed.
- Network access from EC2 to the LLM and selected infrastructure services.
- Cluster access and kubectl if local shell investigation is required.

## Install Python

```bash
sudo dnf install -y python3.12 python3.12-pip
python3.12 --version
```

Keep the system Python 3.9 installation. Use python3.12 explicitly when creating the environment.

## Obtain the office code

If the repository has not been cloned, replace the URL placeholder.

```bash
git clone --single-branch --branch feat/opensre <OFFICE_REPOSITORY_URL> sigma-sre-utilities
cd sigma-sre-utilities/opensre
git branch --show-current
git rev-parse HEAD
```

For an existing clone, enter its opensre directory. Record the commit for repeatability.

## Create the environment

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python --version
which python
```

If .venv already belongs to Python 3.9, deactivate it and rename it before creating the new environment. Do not reuse an environment created on macOS.

## Install dependencies

Configure pip with the approved Artifactory Python index if public PyPI is blocked. Replace the placeholder with the approved URL ending in /simple. Use the organisation's approved credential mechanism.

```bash
python -m pip config --site set global.index-url 'https://<ARTIFACTORY_HOST>/<PYTHON_REPOSITORY>/simple'
```

When requirements-bank.txt has already been supplied from the approved lockfile export, install it directly.

```bash
set -o pipefail
python -m pip install -r requirements-bank.txt 2>&1 | tee dependency-install.log
python -m pip install --no-deps -e .
```

If a requirements export is needed and uv is available through the approved index, generate it before installing.

```bash
python -m pip install uv
uv export --locked --no-dev --no-emit-project --format requirements-txt --output-file requirements-bank.txt
python -m pip install -r requirements-bank.txt
python -m pip install --no-deps -e .
```

The requirements file is generated, not an assumed upstream file. Preserve environment markers and locked versions. Linux and macOS may select different packages from the same export.

## Validate the installed release

Run as the service user from the office repository's `opensre` directory. Activate the virtual environment created for this checkout. On a shared Jenkins host, keep the CLI's state and credentials separate from the build agent.

```bash
source .venv/bin/activate
git rev-parse HEAD
python --version
command -v opensre
python -m pip check && python -m deployment.preflight
```

Require a successful exit from both checks before connecting a real source. `pip check` verifies installed dependency declarations. The preflight invokes the installed CLI in temporary state with synthetic data on loopback. It requires no provider key, cluster credentials or open inbound port.

```json
{"preflight":"passed","policy":"denied_without_read","smoke":"passed","scenario":"synthetic recovery","reads":1,"model_calls":0,"verification":"back_on_target"}
```

A failed preflight returns exit code 1. Use the JSON `stage` value to choose the next step.

| Stage | Action |
| --- | --- |
| `python` | Activate the project's Python 3.12 or newer virtual environment. |
| `launcher` | Compare `command -v opensre` with `command -v python`. Both should be in the same virtual environment's `bin` directory. |
| `editable_install` | Confirm the office revision and working directory. Reinstall the checkout with `python -m pip install --no-deps -e .` using the approved index. Repeat both checks. |
| `investigation` | Run `python -m deployment.smoke` for the recovery test. Check temporary directory access and loopback connectivity. If recovery passes, check that the installed launcher and source policy code belong to the same release. |

If Python cannot import `deployment.preflight`, confirm that `deployment/preflight.py` and `deployment/smoke.py` were copied into the office release and that you are in the directory containing `pyproject.toml`.

### Verify the office snapshot before rollout

The custom source revision for this regression pass is `4ee327200`. The office import has its own Git history. Record the source revision alongside the office commit returned by `git rev-parse HEAD`. Updating the personal fork alone leaves EC2 unchanged.

Run these commands after preflight in the candidate environment.

```bash
opensre investigate --help
opensre incidents --help
opensre
```

Inside the interactive terminal, type `/investigate` and `/incidents` separately. Both should print command help and return to the shell. Run `/investigate --list-sources` to check permitted selectors, then `/exit`. An empty list is expected before any sources are configured. If a command is missing, check the office snapshot, activated environment and installed launcher before changing credentials.

The Windows regression run covers local behaviour. Keep the Linux preflight output, staging investigation and rollback evidence with the office release. Production hosts do not need the development test suite.

## Configure the LLM and infrastructure

```bash
opensre
```

Run /onboard, choose the custom OpenAI-compatible provider and provide the approved endpoint, model ID and required key. The model must support tool calls. EC2 must reach the endpoint. localhost refers to EC2, not the office laptop.

Exit the shell, then configure and verify the required services.

```bash
opensre integrations setup kubernetes
opensre integrations verify kubernetes
opensre investigate --list-sources
opensre
```

## Accept a release in staging

Confirm the approved model, read-only cluster identity and namespace before allowing a read. Use the exact source selector from `--list-sources`, for example `kubernetes:staging` for a named instance. Substitute that selector for `kubernetes` in the example below. This step can send evidence to the configured model.

```bash
opensre investigate --source kubernetes --tool kubernetes_list_pods \
  --max-reads 1 --confirm-reads "Which sampled pods are not ready?"
```

1. Decline the first request and check that no pod data was read. Run the command again and approve only the intended read. Compare pod readiness and the observed time with an independent staging observation. A single listing cannot establish root cause.
2. Check a known incident, a healthy control and a case with missing evidence. Require evidence citations and uncertainty where the cause is unresolved. Review any regression against the last accepted release.
3. If alert automation is in scope, use the [watcher instructions](../custom-investigations.mdx) with `--check` and a sanitized `--preview-alerts` fixture before starting a listener. Leave dispatch off until the filters, selected tools and read budget are approved.
4. Record the office commit, UTC time, Python and model versions, approved selector, preflight JSON, staging outcomes, reviewer and previous accepted release. Keep credentials, raw logs and pod payloads out of the release record.

## Troubleshooting

| Symptom | Action |
| --- | --- |
| ProxyError or tunnel 403 | Use the approved Artifactory route and obtain network access to its hostname. Certificate bypass does not fix a proxy denial. |
| No matching distribution after proxy errors | Resolve repository access first. This message alone does not prove the package is unavailable. |
| requirements.txt missing | Use the supplied requirements-bank.txt or generate a lockfile export. |
| opensre command not found | Activate .venv and complete python -m pip install --no-deps -e . |
| Missing dependencies or version conflicts | Run python -m pip check and retry the requirements installation. Pip may stop at the first failed download. |
| Kubernetes source unavailable | Check integrations list, verification, exact source selector and investigation policy. |
| Local kubectl fails | Configure EC2 cluster credentials, context, permissions and connectivity. |
| Long Thinking display | Check the model endpoint and tool-call support. Updated builds show model steps and prolonged waits. |

## Routine use and deployment boundary

```bash
cd sigma-sre-utilities/opensre
source .venv/bin/activate
opensre
```

This starts an on-demand CLI. Closing the process ends that session. An API, job queue, background worker and systemd service for the parent project remain separate deployment work.

## Upgrade and rollback

Keep the last accepted checkout and its virtual environment together. Prepare the candidate in a separate directory with its own environment. Pause new jobs and watchers, finish active investigations and back up private state before switching. Verify the candidate as the runtime user, then update the parent project's executable path only after acceptance.

On failure, stop candidate jobs, restore the previous executable path and use the matching state backup if the storage format changed. Repeat the dependency check, preflight and approved staging read before resuming jobs. Preserve failed-run evidence privately for review.

Reference for the OS packages is the Red Hat RHEL 9 Python installation documentation at https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/9/html/installing_and_using_dynamic_programming_languages/assembly_installing-and-using-python_installing-and-using-dynamic-programming-languages.
