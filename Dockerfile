FROM python:3.12-slim AS base

LABEL org.opencontainers.image.title="t-apit-evalbench" \
      org.opencontainers.image.description="Multidimensional Reliability & Semantic Oracle Evaluation Benchmark for AI-Generated REST API Tests" \
      org.opencontainers.image.version="1.0.0" \
      org.opencontainers.image.source="https://github.com/Geedie/t-apit-evalbench" \
      org.opencontainers.image.licenses="MIT"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY pyproject.toml README.md ./
COPY sut ./sut
COPY generators ./generators
COPY harness ./harness
COPY metrics ./metrics
COPY stats ./stats
COPY evalbench ./evalbench
COPY fault_catalog ./fault_catalog

FROM base AS test
RUN pip install --no-cache-dir --upgrade pip setuptools wheel && \
    pip install --no-cache-dir ".[docker,dev]"
COPY tests ./tests
RUN useradd --create-home --shell /bin/bash appuser && \
    mkdir -p /reports && \
    chown -R appuser:appuser /app /reports
USER appuser
ENTRYPOINT ["pytest"]
CMD ["-v"]

FROM base AS runtime
ENV MPLCONFIGDIR=/tmp/matplotlib \
    TMPDIR=/tmp
RUN apt-get update && \
    apt-get upgrade -y --no-install-recommends && \
    rm -rf /var/lib/apt/lists/* && \
    pip install --no-cache-dir --upgrade pip setuptools wheel && \
    pip install --no-cache-dir ".[docker]" && \
    useradd --create-home --shell /bin/bash appuser && \
    mkdir -p /reports && \
    chown -R appuser:appuser /app /reports

USER appuser
VOLUME ["/reports"]

ENTRYPOINT ["t-apit-eval"]
CMD ["run", "--provider", "replay", "--runs", "3", "--output", "/reports", "--enforce-gate"]

FROM runtime AS sut-server
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=5 \
    CMD python -c "import http.client, sys; c = http.client.HTTPConnection('127.0.0.1', 8000, timeout=2); c.request('GET', '/readyz'); sys.exit(0 if c.getresponse().status == 200 else 1)"
ENTRYPOINT ["uvicorn"]
CMD ["sut.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
