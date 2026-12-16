ARG NODE_IMAGE=node:22-slim
ARG PYTHON_IMAGE=python:3.12-slim

# Stage 1: build the web UI
FROM ${NODE_IMAGE} AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# Stage 2: Python app
FROM ${PYTHON_IMAGE}
WORKDIR /app
ENV PYTHONUNBUFFERED=1 ANALYST_DB=/data/analyst.db ANALYST_STATIC=/app/web/dist
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY analyst/ ./analyst/
COPY config.example.yaml ./
COPY --from=web /web/dist ./web/dist
VOLUME /data
EXPOSE 8000
CMD ["uvicorn", "analyst.web:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
