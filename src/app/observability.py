"""Observabilidade: spans OpenTelemetry (OTLP -> CloudWatch/collector), métricas EMF
para CloudWatch e logs estruturados por passo. Sem OTel instalado, degrada para log.
"""
import json
import logging
import time
from contextlib import contextmanager

from app.config import get_settings

log = logging.getLogger("audit.observability")

_tracer = None
_initialized = False

EMF_NAMESPACE = "audit-pipeline"


def init_tracing():
    """Configura TracerProvider com exporter OTLP quando AUDIT_OTEL_ENDPOINT está definido."""
    global _tracer, _initialized
    if _initialized:
        return _tracer
    _initialized = True
    s = get_settings()
    if not s.otel_endpoint:
        return None
    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        provider = TracerProvider()
        provider.add_span_processor(
            BatchSpanProcessor(OTLPSpanExporter(endpoint=s.otel_endpoint, insecure=True))
        )
        trace.set_tracer_provider(provider)
        _tracer = trace.get_tracer("audit.worker", "1.0.0")
        log.info("OTel tracing habilitado -> %s", s.otel_endpoint)
    except ImportError as exc:
        log.warning("SDK/exporter OTel indisponível (%s); usando apenas logs", exc)
        _tracer = None
    return _tracer


def emit_emf(step: str, duration_ms: float, attrs: dict) -> None:
    """Embedded Metric Format: stdout capturado pelo CloudWatch Agent."""
    s = get_settings()
    if not s.emf_enabled:
        return
    metric = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [{
                "Namespace": EMF_NAMESPACE,
                "Dimensions": [["tenant", "step"]],
                "Metrics": [{"Name": "duration_ms", "Unit": "Milliseconds"}],
            }],
        },
        "tenant": str(attrs.get("tenant", "default")),
        "step": step,
        "duration_ms": duration_ms,
    }
    print(json.dumps(metric, flush=True))


@contextmanager
def timed(step: str, **attrs):
    """Mede um passo do pipeline; yields span (ou None) para atributos dinâmicos."""
    tracer = init_tracing()
    t0 = time.perf_counter()
    ok = True
    try:
        if tracer is not None:
            with tracer.start_as_current_span(step) as span:
                for k, v in attrs.items():
                    span.set_attribute(k, str(v))
                yield span
        else:
            yield None
    except Exception:
        ok = False
        raise
    finally:
        ms = round((time.perf_counter() - t0) * 1000, 2)
        log.info("step=%s duration_ms=%s ok=%s %s", step, ms, ok, attrs)
        if ok:
            emit_emf(step, ms, attrs)
