#!/usr/bin/env bash
# Khôi phục database AI-07 từ một bản sao lưu của backup.sh (OPS-1). Hướng dẫn: docs/setup.md mục 9.
#
#   build/deploy/restore.sh /var/backups/ai07/ai07-20261216-023000.dump
#   build/deploy/restore.sh ai07-20261216-023000.dump.age ~/.config/age/ai07.key   # bản mã hóa ở nơi thứ hai
#
# GHI ĐÈ toàn bộ dữ liệu đang có bằng dữ liệu trong bản sao lưu, trong một transaction: lỗi giữa chừng thì
# database giữ nguyên như trước. Web và API tạm dừng trong lúc khôi phục.
set -euo pipefail

if [ $# -lt 1 ]; then
    echo "Dùng: $0 <file.dump | file.dump.age> [file khóa age]" >&2
    exit 2
fi
here=$(cd "$(dirname "$0")" && pwd)
compose=(docker compose -f "$here/docker-compose.prod.yml")
file=$1

if [[ $file == *.age ]]; then
    key=${2:?Bản .age cần file khóa bí mật của age}
    plain=$(mktemp)
    trap 'rm -f "$plain"' EXIT
    age -d -i "$key" -o "$plain" "$file"
    file=$plain
fi

"${compose[@]}" exec -T db pg_restore --list < "$file" > /dev/null
"${compose[@]}" stop caddy api
"${compose[@]}" exec -T db sh -c \
    'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner --single-transaction' < "$file"
# Bản sao lưu cũ hơn mã nguồn đang chạy thì nâng lược đồ lên; đã mới nhất thì lệnh không làm gì.
"${compose[@]}" run --rm api python -m tools.migrate
"${compose[@]}" up -d --wait api caddy
echo "$(date -Iseconds) đã khôi phục từ $1"
