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
RUN pip install --no-cache-dir ".[docker,dev]"
COPY tests ./tests
RUN useradd --create-home --shell /bin/bash appuser && \
    mkdir -p /reports && \
    chown -R appuser:appuser /app /reports
USER appuser
ENTRYPOINT ["pytest"]
CMD ["-v"]

FROM base AS runtime
RUN pip install --no-cache-dir ".[docker]" && \
    useradd --create-home --shell /bin/bash appuser && \
    mkdir -p /reports && \
    chown -R appuser:appuser /app /reports

USER appuser
VOLUME ["/reports"]

ENTRYPOINT ["t-apit-eval"]
CMD ["run", "--provider", "replay", "--runs", "3", "--output", "/reports", "--enforce-gate"]
