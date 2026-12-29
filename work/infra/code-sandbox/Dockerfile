# V1 Python test runner. Build locally before enabling Docker-backed Code execution.
FROM python:3.15-slim
RUN pip install --no-cache-dir pytest==8.4.2
COPY infra/code-sandbox/pytest_runner.py /opt/falcon/pytest_runner.py
WORKDIR /workspace
USER 65534:65534
