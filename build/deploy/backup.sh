#!/usr/bin/env bash
# Sao lưu database AI-07 (OPS-1). Hướng dẫn: docs/setup.md mục 9.
#
#   build/deploy/backup.sh
#
# Chạy hằng ngày bằng cron của người vận hành, ví dụ 02:30:
#   30 2 * * * /opt/ai-07/build/deploy/backup.sh >> /var/log/ai07-backup.log 2>&1
#
# - pg_dump dạng custom (-Fc) vào BACKUP_DIR, quyền 600: bản sao lưu chứa dữ liệu cá nhân của sinh viên.
# - Kiểm bản dump đọc lại được trước khi coi là xong.
# - Giữ BACKUP_KEEP_DAYS ngày (mặc định 14), xóa bản cũ hơn.
# - Nếu có BACKUP_AGE_RECIPIENT và BACKUP_REMOTE: mã hóa bằng age (khóa công khai, nên máy chủ không giải mã
#   được) rồi chép sang nơi thứ hai bằng rclone, cũng chỉ giữ BACKUP_KEEP_DAYS ngày.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
compose=(docker compose -f "$here/docker-compose.prod.yml")
# Đọc một biến từ .env mà không chạy file đó như script.
setting() { sed -n "s/^$1=//p" "$here/.env" | tail -n 1; }

backup_dir=$(setting BACKUP_DIR); backup_dir=${backup_dir:-/var/backups/ai07}
keep_days=$(setting BACKUP_KEEP_DAYS); keep_days=${keep_days:-14}
recipient=$(setting BACKUP_AGE_RECIPIENT)
remote=$(setting BACKUP_REMOTE)

umask 077
mkdir -p "$backup_dir"
file="$backup_dir/ai07-$(date +%Y%m%d-%H%M%S).dump"

"${compose[@]}" exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$file.part"
"${compose[@]}" exec -T db pg_restore --list < "$file.part" > /dev/null
mv "$file.part" "$file"

if [ -n "$recipient" ] && [ -n "$remote" ]; then
    age -r "$recipient" -o "$file.age" "$file"
    rclone copy "$file.age" "$remote"
    rm -f "$file.age"
    rclone delete --min-age "${keep_days}d" --include 'ai07-*.dump.age' "$remote"
fi

find "$backup_dir" -maxdepth 1 -name 'ai07-*.dump' -mtime "+$((keep_days - 1))" -delete
echo "$(date -Iseconds) đã sao lưu $file ($(du -h "$file" | cut -f1))"
