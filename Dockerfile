# syntax=docker/dockerfile:1

# Build step with a shell and pip to install the packages
FROM dhi.io/python:3.14-debian13-dev@sha256:09f6e5caa33cbe3f56085362fe1bc3dd4ecef63c1919d5603a23074d05f9cb70 AS builder
RUN python -m venv /venv
ENV PATH="/venv/bin:$PATH"
RUN --mount=type=cache,target=/root/.cache/pip \
    --mount=type=bind,source=requirements.txt,target=requirements.txt \
    pip install -r requirements.txt

# Run step with no shell and no admin rights so there's little to break into
FROM dhi.io/python:3.14-debian13@sha256:ae5650b3446e4af6b9e812cf3dd87d057c3c9a58b496a789a6faf452d60ba5a9
WORKDIR /app
ENV PATH="/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
COPY --from=builder /venv /venv
COPY .streamlit/config.toml .streamlit/config.toml
COPY src ./src
EXPOSE 8080
CMD ["streamlit", "run", "src/dashboard/main.py", \
     "--server.port=8080", \
     "--server.address=0.0.0.0", \
     "--server.headless=true", \
     "--server.fileWatcherType=none", \
     "--browser.gatherUsageStats=false", \
     "--secrets.files=/secrets/secrets.toml"]
