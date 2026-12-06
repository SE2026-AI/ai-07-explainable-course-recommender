#!/usr/bin/env sh
# Chạy thử live: PostgreSQL (Docker) + nạp dữ liệu + API ở http://127.0.0.1:8000. Chạy từ thư mục gốc repo.
# Máy đã có PostgreSQL khác chiếm cổng 5432 thì đặt POSTGRES_PORT, ví dụ: POSTGRES_PORT=55432 sh scripts/live.sh
set -e
PORT="${POSTGRES_PORT:-5432}"
# Project/volume riêng cho chạy thử, tách khỏi database dev/production đang dùng.
POSTGRES_PORT="$PORT" docker compose -p ai07-live -f build/deploy/docker-compose.yml up -d --wait db
export DATABASE_URL="postgresql+psycopg://coursereco:coursereco@localhost:$PORT/course_recommender"
# Mẫu CHỈ dùng cho môi trường dev local (tối thiểu 32 ký tự); môi trường thật phải đặt khóa ngẫu nhiên riêng.
export IP_HASH_KEY="${IP_HASH_KEY:-dev-only-ip-hash-key-replace-in-prod-min-32-chars}"
python -m tools.build_db
exec python -m uvicorn src.api.main:app --port 8000
