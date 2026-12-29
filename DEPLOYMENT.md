# Deploy and test the standalone OpenSRE CLI

Use the `opensre-custom` branch. This is an on-demand CLI with no listening port. Keep the checkout, state directory and reports private. The upstream installers deliver a different build.

## 1. Check the runtime before configuring credentials

With Python 3.12 or newer and uv, run from a clean checkout of your fork. The sync step installs the locked dependencies.

~~~sh
git branch --show-current
git rev-parse HEAD
uv sync --locked
uv pip check --offline
uv run --frozen python -m deployment.preflight
uv run --frozen opensre investigate --help
~~~

For a pip-based deployment on RHEL, use the [EC2 installation and acceptance checklist](docs/confluence/02-ec2-setup.md). Run `python -m pip check && python -m deployment.preflight` inside the activated virtual environment from the OpenSRE directory.

The preflight requires an editable install. It verifies that the active environment provides the launcher and resolves the application packages to this checkout with the working directory excluded from Python imports. It then runs the launcher from a temporary home against a synthetic VictoriaMetrics endpoint on loopback. One history read must show recovery. A second attempt with that source disallowed must return `invalid_scope` without another read. Each invocation has a 90-second timeout.

Expect exit code 0 and one JSON object with `preflight=passed`, `verification=back_on_target`, `reads=1`, `model_calls=0` and `policy=denied_without_read`. Stop on any nonzero exit. The `stage` field identifies the failed check. Keep `python -m deployment.smoke` for an individual recovery test, including non-editable container builds. These checks establish local behavior only. Validate the actual model, policy and connector separately in staging.

## 2. Optional container deployment

Use Docker with Compose v2 and BuildKit. Build from a clean tree without local secrets. The build uses the lockfile and runs the smoke test without external networking. The final image runs as UID 1000. Compose uses a read-only root filesystem with writable temporary space, a private state volume and a workspace volume for reports.

~~~sh
docker compose config --quiet
docker compose build opensre
docker run --rm --network none --workdir /app --entrypoint python opensre-custom:local -m deployment.smoke
docker compose run --rm opensre investigate --help
~~~

Use `docker compose run --rm opensre` in place of `uv run --frozen opensre` below. Configuration lives at `/home/opensre/.opensre-custom` and relative report files are written in `/workspace`. Keep the same Compose project name to reuse volumes. For a host-side Markdown file, mount a private writable directory at `/reports` with `docker compose run --rm -v ./reports:/reports opensre ...` and pass `--report /reports/incident.md`. Ensure UID 1000 can write there. Pass integration credentials only at runtime. Mount any required kubeconfig and referenced credentials read-only, using paths that exist in the container.

Inside a container, localhost refers to the container itself. Compose provides the host name `host.docker.internal`. Use it only if your host model is reachable there through a trusted interface. For a loopback-only model, running OpenSRE directly on the same host avoids changing model network exposure.

## 3. Verify one read-only staging source

Select an installed tool-capable model in setup if needed. Leave the shell with `/exit`. Replace Kubernetes with a source you control. Review the configured cluster and namespace before connecting. Verification contacts the selected service.

~~~sh
uv run --frozen opensre setup
uv run --frozen opensre integrations setup kubernetes
uv run --frozen opensre integrations verify kubernetes
uv run --frozen opensre investigate --list-sources
uv run --frozen opensre investigate --source kubernetes --tool kubernetes_list_pods --confirm-reads --max-reads 1 "Which sampled pods are not ready?"
~~~

Check each approval prompt and the run's source list. A one-tool check should not establish a probable cause. For a full investigation allow additional relevant tools explicitly. Use [investigation policy and diagnostic controls](docs/custom-investigations.mdx) to constrain sources, tools, confirmation, time and reads. General chat and setup have separate permissions.

~~~sh
uv run --frozen opensre investigate -i --source kubernetes --confirm-reads --max-reads 6
~~~

Ask about the affected service, request a comparison with healthy peers, then try `/scope`, `/compare`, `/report incident.md` and `/exit`. Keep automatic watchers and notification delivery off during initial tests.

## 4. Acceptance and rollback

Record the Git revision, image ID, model version, source selectors and UTC windows for each trial. Test a known incident, a healthy control, incomplete telemetry and competing causes in staging. Use [reviewed incident benchmarks](docs/custom-investigations.mdx#benchmark-reviewed-incidents) and compare the result to the previous release on the same cases. Use `opensre --json incidents benchmark candidate/cases.json --baseline previous/cases.json` to inspect individual regressions and changes in p95 duration, read count and diagnosis quality. Add any required `--source` selectors before `benchmark`. Review every false diagnosis, missed cause and failed run. Confirm that missing data stays visible and that operator-denied reads do not run. Real production accuracy requires representative cases and operator review.

Before upgrading, tag the previous local image with a unique version and back up the private volumes while no process is writing. Build a candidate and run the smoke test and staging trials first. If a check fails, stop new jobs and run the previously accepted image using the same mounts. Restore a compatible backup if state formats changed. Keep backups private. Never run `docker compose down -v` during a routine upgrade.
