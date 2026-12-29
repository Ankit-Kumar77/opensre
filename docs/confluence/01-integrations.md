# OpenSRE integrations and connection guide

## Purpose and scope

OpenSRE supports infrastructure investigation, evidence collection and probable root cause analysis through an approved LLM. This guide covers the custom branch, not the upstream hosted product.

The table describes implementation available in source. It does not certify that each integration is configured, reachable or validated on EC2. Record the owner, environment and verification date for each deployed connection.

## Connect and verify

Run from the OpenSRE folder with the virtual environment active.

```bash
source .venv/bin/activate
opensre integrations list
opensre integrations setup <service>
opensre integrations verify <service>
opensre investigate --list-sources
```

Use a canonical service ID from the table. Setup collects connection details. Verification contacts the service. The source preview lists permitted diagnostic tools without calling the model or reading diagnostics. Use the exact service:instance selector displayed for named instances.

## Investigation integrations

| Integration / service ID | Evidence and use | Connection requirements | Scope and limitations |
| --- | --- | --- | --- |
| Kubernetes / kubernetes | Pods, readiness, restarts, logs, events, workloads, services and capacity | Kubeconfig file or inline YAML, optional context, namespace defaulting to default | Grant only required read permissions. EC2 needs its own cluster connectivity and credentials. |
| Grafana / grafana | Available datasource queries, dashboards and observability evidence | Grafana instance URL, service account read token, TLS verification and optional CA bundle | Grafana datasource access determines what can be queried. |
| VictoriaMetrics / victoriametrics | Metrics, historical comparisons, trends and SLO analysis | Base URL and optional bearer token | Connect to the query endpoint. Historical analysis requires an explicit expression. |
| Aerospike / aerospike | Exported operational metrics for investigation | Aerospike Prometheus exporter base URL and optional bearer token | This connector reads exporter metrics. It does not run database administration commands. |
| YugabyteDB / yugabytedb | Exported database operational metrics | Metrics base URL and optional bearer token | Metrics evidence does not provide unrestricted SQL access. |
| OpenTelemetry / opentelemetry | Collector operational metrics | Collector metrics base URL and optional bearer token | Not an OTLP ingestion receiver or automatic access to all application traces. |
| Loki / loki | Scoped application and infrastructure logs | Base URL, required fixed label JSON, optional tenant, token and Basic username | Labels restrict queries. Optional Basic username uses token as password. |
| Linux host / linux_host | CPU, memory, filesystem and other exported host metrics | Node Exporter base URL and optional bearer token | Remote host diagnostics use exporter data, not arbitrary SSH. |
| DNS / dns | DNS answers and expected-address checks | Hostname, optional resolver and expected answers | Diagnosis uses configured targets. It does not change DNS records. |
| HTTP/TCP/TLS / endpoint_probe | Endpoint availability, transport and TLS evidence | HTTP/S health URL, tcp://host:port or tls://host:port, pinned IP required for hostnames | Uses configured targets. It is not an unrestricted scanner. |
| NGINX / nginx | Prometheus exporter operational metrics | NGINX exporter base URL and optional bearer token | Access logs require a separate log source such as Loki. |
| Terraform / terraform | Analysis of an exported plan | Local plan JSON path and optional service name | Does not run terraform apply. Prepare the export outside the investigation. |
| AWS / aws | Available AWS diagnostic evidence | Region and supported ambient credentials, assumed role or key-based setup | Available evidence depends on IAM grants and registered diagnostic tools. Prefer an EC2 instance role. |
| Alertmanager / alertmanager | Alert context | URL and supported bearer or Basic authentication | Reading alerts and enabling an inbound investigation watcher are separate operations. |
| GitHub / github | Repository, change and workflow context through configured MCP toolsets | MCP mode/URL, token and selected toolsets | General chat access does not guarantee admission to scoped investigations. Check --list-sources. |
| OpenSearch / opensearch | Search and operational evidence | URL and API key or Basic authentication | Elasticsearch compatibility must be verified against the actual deployment. |
| Tempo / tempo | Trace evidence | Configure using the service setup wizard | Verify the backend and available tools before promising trace coverage. |
| Argo CD / argocd and Helm / helm | Deployment and release context | Configure each service separately | Use the tools permitted by the installed version and local policy. |

### Check Kubernetes capacity

Use `kubernetes_capacity` when a workload cannot scale or a pod is waiting for storage. First run `opensre investigate --list-sources` and confirm the tool appears for the intended source. Substitute the exact named instance when applicable.

```bash
opensre investigate --source kubernetes --tool kubernetes_capacity --max-reads 1 --confirm-reads "Check HPA targets and scaling conditions in the configured namespace."
```

| Requested resource | Required namespace access | Evidence to inspect |
| --- | --- | --- |
| `hpa` | List HorizontalPodAutoscalers in the autoscaling API | Replica targets and scaling conditions |
| `pvc` | List PersistentVolumeClaims in the core API | Binding phase and storage capacity |

Each read covers one page of up to 50 objects of one resource type. Request claims separately if needed. An unavailable result leaves capacity unknown. Check the context, namespace, API connectivity and list permissions before retrying. A failed read returns generic guidance. The tool reports a generic error through the existing error reporter without forwarding the original SDK exception.

## Example connections

### Grafana

```bash
opensre integrations setup grafana
opensre integrations verify grafana
opensre investigate --list-sources
```

Enter the Grafana URL and read token. Keep TLS verification enabled. Supply the approved CA bundle for internal certificates.

### Aerospike

```bash
opensre integrations setup aerospike
opensre integrations verify aerospike
opensre investigate --source aerospike --minutes 30 --max-reads 6 "Investigate Aerospike health using the configured exporter evidence."
```

Enter the exporter base URL, not the Aerospike database client port. An accessible exporter may still lack a metric needed to prove a hypothesis.

### Kubernetes

```bash
kubectl config current-context
kubectl get pods
opensre integrations setup kubernetes
opensre integrations verify kubernetes
opensre investigate --source kubernetes --tool kubernetes_list_pods --confirm-reads --max-reads 1 "Which sampled pods are not ready?"
```

Local kubectl investigation is also available through interactive shell tools. It requires kubectl on EC2 and a working cluster context, but does not require an OpenSRE Kubernetes integration.

## Operator ownership

Select sources explicitly for production investigations. Restrict accounts, tokens and namespaces at their source. Connector configuration and authentication remain necessary even when the LLM is hosted locally. Verify each connection under the same Linux user that runs OpenSRE. Integration removal uses opensre integrations remove <service> and should be performed only when intended.

## Additional inherited integrations

The following registry inventory lists additional capabilities present in the codebase. Availability, setup, diagnostic admission and production validation vary by service. Use opensre integrations --help and the source preview to determine support in the installed revision.

`aerospike`, `airflow`, `alertmanager`, `alicloud`, `argocd`, `aws`, `azure`, `azure_sql`, `betterstack`, `bitbucket`, `buzz`, `clickhouse`, `coralogix`, `dagster`, `datadog`, `discord`, `dns`, `endpoint_probe`, `github`, `gitlab`, `google_docs`, `grafana`, `groundcover`, `helm`, `honeycomb`, `incident_io`, `jenkins`, `jira`, `kafka`, `kubernetes`, `linux_host`, `loki`, `mariadb`, `mongodb`, `mongodb_atlas`, `mysql`, `new_relic`, `nginx`, `openobserve`, `opensearch`, `opentelemetry`, `opsgenie`, `pagerduty`, `postgresql`, `posthog`, `posthog_mcp`, `prefect`, `rabbitmq`, `railway`, `rds`, `redis`, `rocketchat`, `sentry`, `sentry_mcp`, `servicenow`, `signoz`, `slack`, `smtp`, `snowflake`, `splunk`, `supabase`, `telegram`, `tempo`, `temporal`, `terraform`, `tracer`, `trello`, `twilio`, `vercel`, `victoria_logs`, `victoriametrics`, `whatsapp`, `x_mcp`, `yandex_cloud`, `yugabytedb`.
