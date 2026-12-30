FROM node:24-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
WORKDIR /srv
COPY backend/pyproject.toml backend/constraints.txt ./
COPY backend/app ./app
COPY backend/data ./data
RUN pip install --no-cache-dir --constraint constraints.txt --editable .
COPY --from=web /web/dist ./web
ENV ROUTEWISE_WEB_DIR=/srv/web PYTHONUNBUFFERED=1
USER nobody
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/api/health')"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
