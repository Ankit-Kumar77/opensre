"""Direct Loki connection settings, independent of Grafana datasource configuration."""

from typing import Final

LOKI_URL_ENV: Final = "LOKI_URL"
LOKI_LABELS_ENV: Final = "LOKI_LABELS"
LOKI_TENANT_ID_ENV: Final = "LOKI_TENANT_ID"
LOKI_TOKEN_ENV: Final = "LOKI_TOKEN"
LOKI_USERNAME_ENV: Final = "LOKI_USERNAME"
