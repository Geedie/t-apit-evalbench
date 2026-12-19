FROM python:3.12-slim

WORKDIR /app

COPY . .
RUN pip install --no-cache-dir .

ENTRYPOINT ["t-apit-eval"]
CMD ["run", "--provider", "replay", "--runs", "3", "--output", "/reports", "--enforce-gate"]
