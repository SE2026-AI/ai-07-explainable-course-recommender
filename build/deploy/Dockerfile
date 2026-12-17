# Image chạy API AI-07. Build từ thư mục gốc của repo:
#   docker build -f build/deploy/Dockerfile -t ai07-api .
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Cài thư viện trước, copy mã nguồn sau: đổi mã nguồn không phải cài lại thư viện.
COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY src/ ./src/
COPY tools/ ./tools/
COPY data/ ./data/
COPY alembic.ini ./
COPY migrations/ ./migrations/
COPY pytest.ini ./

# Không chạy bằng root.
RUN useradd --create-home --shell /usr/sbin/nologin app && chown -R app:app /app
USER app

EXPOSE 8000

# Không ghi access log: dòng log truy cập của uvicorn chứa IP và cả query string, ví dụ email trong
# GET /v2/admin/users?email=... (hợp đồng v2 mục 2.5). Log của ứng dụng vẫn ghi, với email đã che.
CMD ["uvicorn", "src.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
