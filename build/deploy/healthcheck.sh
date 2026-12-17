#!/usr/bin/env bash
# Kiểm web và API còn trả lời không (OPS-1). Hướng dẫn: docs/setup.md mục 10.
#
#   build/deploy/healthcheck.sh                     # gọi https://<SITE_ADDRESS>/v1/meta
#   build/deploy/healthcheck.sh https://ai07.example.vn/v1/meta
#
# Chạy mỗi 5 phút bằng cron. Lỗi thì in ra stderr, thoát mã 1, và nếu có ALERT_WEBHOOK_URL trong .env thì gửi
# một tin nhắn JSON tới đó (Discord, Slack, ntfy... đều nhận dạng {"content": ..., "text": ...}).
#   */5 * * * * /opt/ai-07/build/deploy/healthcheck.sh >> /var/log/ai07-health.log 2>&1
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
setting() { [ -f "$here/.env" ] && sed -n "s/^$1=//p" "$here/.env" | tail -n 1; }
url=${1:-https://$(setting SITE_ADDRESS)/v1/meta}

if body=$(curl -fsS --max-time 15 "$url" 2>&1) && grep -q '"schema_version"' <<< "$body"; then
    exit 0
fi
message="AI-07: $url không trả lời đúng lúc $(date -Iseconds): ${body:0:200}"
echo "$message" >&2
webhook=$(setting ALERT_WEBHOOK_URL)
if [ -n "$webhook" ]; then
    payload=$(python3 -c 'import json, sys; m = sys.argv[1]; print(json.dumps({"content": m, "text": m}))' "$message")
    curl -fsS --max-time 15 -H 'Content-Type: application/json' -d "$payload" "$webhook" > /dev/null || true
fi
exit 1
