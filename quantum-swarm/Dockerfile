# Phase 1 image: runs the test suite. Runtime services are added in later phases.
FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
COPY config ./config
COPY schemas ./schemas
COPY tests ./tests
RUN pip install --no-cache-dir -e ".[dev]"
RUN useradd --create-home qs && chown -R qs /app
USER qs
CMD ["pytest"]
