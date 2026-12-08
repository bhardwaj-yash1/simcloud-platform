FROM node:22-alpine AS ui-builder
WORKDIR /ui
COPY frontend/package.json ./
RUN npm install
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim-bookworm
WORKDIR /app
COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r ./backend/requirements.txt

COPY --from=ui-builder /ui/dist /app/frontend/dist
COPY lambda/ /app/lambda/
COPY backend/ /app/backend/

ENV PYTHONUNBUFFERED=1
ENV WORKER_CONCURRENCY=4
EXPOSE 8000

WORKDIR /app/backend
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
