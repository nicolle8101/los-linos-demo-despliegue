FROM python:3.13-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=10000 \
    OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
COPY requirements.txt requirements-ml.txt ./
RUN pip install --no-cache-dir -r requirements-ml.txt
COPY app ./app
COPY templates ./templates
COPY static ./static
COPY scripts ./scripts
COPY artifacts ./artifacts
EXPOSE 10000
CMD ["sh", "-c", "python scripts/download_private_models.py && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-10000} --workers 1"]
