"""OpenTelemetry: one connected trace per review, sent to Application Insights.

`POST /reviews` stores the request's W3C trace context on the review. Every job that runs the review,
the first one and each resume after an approval, continues it, so the API request, the worker, the
graph nodes and the model calls share one trace ID. Spans carry IDs, models, token counts and cost,
never contract text or exception messages. Without a connection string everything here is a no-op.
"""

import functools
import logging
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from typing import Any

from fastapi import FastAPI
from langgraph.errors import GraphBubbleUp
from opentelemetry import context as otel_context
from opentelemetry import propagate, trace
from opentelemetry.context import Context
from opentelemetry.trace import Span, Status, StatusCode

from app.settings import Settings

log = logging.getLogger("app.observability")
tracer = trace.get_tracer("app")


def configure_tracing(service: str, settings: Settings, app: FastAPI | None = None) -> bool:
    """Export spans as `service`; returns False (and does nothing) without a connection string."""
    connection = settings.applicationinsights_connection_string.get_secret_value()
    if not connection:
        return False
    # Imported here: the distro is slow to import and unused locally without a connection string.
    from azure.monitor.opentelemetry import configure_azure_monitor
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
    from opentelemetry.sdk.resources import Resource

    configure_azure_monitor(
        connection_string=connection,
        resource=Resource.create({"service.name": service}),
        sampling_ratio=1.0,
        disable_logging=True,  # logs stay local, and redacted
        disable_metrics=True,
    )
    HTTPXClientInstrumentor().instrument()
    if app is not None:
        FastAPIInstrumentor.instrument_app(app, excluded_urls="health")
    log.info("tracing to Application Insights as %s", service)
    return True


def shutdown_tracing() -> None:
    """Send what is still buffered (the worker exits without running exit handlers)."""
    if shutdown := getattr(trace.get_tracer_provider(), "shutdown", None):
        shutdown()


def current_context() -> Context:
    return otel_context.get_current()


def current_traceparent() -> str | None:
    """The active span's W3C `traceparent`, to store and continue later."""
    carrier: dict[str, str] = {}
    propagate.inject(carrier)
    return carrier.get("traceparent")


def context_from(traceparent: str | None) -> Context | None:
    return propagate.extract({"traceparent": traceparent}) if traceparent else None


@contextmanager
def span(
    name: str, *, parent: Context | None = None, attributes: Mapping[str, Any] | None = None
) -> Iterator[Span]:
    """A span under `parent` (default: the current one). Failures record the error type only."""
    with tracer.start_as_current_span(
        name,
        context=parent,
        attributes={k: v for k, v in (attributes or {}).items() if v is not None},
        record_exception=False,
        set_status_on_exception=False,
    ) as current:
        try:
            yield current
        except GraphBubbleUp:  # a graph pausing for approval, not a failure
            raise
        except Exception as err:
            current.set_status(Status(StatusCode.ERROR, type(err).__name__))
            raise


def traced(name: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Run the decorated function inside a span called `name`."""

    def decorate(function):  # type: ignore[no-untyped-def]
        @functools.wraps(function)
        def inner(*args: Any, **kwargs: Any) -> Any:
            with span(name):
                return function(*args, **kwargs)

        return inner

    return decorate
