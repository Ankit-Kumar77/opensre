from integrations.metrics_endpoint import MetricsEndpoint
from integrations.nginx.client import NginxClient
from integrations.verification import register_probe_verifier

verify_nginx = register_probe_verifier("nginx", config=MetricsEndpoint.parse, client=NginxClient)
