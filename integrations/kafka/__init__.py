"""Shared Kafka integration helpers.

Provides configuration, connectivity validation, and read-only diagnostic
queries for Kafka clusters. All operations are read-only: topic metadata,
consumer group lag, and broker health. No produce or consume operations.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from time import monotonic
from typing import Any

from core.tool_framework.utils import tool_unavailable
from integrations._validation_helpers import report_validation_failure
from integrations.kafka.config import (
    DEFAULT_KAFKA_SECURITY_PROTOCOL,
)
from integrations.kafka.config import (
    KafkaConfig as KafkaConfig,
)
from integrations.kafka.config import (
    build_kafka_config as build_kafka_config,
)
from integrations.kafka.config import (
    classify as classify,
)
from integrations.kafka.config import (
    kafka_config_from_env as kafka_config_from_env,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class KafkaValidationResult:
    """Result of validating a Kafka integration."""

    ok: bool
    detail: str


def kafka_is_available(sources: dict[str, dict]) -> bool:
    """Check if Kafka integration params are present in available sources."""
    return bool(sources.get("kafka", {}).get("connection_verified"))


def kafka_extract_params(sources: dict[str, dict]) -> dict[str, Any]:
    """Extract Kafka connection params from resolved integrations.

    Credentials are resolved from the integration store or environment, so the
    LLM never needs to supply bootstrap_servers or SASL credentials directly.
    """
    kf = sources.get("kafka", {})
    return {
        "bootstrap_servers": str(kf.get("bootstrap_servers", "")).strip(),
        "security_protocol": str(
            kf.get("security_protocol") or DEFAULT_KAFKA_SECURITY_PROTOCOL
        ).strip(),
        "sasl_mechanism": str(kf.get("sasl_mechanism", "")).strip(),
        "sasl_username": str(kf.get("sasl_username", "")).strip(),
        "sasl_password": str(kf.get("sasl_password", "")).strip(),
    }


def _get_admin_client(config: KafkaConfig) -> Any:
    """Create a confluent_kafka AdminClient from config."""
    from confluent_kafka.admin import AdminClient

    conf: dict[str, Any] = {
        "bootstrap.servers": config.bootstrap_servers,
        "security.protocol": config.security_protocol,
        "socket.timeout.ms": int(config.timeout_seconds * 1000),
        "request.timeout.ms": int(config.timeout_seconds * 1000),
    }
    if config.sasl_mechanism:
        conf["sasl.mechanism"] = config.sasl_mechanism
    if config.sasl_username:
        conf["sasl.username"] = config.sasl_username
    if config.sasl_password:
        conf["sasl.password"] = config.sasl_password
    return AdminClient(conf)


def _get_consumer(config: KafkaConfig) -> Any:
    """Create a confluent_kafka Consumer for metadata queries."""
    from confluent_kafka import Consumer

    conf: dict[str, Any] = {
        "bootstrap.servers": config.bootstrap_servers,
        "security.protocol": config.security_protocol,
        "group.id": f"opensre-internal-{config.integration_id or 'readonly'}",
        "enable.auto.commit": False,
        "allow.auto.create.topics": False,
        "auto.offset.reset": "latest",
        "socket.timeout.ms": int(config.timeout_seconds * 1000),
        "request.timeout.ms": int(config.timeout_seconds * 1000),
    }
    if config.sasl_mechanism:
        conf["sasl.mechanism"] = config.sasl_mechanism
    if config.sasl_username:
        conf["sasl.username"] = config.sasl_username
    if config.sasl_password:
        conf["sasl.password"] = config.sasl_password
    return Consumer(conf)


def validate_kafka_config(config: KafkaConfig) -> KafkaValidationResult:
    """Validate Kafka connectivity by listing topics."""
    if not config.bootstrap_servers:
        return KafkaValidationResult(ok=False, detail="Kafka bootstrap_servers is required.")

    try:
        admin = _get_admin_client(config)
        metadata = admin.list_topics(timeout=config.timeout_seconds)
        topic_count = len(metadata.topics)
        broker_count = len(metadata.brokers)
        return KafkaValidationResult(
            ok=True,
            detail=(
                f"Connected to Kafka cluster with {broker_count} broker(s) "
                f"and {topic_count} topic(s)."
            ),
        )
    except Exception as err:
        report_validation_failure(
            err,
            logger=logger,
            integration="kafka",
            method="validate_kafka_config",
        )
        return KafkaValidationResult(ok=False, detail=f"Kafka connection failed: {err}")


def get_topic_health(
    config: KafkaConfig,
    topic: str | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """Retrieve topic partition health: offsets, replicas, ISR status.

    Read-only: uses cluster metadata. If topic is None, returns stats for
    all topics up to max_results.
    """
    if not config.is_configured:
        return tool_unavailable("kafka", "Not configured.")

    effective_limit = min(limit or config.max_results, config.max_results)
    try:
        admin = _get_admin_client(config)
        # Named metadata requests can auto-create unknown topics on some brokers.
        # Filter the existing catalog locally for every surface, including chat.
        metadata = admin.list_topics(timeout=config.timeout_seconds)

        partial = False
        topics: list[dict[str, Any]] = []
        for tname, tmeta in metadata.topics.items():
            if tname.startswith("__") or (topic and tname != topic):
                continue
            if len(topics) >= effective_limit:
                partial = True
                break
            partitions: list[dict[str, Any]] = []
            for pid, pmeta in tmeta.partitions.items():
                if len(partitions) >= config.max_results:
                    partial = True
                    break
                partitions.append(
                    {
                        "id": pid,
                        "leader": pmeta.leader,
                        "replicas": list(pmeta.replicas),
                        "isr": list(pmeta.isrs),
                        "under_replicated": len(pmeta.isrs) < len(pmeta.replicas),
                    }
                )
            topics.append(
                {
                    "name": tname,
                    "partition_count": len(tmeta.partitions),
                    "partitions": partitions,
                }
            )
        return {
            "source": "kafka",
            "available": True,
            "broker_count": len(metadata.brokers),
            "partial": partial,
            "topics_returned": len(topics),
            "cluster_topic_count": len(metadata.topics),
            "topics": topics,
        }
    except Exception as err:
        report_validation_failure(
            err,
            logger=logger,
            integration="kafka",
            method="get_topic_health",
        )
        return tool_unavailable("kafka", str(err))


def get_consumer_group_lag(
    config: KafkaConfig,
    group_id: str,
) -> dict[str, Any]:
    """Retrieve consumer group lag per partition.

    Read-only: queries committed offsets and compares to high watermarks.
    """
    if not config.is_configured:
        return tool_unavailable("kafka", "Not configured.")

    try:
        from confluent_kafka import TopicPartition

        try:
            # confluent-kafka >=2.15.0 moved this class out of the public
            # confluent_kafka.admin namespace (now private there as
            # _ConsumerGroupTopicPartitions); the library's own
            # list_consumer_group_offsets docstring points at this location.
            from confluent_kafka._model import (
                ConsumerGroupTopicPartitions,  # type: ignore[attr-defined]
            )
        except ImportError:
            from confluent_kafka.admin import (  # type: ignore[attr-defined,no-redef]
                ConsumerGroupTopicPartitions,
            )

        admin = _get_admin_client(config)
        consumer = _get_consumer(config)

        try:
            deadline = monotonic() + config.timeout_seconds
            group_offsets = admin.list_consumer_group_offsets(
                [ConsumerGroupTopicPartitions(group_id)]
            )
            group_result = None
            for group_future in group_offsets.values():
                group_result = group_future.result(timeout=max(0.0, deadline - monotonic()))

            partial = False
            lag_info: list[dict[str, Any]] = []
            for tp in group_result.topic_partitions if group_result else []:
                remaining = deadline - monotonic()
                if remaining <= 0 or len(lag_info) >= config.max_results:
                    partial = True
                    break
                if tp.error or tp.offset < 0:
                    partial = True
                    continue
                lo, hi = consumer.get_watermark_offsets(
                    TopicPartition(tp.topic, tp.partition),
                    timeout=remaining,
                )
                if not lo <= tp.offset <= hi:
                    partial = True
                    continue
                committed = tp.offset
                lag = max(0, hi - committed)
                lag_info.append(
                    {
                        "topic": tp.topic,
                        "partition": tp.partition,
                        "committed_offset": committed,
                        "high_watermark": hi,
                        "lag": lag,
                    }
                )

            total_lag = sum(p["lag"] for p in lag_info)
            return {
                "source": "kafka",
                "available": True,
                "group_id": group_id,
                "total_lag": total_lag if lag_info and not partial else None,
                "partial": partial,
                "partitions": lag_info,
            }
        finally:
            consumer.close()
    except Exception as err:
        report_validation_failure(
            err,
            logger=logger,
            integration="kafka",
            method="get_consumer_group_lag",
        )
        return tool_unavailable("kafka", str(err))
