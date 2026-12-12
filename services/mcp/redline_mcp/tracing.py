"""Spans to Application Insights when a connection string is set; otherwise nothing."""

import os


def configure_tracing(service: str) -> bool:
    connection = os.environ.get("APPLICATIONINSIGHTS_CONNECTION_STRING", "")
    if not connection:
        return False
    from azure.monitor.opentelemetry import configure_azure_monitor
    from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
    from opentelemetry.sdk.resources import Resource

    configure_azure_monitor(
        connection_string=connection,
        resource=Resource.create({"service.name": service}),
        sampling_ratio=1.0,
        disable_logging=True,
        disable_metrics=True,
    )
    HTTPXClientInstrumentor().instrument()
    return True
