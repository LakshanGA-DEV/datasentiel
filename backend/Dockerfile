# Build from the repository root: docker build -f backend/Dockerfile .
FROM python:3.13-slim AS build
WORKDIR /src
RUN python -m venv /venv
COPY backend/requirements.lock ./
RUN /venv/bin/pip install --no-cache-dir --require-hashes -r requirements.lock

FROM python:3.13-slim
ENV PATH=/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    DS_DATA_DIR=/data DS_SAMPLE_DIR=/srv/sample_data
RUN useradd --uid 10001 --create-home sentinel && install -d -o sentinel /data
COPY --from=build /venv /venv
WORKDIR /srv/backend
COPY backend/alembic.ini ./
COPY backend/migrations migrations
COPY backend/app app
COPY backend/datasentinel_engine datasentinel_engine
COPY sample_data /srv/sample_data
USER sentinel
VOLUME /data
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]
