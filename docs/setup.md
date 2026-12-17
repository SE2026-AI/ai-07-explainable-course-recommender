# Triển khai AI-07

Hướng dẫn này đủ để dựng AI-07 trên một máy chủ mới, cập nhật, quay lại phiên bản trước, sao lưu và khôi
phục. Mọi lệnh chạy từ thư mục gốc của repo trên máy chủ. Để gọn, các ví dụ dùng biến:

```bash
COMPOSE="docker compose -f build/deploy/docker-compose.prod.yml"
```

---

## 1. Thành phần

| Container | Image | Vai trò | Cổng trên máy chủ |
| --- | --- | --- | --- |
| `db` | `postgres:16` | Lưu dữ liệu, volume `pgdata` | Không mở |
| `api` | `ai07-api`, build từ `build/deploy/Dockerfile` | REST API `/v1`, `/v2` bằng Uvicorn | Không mở |
| `caddy` | `ai07-web`, build từ `build/deploy/Dockerfile.web` | Web bản production, HTTPS tự động, chuyển `/v1`, `/v2` về `api` | 80, 443 |

- Web và API dùng chung một tên miền: cookie phiên chạy thẳng, không cần CORS.
- Chỉ `caddy` mở cổng ra ngoài. `api` và `db` chỉ nhận kết nối trong network nội bộ của Compose.
- Cấu hình Caddy nằm ở `build/deploy/Caddyfile`, gắn vào container lúc chạy:
  - HTTPS tự động (Let's Encrypt) và chuyển http sang https;
  - header bảo mật: HSTS, `Content-Security-Policy`, `X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options`;
  - giới hạn `V1_RATE_LIMIT` request `/v1` mỗi phút cho một IP, vượt thì trả `429`;
  - không ghi access log. API cũng tắt access log của Uvicorn, vì dòng log đó chứa IP và query string (ví dụ
    email trong `GET /v2/admin/users?email=`). Log của ứng dụng che email (hợp đồng v2 mục 2.5).
- Docker giữ tối đa 5 file × 10 MB log cho mỗi container, rồi ghi đè file cũ nhất.

---

## 2. Chuẩn bị máy chủ

- **Máy chủ:** Ubuntu 24.04, 2 vCPU, 4 GB RAM, 40 GB SSD là đủ. Hai tiến trình API phục vụ khoảng 10 lượt gợi ý
  mỗi giây (kết quả đo ở PR #102).
- **Tên miền:** một bản ghi DNS `A` (và `AAAA` nếu có IPv6) trỏ về IP của máy chủ. Caddy chỉ xin được chứng chỉ
  khi bản ghi này đã có hiệu lực.
- **Tường lửa:** mở 22 (SSH), 80 và 443 (TCP), 443 (UDP, cho HTTP/3). Không mở cổng nào khác.
- **Phần mềm:**

  ```bash
  # Docker Engine và Compose v2: https://docs.docker.com/engine/install/ubuntu/
  docker --version
  docker compose version
  # Chỉ cần nếu giữ bản sao lưu ở nơi thứ hai (mục 9)
  sudo apt install age rclone
  ```

Lấy mã nguồn ở một tag, không dùng nhánh đang phát triển:

```bash
git clone https://github.com/SE2026-AI/ai-07-explainable-course-recommender.git /opt/ai-07
cd /opt/ai-07
git checkout v2.0.0
```

---

## 3. Cấu hình

```bash
cp build/deploy/.env.example build/deploy/.env
chmod 600 build/deploy/.env
```

Điền tối thiểu `SITE_ADDRESS`, `POSTGRES_PASSWORD` (`openssl rand -hex 24`), `IP_HASH_KEY`
(`openssl rand -base64 48`) và `APP_VERSION` (tag đang triển khai). Thiếu `SITE_ADDRESS` hoặc `IP_HASH_KEY` thì
`docker compose` dừng ngay và báo tên biến. Viết `KEY=giá trị`, không dấu nháy.

| Biến | Ý nghĩa |
| --- | --- |
| `SITE_ADDRESS` | Tên miền của web. `localhost` khi thử trên máy cá nhân (Caddy dùng chứng chỉ tự ký) |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Tài khoản và database tạo ở lần khởi động đầu tiên của `db`; đổi sau đó không có tác dụng |
| `IP_HASH_KEY` | Bắt buộc, ít nhất 32 ký tự. Khóa HMAC băm IP của các lần đăng nhập (hợp đồng v2 mục 2.3); mỗi môi trường một khóa |
| `COOKIE_SECURE` | `1`: cookie phiên chỉ gửi qua HTTPS. Caddy luôn dùng HTTPS nên giữ `1` |
| `WEB_ORIGIN` | Địa chỉ web cho kiểm tra `Origin` chống CSRF. Để trống: API so với tên miền của chính request |
| `WEB_CONCURRENCY` | Số tiến trình Uvicorn, đặt bằng số vCPU |
| `V1_RATE_LIMIT` | Số request `/v1` tối đa mỗi phút cho một IP, mặc định 300 |
| `APP_VERSION` | Nhãn của image `ai07-api` và `ai07-web`; image cũ còn trên máy để quay lại (mục 7) |
| `HTTP_PORT`, `HTTPS_PORT` | Cổng của Caddy trên máy chủ, mặc định 80 và 443 |
| `TZ` | Múi giờ của các container |
| `BACKUP_DIR`, `BACKUP_KEEP_DAYS` | Nơi giữ bản sao lưu trên máy chủ và số ngày giữ (mặc định `/var/backups/ai07`, 14) |
| `BACKUP_AGE_RECIPIENT`, `BACKUP_REMOTE` | Khóa công khai `age` và đích `rclone` cho bản sao lưu ở nơi thứ hai (mục 9) |
| `ALERT_WEBHOOK_URL` | Webhook nhận cảnh báo khi web không trả lời (mục 10) |

`db` khởi tạo database với locale `C.UTF-8` (`POSTGRES_INITDB_ARGS`), giống nhau trên mọi máy chủ. Thứ tự các
danh sách mã trong API không phụ thuộc locale, vì truy vấn đã sắp bằng `COLLATE ucs_basic`.

`.env` không bao giờ được commit; `.gitignore` đã chặn. Mật khẩu không nằm trong image: `api` nhận
`DATABASE_URL` qua biến môi trường lúc chạy.

---

## 4. Triển khai lần đầu

```bash
# 1. Build image (web được build bên trong image ai07-web, máy chủ không cần Node)
$COMPOSE build

# 2. Khởi động database
$COMPOSE up -d --wait db

# 3. Tạo lược đồ (migration) và nạp dữ liệu chương trình đào tạo
$COMPOSE run --rm api python -m tools.build_db --production

# 4. Khởi động API và Caddy; Caddy xin chứng chỉ HTTPS ở lần đầu
$COMPOSE up -d --wait

# 5. Tạo tài khoản quản trị đầu tiên; mật khẩu nhập ẩn, không hiện trên màn hình hay trong lịch sử lệnh
$COMPOSE run --rm api python -m tools.create_admin --email <email>

# 6. Bật sao lưu hằng ngày và kiểm tra mỗi 5 phút (mục 9, 10)
sudo crontab -e
```

Bước 3 chạy migration (`python -m tools.migrate`) rồi nạp `data/seed`. Lệnh **không bao giờ** nạp dữ liệu sinh
viên giả lập và không đụng tới tài khoản, bảng điểm hay kế hoạch của sinh viên. Database đã có dữ liệu chương
trình đào tạo thì lệnh từ chối nạp lại; thay bằng `data/seed` chỉ khi cố ý, với `--reload-reference`. Nếu admin
đã thêm hay đổi trạng thái khung qua API, lệnh vẫn từ chối và in danh sách khung sẽ mất; xem
`docs/architecture/data-model.md` mục 8 trước khi thêm `--discard-admin-changes`. Lệnh in số dòng đã nạp theo
từng bảng; đối chiếu với số dòng trong CSV là cách kiểm tra nhanh nhất rằng dữ liệu vào đủ.

Khung chương trình mới sau khi phát hành: quản trị viên tải gói JSON ở trang `/quan-tri` (vào trạng thái nháp),
kiểm lại, rồi kích hoạt. Không cần build lại hay khởi động lại gì. Từ dòng lệnh thì dùng
`$COMPOSE run --rm api python -m tools.import_curricula <file.json>`; file phải nằm trong image hoặc được gắn vào.

---

## 5. Kiểm chứng

```bash
$COMPOSE ps                                   # db, api, caddy đều healthy hoặc Up
curl -s https://<tên miền>/v1/health          # {"status":"ok","database":"up"}
curl -s https://<tên miền>/v1/meta
curl -sI https://<tên miền>/ | grep -i -E 'strict-transport|content-security'
```

So `schema_version` trong `/v1/meta` với giá trị trong `data/seed/app_settings.csv` của phiên bản đang triển
khai: hai giá trị khác nhau nghĩa là database được nạp bởi một phiên bản mã nguồn khác.

Rồi dùng thử trên trình duyệt trọn luồng: đăng ký, chọn khung, nhập bảng điểm, xem tiến trình, xem gợi ý, lưu
kế hoạch, đăng xuất, đăng nhập lại và thấy đủ dữ liệu. Cuối cùng xóa tài khoản thử ở trang Tài khoản.

---

## 6. Cập nhật phiên bản

```bash
build/deploy/backup.sh                         # bản sao lưu ngay trước khi cập nhật
git fetch --tags && git checkout <tag mới>
# đặt APP_VERSION=<tag mới> trong build/deploy/.env
$COMPOSE build
$COMPOSE run --rm api python -m tools.migrate  # phiên bản mới không đổi lược đồ thì lệnh không làm gì
$COMPOSE up -d --wait
```

Cập nhật thay container `api` và `caddy`; `db`, volume `pgdata` và chứng chỉ trong `caddy_data` giữ nguyên.
Người dùng đang đăng nhập không bị đăng xuất.

---

## 7. Quay lại phiên bản trước

Image của phiên bản trước vẫn còn trên máy (tên `ai07-api:<tag>`, `ai07-web:<tag>`), nên không phải build lại:

```bash
git checkout <tag cũ>
# đặt APP_VERSION=<tag cũ> trong build/deploy/.env
$COMPOSE up -d --no-build --wait
```

Nếu phiên bản mới đã chạy migration đổi lược đồ, mã nguồn cũ có thể không đọc được database mới. Khi đó khôi
phục bản sao lưu đã tạo ở bước đầu của mục 6 (mục 9). Dữ liệu sinh viên nhập sau thời điểm sao lưu sẽ mất,
nên chỉ làm vậy khi phiên bản mới hỏng thật sự.

---

## 8. Dựng lại từ đầu

Dựng lại hoàn toàn, **xóa sạch dữ liệu, kể cả tài khoản, bảng điểm và kế hoạch của sinh viên**. Không lấy lại
được nếu không có bản sao lưu:

```bash
$COMPOSE down -v
$COMPOSE up -d --wait db
$COMPOSE run --rm api python -m tools.build_db --production
$COMPOSE up -d --wait
```

---

## 9. Sao lưu và khôi phục

Tài khoản, bảng điểm và kế hoạch của sinh viên chỉ có trong database, không có trong repo, nên **sao lưu định
kỳ là bắt buộc**. Dữ liệu chương trình đào tạo thì nạp lại được từ `data/seed`.

`build/deploy/backup.sh`:

- chạy `pg_dump` dạng custom vào `BACKUP_DIR`, quyền `600`, vì bản sao lưu chứa dữ liệu cá nhân;
- đọc lại bản dump để chắc nó dùng được;
- giữ `BACKUP_KEEP_DAYS` ngày (mặc định 14) rồi xóa bản cũ hơn;
- nếu có `BACKUP_AGE_RECIPIENT` và `BACKUP_REMOTE`: mã hóa bằng [age](https://age-encryption.org) với khóa công
  khai rồi chép sang nơi thứ hai bằng `rclone`, cũng chỉ giữ 14 ngày. Máy chủ chỉ có khóa công khai nên không
  giải mã được bản ở nơi thứ hai; khóa bí mật do người vận hành giữ riêng.

Cài một lần:

```bash
sudo mkdir -p /var/backups/ai07 && sudo chmod 700 /var/backups/ai07
# Nơi thứ hai (khuyến nghị): tạo cặp khóa trên máy của người vận hành, KHÔNG phải trên máy chủ
age-keygen -o ai07-backup.key          # in ra khóa công khai age1...: điền vào BACKUP_AGE_RECIPIENT
rclone config                          # tạo đích, ví dụ gdrive, rồi đặt BACKUP_REMOTE=gdrive:ai07-backup
```

Lịch chạy (`sudo crontab -e`), 02:30 mỗi ngày:

```
30 2 * * * /opt/ai-07/build/deploy/backup.sh >> /var/log/ai07-backup.log 2>&1
```

Khôi phục (ghi đè toàn bộ dữ liệu đang có, trong một transaction; web và API dừng trong lúc khôi phục):

```bash
build/deploy/restore.sh /var/backups/ai07/ai07-20261216-023000.dump
build/deploy/restore.sh ai07-20261216-023000.dump.age ai07-backup.key     # bản ở nơi thứ hai
```

`restore.sh` chạy migration sau khi khôi phục, nên khôi phục bản sao lưu cũ vào mã nguồn mới hơn vẫn được.

**Diễn tập khôi phục** mỗi khi đổi máy chủ, và ít nhất mỗi học kỳ một lần: dựng một bản thứ hai theo mục 4
(trên máy khác, hoặc với `SITE_ADDRESS=localhost`), khôi phục bản sao lưu mới nhất vào đó, rồi đăng nhập bằng một
tài khoản thử và kiểm bảng điểm, kế hoạch còn nguyên.

---

## 10. Log và theo dõi

```bash
$COMPOSE ps
$COMPOSE logs -f api
$COMPOSE logs --since 1h caddy
```

`build/deploy/healthcheck.sh` gọi `https://<SITE_ADDRESS>/v1/meta`. Không trả lời đúng thì ghi lỗi, thoát mã
`1`, và gửi tin nhắn tới `ALERT_WEBHOOK_URL` nếu có. Chạy mỗi 5 phút:

```
*/5 * * * * /opt/ai-07/build/deploy/healthcheck.sh >> /var/log/ai07-health.log 2>&1
```

Script chạy trên chính máy chủ nên không báo được khi cả máy chủ ngừng. Nên đặt thêm một dịch vụ theo dõi từ
bên ngoài (ví dụ UptimeRobot, bản miễn phí) gọi cùng địa chỉ mỗi 5 phút.

---

## 11. Staging

Staging chạy đúng như production nhưng trên một máy chủ khác (hoặc chính máy cá nhân với
`SITE_ADDRESS=localhost`), với `.env` riêng: tên miền `staging.`, mật khẩu database và `IP_HASH_KEY` khác. Dùng
staging để diễn tập cập nhật (mục 6) và khôi phục (mục 9) trước khi làm trên production. Không chép dữ liệu
production sang staging, vì đó là dữ liệu cá nhân của sinh viên.

---

## 12. Dừng và gỡ bỏ

```bash
$COMPOSE stop      # dừng, giữ container và dữ liệu
$COMPOSE down      # xóa container, GIỮ dữ liệu
$COMPOSE down -v   # xóa container và XÓA dữ liệu, kể cả chứng chỉ HTTPS
```

Khi ngừng vận hành hẳn: xóa database (`down -v`), mọi bản sao lưu trong `BACKUP_DIR` và ở nơi thứ hai, như
trang Chính sách dữ liệu đã cam kết.

---

## 13. Tài liệu liên quan

| Tài liệu | Nội dung |
| --- | --- |
| `README.md` | Bối cảnh, mục tiêu, phạm vi dự án |
| `docs/architecture/README.md` | Kiến trúc và các quyết định kỹ thuật |
| `docs/architecture/api-contract.md`, `api-contract-v2.md` | Hợp đồng API v1 và v2 |
| `build/deploy/README.md` | Các file cấu hình triển khai |
| `tools/README.md` | Các script sinh và nạp dữ liệu |
| `test/README.md` | Chạy kiểm thử và môi trường phát triển |
