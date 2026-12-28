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

## Validate installation

```bash
python -m pip check
python -m deployment.smoke
opensre --help
opensre investigate --help
```

pip check validates installed dependency declarations. The smoke test exercises synthetic diagnostic wiring, not the real cluster or LLM.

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

Ask for a small pod investigation, review collected evidence and confirm the selected cluster and namespace.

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

Before an update, stop active investigations, record the current revision and back up private state using the approved process. Deploy an approved commit, install its dependencies and repeat the smoke and real-source checks. Roll back to the previously accepted revision if validation fails.

Reference for the OS packages is the Red Hat RHEL 9 Python installation documentation at https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/9/html/installing_and_using_dynamic_programming_languages/assembly_installing-and-using-python_installing-and-using-dynamic-programming-languages.
