# Production container. Runtime is stdlib-only; pytest is installed so the image can self-verify.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
COPY tests ./tests
COPY data ./data

RUN pip install ".[dev]" \
 && python -m pytest -q          # build fails if any invariant/unit test regresses

RUN useradd --create-home runner && mkdir -p /app/results && chown -R runner /app/results
USER runner

# default: run the 50-client / 24-month simulation, verify the audit log, write reports
CMD ["pms", "run", "--data", "data/market.csv", "--data-kind", "nav", "--out", "/app/results"]
