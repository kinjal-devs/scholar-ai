FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libmagic1 && rm -rf /var/lib/apt/lists/*
COPY backend/requirements-docker.txt /app/requirements.txt
RUN pip install -r /app/requirements.txt
COPY backend /app/backend
RUN mkdir -p /data/uploads
ENV SCHOLAR_DATA_DIR=/data
EXPOSE 8001
CMD ["uvicorn", "backend.selfhosted:app", "--host", "0.0.0.0", "--port", "8001"]
