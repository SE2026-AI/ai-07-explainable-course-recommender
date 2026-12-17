# AI-07 – Hệ thống gợi ý học phần có giải thích

*Explainable Course Recommender · Team SE2026-T24 · Nhóm SE.2026.14*

AI-07 giúp sinh viên đại học quyết định nên học những môn nào trong học kỳ tới. Hệ thống không chỉ đưa ra một danh sách môn học, mà còn nói rõ vì sao từng môn được gợi ý, và vì sao những môn khác chưa nên học. Gợi ý được cung cấp qua một API dùng chung, để các ứng dụng web và di động đều hiển thị cùng một kết quả và cùng một lời giải thích.

## Mục lục

- [Bối cảnh](#bối-cảnh) · [Mục tiêu](#mục-tiêu) · [Ai sử dụng](#ai-sử-dụng) · [Hệ thống làm được gì](#hệ-thống-làm-được-gì)
- [Gợi ý được tạo ra như thế nào](#gợi-ý-được-tạo-ra-như-thế-nào) · [Thế nào là một lời giải thích tốt](#thế-nào-là-một-lời-giải-thích-tốt) · [Phạm vi](#phạm-vi)
- [Kiến trúc tổng quan](#kiến-trúc-tổng-quan) · [Dữ liệu](#dữ-liệu) · [Cấu trúc thư mục](#cấu-trúc-thư-mục)
- [Yêu cầu](#yêu-cầu) · [Cài đặt và chạy trên máy cá nhân](#cài-đặt-và-chạy-trên-máy-cá-nhân) · [Cấu hình](#cấu-hình) · [API](#api)
- [Kiểm thử](#kiểm-thử) · [Triển khai](#triển-khai) · [Các phiên bản](#các-phiên-bản) · [Tài liệu](#tài-liệu)
- [Thành viên và phân công](#thành-viên-và-phân-công)

---

## Bối cảnh

Đến đợt đăng ký học phần, sinh viên phải tự xoay xở với khá nhiều thông tin cùng lúc. Môn nào còn bắt buộc phải học? Môn nào đã trượt và cần học lại? Môn nào chưa đủ điều kiện tiên quyết? Khối tự chọn nào đã đủ tín chỉ? Mình đang theo kịp tiến độ của chương trình hay đã chậm?

Phần lớn câu trả lời nằm rải rác trong khung chương trình đào tạo, bảng điểm và quy chế học vụ. Sinh viên thường phải tự đối chiếu bằng tay, hỏi bạn bè hoặc chờ cố vấn học tập. Kết quả là có người đăng ký môn chưa đủ điều kiện, có người bỏ sót môn cần học lại, có người chọn môn tự chọn chỉ vì bạn mình chọn.

Các công cụ gợi ý thông thường chỉ trả về một danh sách mà không giải thích. Với một quyết định ảnh hưởng tới cả lộ trình học, sinh viên cần hiểu lý do để tin và tự quyết định.

## Mục tiêu

1. **Gợi ý đúng quy chế.** Không bao giờ gợi ý một môn mà sinh viên chưa được phép học.
2. **Gợi ý hữu ích.** Ưu tiên những môn giúp sinh viên đi đúng tiến độ, gỡ được các môn đang nợ và phù hợp với thế mạnh của mình.
3. **Giải thích rõ ràng.** Mỗi gợi ý đi kèm lý do cụ thể, dựa trên chính dữ liệu của sinh viên, đủ để sinh viên kể lại bằng lời của mình.
4. **Dễ tích hợp.** Đối tác xây ứng dụng web hay di động chỉ cần gọi API, không phải tự cài lại logic gợi ý.

## Ai sử dụng

**Sinh viên** là người dùng chính. Họ muốn biết kỳ tới nên học gì, vì sao, và nếu thay đổi một vài giả định thì kết quả khác đi thế nào.

**Cố vấn học tập** dùng hệ thống để nắm nhanh tình hình của một sinh viên trước buổi tư vấn: đã tích lũy bao nhiêu tín chỉ, còn nợ môn nào, có đang chậm tiến độ không.

**Đối tác tích hợp** là các nhóm phát triển ứng dụng web và di động. Họ cần một API ổn định, có phiên bản rõ ràng, trả lỗi theo một định dạng thống nhất.

## Hệ thống làm được gì

- **Gợi ý học phần cho kỳ tới.** Một danh sách ngắn các môn nên học, xếp theo mức độ phù hợp, mỗi môn có lý do đi kèm.
- **Giải thích "vì sao chưa".** Với các môn không được gợi ý, hệ thống cho biết lý do: chưa đạt môn tiên quyết nào, khối tự chọn đã đủ, hay môn đó đã hoàn thành.
- **Xem tiến độ học tập.** Tín chỉ đã tích lũy, điểm trung bình, các môn đang nợ, so với kế hoạch của chương trình.
- **Thử "nếu… thì…" (what-if).** Sinh viên có thể giả sử mình sẽ đạt một môn, hoặc thay đổi mức ưu tiên giữa các tiêu chí, rồi xem danh sách gợi ý thay đổi ra sao. Dữ liệu gốc không bị ảnh hưởng.
- **Kiểm tra kế hoạch học kỳ.** Khi sinh viên tự chọn một nhóm môn, hệ thống báo nếu vượt số tín chỉ tối đa hoặc có môn chưa đủ điều kiện.
- **Xem quan hệ tiên quyết.** Một sơ đồ cho thấy môn nào mở khóa môn nào, giúp sinh viên nhìn ra những môn "then chốt".

Từ v2, sinh viên có tài khoản để không phải nhập lại mỗi lần:

- **Tự nhập và lưu bảng điểm.** Sinh viên chọn khung chương trình, nhập các môn đã học kèm điểm theo từng kỳ; hệ thống kiểm tra như lúc gợi ý rồi lưu lại. Tiến độ và gợi ý tính thẳng từ bảng điểm đã lưu.
- **Lưu kế hoạch học kỳ.** Mỗi lần lưu là một phiên bản mới, có kiểm tra tín chỉ và tiên quyết. Bỏ bớt môn thì hoàn tác được trong 5 phút.
- **Quản trị.** Quản trị viên thêm khung chương trình mới dưới dạng nháp, kích hoạt hay ngừng dùng, và đặt lại mật khẩu cho tài khoản.
- **Quyền riêng tư.** Mật khẩu băm bằng argon2id, phiên đăng nhập bằng cookie, sinh viên tự xóa được tài khoản cùng toàn bộ dữ liệu. Không dữ liệu nào được gửi tới dịch vụ AI bên ngoài.

## Gợi ý được tạo ra như thế nào

Hệ thống đi qua ba bước, mỗi bước có trách nhiệm riêng.

```mermaid
flowchart LR
    A[Dữ liệu học tập<br/>của sinh viên] --> B[Lọc theo quy chế]
    K[Khung chương trình<br/>và quy định] --> B
    B --> C[Xếp hạng theo<br/>tiêu chí minh bạch]
    B --> W[Môn chưa học được<br/>và lý do]
    C --> D[Gợi ý kèm<br/>giải thích]
    W --> D
```

**Bước 1: lọc theo quy chế.** Từ khung chương trình và bảng điểm, hệ thống xác định trạng thái của từng môn: đã hoàn thành, cần học lại, học được, hay chưa đủ điều kiện. Đây là phần cứng nhắc nhất và phải đúng tuyệt đối, vì một gợi ý sai quy chế sẽ làm mất niềm tin vào toàn bộ hệ thống.

**Bước 2: xếp hạng.** Các môn học được được chấm điểm theo một số tiêu chí dễ hiểu, chẳng hạn:
- môn đang nợ cần gỡ;
- môn đúng hoặc đã trễ so với kỳ dự kiến;
- môn mở khóa nhiều môn khác;
- môn thuộc mảng sinh viên đang học tốt;
- môn thuộc chủ đề sinh viên quan tâm.

Mỗi tiêu chí có một trọng số, và người dùng có thể điều chỉnh trọng số này.

**Bước 3: giải thích.** Lời giải thích được dựng từ chính những tiêu chí đã đóng góp vào điểm, kèm số liệu thật như tên môn, điểm số, số tín chỉ. Vì vậy lời giải thích luôn khớp với thứ hạng, không có chuyện hệ thống "nói một đằng, làm một nẻo".

### Vì sao chọn cách tiếp cận dựa trên quy tắc

Nhóm chọn một mô hình xếp hạng dựa trên quy tắc và trọng số rõ ràng, thay vì một mô hình học máy "hộp đen" hay một mô hình ngôn ngữ lớn, vì ba lý do:
- **Minh bạch:** mọi gợi ý đều truy được về tiêu chí và dữ liệu đã tạo ra nó.
- **Ổn định:** cùng một đầu vào luôn cho cùng một kết quả, nên kiểm thử được một cách chặt chẽ.
- **An toàn:** các ràng buộc học vụ là luật, không phải thứ để một mô hình đoán.

Mô hình ngôn ngữ có thể được cân nhắc ở giai đoạn sau, nhưng chỉ để diễn đạt lời giải thích tự nhiên hơn, không được quyết định môn nào được gợi ý.

## Thế nào là một lời giải thích tốt

Nhóm dùng bốn tiêu chí để đánh giá lời giải thích:

- **Trung thực:** chỉ nói điều thực sự ảnh hưởng tới kết quả, không thêm lý do cho có.
- **Cụ thể:** nêu tên môn, điểm số, con số thật. Không viết chung chung kiểu "môn này phù hợp với bạn".
- **Hành động được:** nếu một môn chưa học được, sinh viên biết cần làm gì để học được.
- **Nhất quán:** cùng một tình huống thì cùng một cách diễn đạt, trên mọi nền tảng.

Ví dụ về lời giải thích mong muốn:

> *Nên học lại Giải tích 2: bạn chưa đạt môn này ở kỳ trước, và đây là điều kiện để học thêm nhiều môn của năm ba.*

> *Chưa học được Học máy: cần hoàn thành Xác suất thống kê trước.*

## Phạm vi

**Trong phạm vi:**
- Gợi ý các học phần còn lại trong chương trình đào tạo của chính sinh viên.
- Giải thích gợi ý và các môn chưa học được.
- What-if, kiểm tra kế hoạch học kỳ, sơ đồ tiên quyết.
- API có phiên bản và một giao diện web tham khảo.

**Ngoài phạm vi:**
- Gợi ý khóa học bên ngoài trường.
- Định hướng nghề nghiệp.
- Đăng ký học phần thật, xếp lịch học, phòng học.
- Dự đoán điểm hay khả năng qua môn.

Hệ thống chỉ hỗ trợ ra quyết định. Sinh viên luôn là người quyết định cuối cùng.

## Kiến trúc tổng quan

Hệ thống theo hướng **API-first**. Toàn bộ logic gợi ý nằm ở backend và được cung cấp qua một REST API có phiên bản. Giao diện web của nhóm chỉ là một ứng dụng sử dụng API như mọi đối tác khác.

Backend là một khối duy nhất nhưng chia thành các phần độc lập: truy cập dữ liệu, luật học vụ, xếp hạng, giải thích và lớp API. Các phần nghiệp vụ không phụ thuộc vào web server, nên có thể kiểm thử riêng từng phần. Cách chia này đủ đơn giản cho một nhóm sinh viên, nhưng vẫn cho phép thay một phần, ví dụ đổi cách xếp hạng, mà không ảnh hưởng phần còn lại.

API có hai phiên bản chạy song song. `/v1` công khai, không lưu gì: ứng dụng gửi bảng điểm, nhận gợi ý. `/v2` thêm
tài khoản, lưu bảng điểm và kế hoạch trên server, cùng các chức năng quản trị. Hai phiên bản dùng chung tầng luật,
xếp hạng và giải thích, nên cùng một bảng điểm luôn cho cùng một kết quả.

Công nghệ:

| Phần | Công nghệ |
| --- | --- |
| Backend | Python, FastAPI |
| Cơ sở dữ liệu | PostgreSQL |
| Giao diện web | React, TypeScript |
| Kiểm thử | pytest, Vitest |
| Đóng gói và chạy | Docker Compose, Caddy (HTTPS, phục vụ web), GitHub Actions |

Khi triển khai, Caddy là cổng duy nhất mở ra ngoài: phục vụ bản build của web, chuyển `/v1` và `/v2` tới API, tự
xin chứng chỉ HTTPS và gắn header bảo mật. API và PostgreSQL chỉ nghe trong mạng nội bộ của Docker. Cách dựng,
cập nhật, quay lại phiên bản trước và sao lưu nằm trong [`docs/setup.md`](docs/setup.md).

## Dữ liệu

Hệ thống cần hai loại dữ liệu:

- **Dữ liệu chương trình đào tạo:** danh sách học phần, số tín chỉ, khối kiến thức, điều kiện tiên quyết, thang điểm và quy định về số tín chỉ mỗi kỳ. Loại dữ liệu này lấy từ văn bản chính thức của trường và được ghi lại nguồn gốc.
- **Dữ liệu học tập của sinh viên:** các môn đã học, điểm và trạng thái từng lần học, cùng thông tin sinh viên tự khai như chủ đề quan tâm.

Để bảo vệ quyền riêng tư, dự án **không sử dụng dữ liệu sinh viên thật**. Dữ liệu sinh viên được tạo giả lập theo các quy luật hợp lý, ví dụ: chỉ học môn khi đã đủ điều kiện, trượt thì học lại, không vượt số tín chỉ tối đa. Nhờ vậy dữ liệu vẫn sát thực tế mà không lộ thông tin cá nhân. Các thông tin nhạy cảm, nếu có, được tách riêng và chỉ dùng để kiểm tra tính công bằng, không bao giờ được đưa vào thuật toán gợi ý.

## Cấu trúc thư mục

```text
.
├── src/
│   ├── api/            # FastAPI: router /v1 và /v2, schema, xác thực, xử lý lỗi
│   ├── data/           # Truy cập PostgreSQL (Repository), tài khoản, dữ liệu người dùng, kho khung CTĐT
│   ├── rules/          # Luật học vụ: trạng thái học phần, bảng điểm, kế hoạch, điều kiện tốt nghiệp
│   ├── recommender/    # Xếp hạng sáu tiêu chí, what-if
│   ├── explain/        # Dựng câu giải thích tiếng Việt
│   └── web/            # Giao diện React + TypeScript
├── data/
│   ├── curricula/      # Gói khung chương trình HUS, mỗi khung một file JSON
│   ├── seed/           # CSV dữ liệu tham chiếu sinh từ gói CTĐT
│   ├── synthetic/      # Dữ liệu sinh viên giả lập
│   └── schema/         # Lược đồ PostgreSQL xuất ra SQL
├── migrations/         # Migration Alembic
├── tools/              # Nạp dữ liệu, sinh dữ liệu, xuất OpenAPI, tạo tài khoản quản trị
├── scripts/            # Chạy thử live, smoke test
├── test/               # Kiểm thử backend (pytest) và load test
├── build/deploy/       # Dockerfile, Docker Compose, Caddyfile, sao lưu và khôi phục
├── docs/               # Hợp đồng API, kiến trúc, triển khai, tài liệu giao diện
└── .github/workflows/  # CI
```

Chiều phụ thuộc giữa các gói chỉ đi một hướng: `api` → `recommender` → `rules` → `data`; `explain` được `recommender`
và `api` gọi tới. Mọi câu SQL nằm trong `src/data`. Chi tiết ở [`src/README.md`](src/README.md).

## Yêu cầu

| Thành phần | Phiên bản |
| --- | --- |
| Python | 3.11 trở lên |
| Node.js | 20.19 trở lên (CI dùng 22) |
| PostgreSQL | 16, chạy bằng Docker Compose |
| Docker | Docker Engine kèm Compose v2 |

## Cài đặt và chạy trên máy cá nhân

**1. Cài thư viện**

```bash
git clone https://github.com/SE2026-AI/ai-07-explainable-course-recommender.git
cd ai-07-explainable-course-recommender
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

**2. Chạy API**

Cách nhanh nhất là script chạy thử, từ thư mục gốc:

```bash
bash scripts/live.sh               # Linux/macOS
powershell -File scripts/live.ps1  # Windows
```

Script bật PostgreSQL trong project Docker riêng `ai07-live`, nạp dữ liệu bằng `python -m tools.build_db`, rồi chạy
API ở `http://127.0.0.1:8000`. Nếu cổng 5432 đã bị chiếm, đặt `POSTGRES_PORT=55432` trước khi chạy. Script nạp lại
dữ liệu trong database thử nghiệm riêng này; không trỏ nó tới database production.

Chạy từng bước bằng tay:

```bash
docker compose -f build/deploy/docker-compose.yml up -d    # PostgreSQL
export DATABASE_URL=postgresql+psycopg://coursereco:coursereco@localhost:5432/course_recommender
export IP_HASH_KEY=dev-only-ip-hash-key-replace-in-prod-min-32-chars   # chỉ dùng trên máy cá nhân
python -m tools.build_db                                    # tạo bảng, nạp khung chương trình và dữ liệu giả lập
uvicorn src.api.main:app --port 8000
```

Tài liệu API tương tác: `http://127.0.0.1:8000/docs`.

**3. Chạy giao diện web**

```bash
cd src/web
npm ci
VITE_API_MODE=live npm run dev     # Vite chuyển tiếp /v1 và /v2 tới cổng 8000
```

`VITE_API_MODE=mock` chạy giao diện mà không cần backend, chỉ với dữ liệu giả. Giao diện có luồng tự nhập bảng
điểm, các màn hình theo sinh viên mẫu, và phần tài khoản `/v2` (đăng ký, đăng nhập, bảng điểm đã lưu, tiến độ);
lưu kế hoạch học kỳ và quản trị khung chương trình dùng trực tiếp qua API. Xem [`src/web/README.md`](src/web/README.md).

**4. Tạo tài khoản quản trị viên**

```bash
python -m tools.create_admin --email <email>    # mật khẩu nhập ẩn
```

## Cấu hình

Khi chạy trên máy cá nhân, API và các công cụ đọc hai biến môi trường. Giá trị mẫu ở [`.env.example`](.env.example);
API không tự đọc file `.env`, nên đặt biến trong shell hoặc dùng script chạy thử.

| Biến | Ý nghĩa |
| --- | --- |
| `DATABASE_URL` | Địa chỉ PostgreSQL, dạng `postgresql+psycopg://user:pass@host:5432/db` |
| `IP_HASH_KEY` | Bắt buộc, ít nhất 32 ký tự. Khóa HMAC băm IP của các lần đăng nhập. Giá trị trong `.env.example` chỉ dùng cho máy cá nhân |

Cấu hình production (tên miền, mật khẩu database, cookie `Secure`, giới hạn tần suất, số tiến trình) nằm trong
`build/deploy/.env`, mô tả ở [`docs/setup.md`](docs/setup.md) mục 3.

## API

Toàn bộ API mô tả trong [`docs/api/openapi.json`](docs/api/openapi.json), sinh từ code bằng `python -m tools.export_openapi`.
Lỗi trả về theo một định dạng chung, thông báo bằng tiếng Việt.

**`/v1`: công khai, không lưu dữ liệu**

| Endpoint | Chức năng |
| --- | --- |
| `GET /v1/health`, `GET /v1/meta` | Kiểm tra dịch vụ, phiên bản và cấu hình |
| `GET /v1/universities`, `.../{uni}/terms` | Danh sách trường, lịch học kỳ |
| `GET /v1/universities/{uni}/curricula[/{code}[/courses]]` | Khung chương trình, cây khối kiến thức, học phần |
| `GET .../curricula/{code}/prerequisite-graph` | Sơ đồ tiên quyết |
| `POST .../curricula/{code}/transcript` | Tiến độ và trạng thái học phần từ bảng điểm tự nhập |
| `POST .../curricula/{code}/recommendations` | Gợi ý theo khoảng tín chỉ từ bảng điểm tự nhập |
| `POST .../curricula/{code}/plan-check` | Kiểm tra kế hoạch học kỳ từ bảng điểm tự nhập |
| `GET .../students/{student_code}/profile`, `.../course-status` | Tiến độ và trạng thái học phần của sinh viên mẫu |
| `GET`, `POST .../students/{student_code}/recommendations` | Gợi ý, kèm trọng số tùy chỉnh và giả định what-if |
| `POST .../students/{student_code}/plan-check` | Kiểm tra kế hoạch học kỳ của sinh viên mẫu |
| `GET /v1/data-issues` | Các vấn đề đã biết của dữ liệu |

**`/v2`: tài khoản, dữ liệu lưu trên server**

| Endpoint | Chức năng |
| --- | --- |
| `POST /v2/auth/register`, `.../login`, `.../logout` | Đăng ký, đăng nhập, đăng xuất (phiên bằng cookie) |
| `GET`, `DELETE /v2/me`; `POST /v2/me/password` | Thông tin tài khoản, xóa tài khoản cùng toàn bộ dữ liệu, đổi mật khẩu |
| `PUT /v2/me/profile` | Chọn khung chương trình và khóa |
| `GET`, `PUT /v2/me/transcript` | Đọc và lưu bảng điểm |
| `GET /v2/me/progress` | Tiến độ học tập kèm điều kiện tốt nghiệp |
| `POST /v2/me/recommendations` | Gợi ý kỳ kế tiếp từ bảng điểm đã lưu |
| `GET /v2/me/plans[/{semester}]`, `PUT /v2/me/plans/{semester}` | Xem, tạo và cập nhật kế hoạch học kỳ |
| `POST /v2/me/plans/{semester}/remove`, `.../undo` | Bỏ học phần và hoàn tác trong 5 phút |
| `/v2/admin/curricula[/...]` | Quản trị viên: tạo, sửa khung nháp, kích hoạt, ngừng áp dụng |
| `/v2/admin/users[/...]` | Quản trị viên: tra cứu tài khoản, đặt lại mật khẩu |

## Kiểm thử

```bash
docker compose -f build/deploy/docker-compose.yml up -d     # PostgreSQL cho kiểm thử
pytest                                                      # toàn bộ bộ kiểm thử backend
ruff check .
cd src/web && npm ci && npm test && npm run lint && npm run check:api && npm run build
PYTHONPATH=. python test/load_test_v2.py                    # load test /v2 có đăng nhập, 50 người dùng
python scripts/smoke_transcripts.py                         # khi API đang chạy: bốn bảng điểm mẫu qua /v1
```

CI (GitHub Actions) chạy ở mỗi pull request với ba job:

- `test`: ruff và pytest trên PostgreSQL thật, kiểm nạp dữ liệu vào database.
- `web`: test, lint, kiểm kiểu TypeScript khớp `openapi.json`, build.
- `deploy`: dựng `docker-compose.prod.yml` đúng như `docs/setup.md`, kiểm qua Caddy (HTTPS, header bảo mật, cookie
  `Secure`, chặn Origin lạ, giới hạn tần suất, cổng API và database không mở) rồi diễn tập sao lưu và khôi phục.

## Triển khai

Bản production chạy bằng Docker Compose với ba container: `db` (PostgreSQL), `api` (Uvicorn) và `caddy` (web và
HTTPS). Các bước chính:

```bash
cp build/deploy/.env.example build/deploy/.env              # điền SITE_ADDRESS, POSTGRES_PASSWORD, IP_HASH_KEY, APP_VERSION
COMPOSE="docker compose -f build/deploy/docker-compose.prod.yml"
$COMPOSE build
$COMPOSE up -d --wait db
$COMPOSE run --rm api python -m tools.build_db --production
$COMPOSE up -d --wait
```

Cập nhật, quay lại phiên bản trước, sao lưu hằng ngày và khôi phục: xem [`docs/setup.md`](docs/setup.md).

## Các phiên bản

| Phiên bản | Nội dung |
| --- | --- |
| v1 | API công khai `/v1`: khung chương trình, tình trạng học phần, gợi ý có giải thích, kiểm tra kế hoạch; luồng tự nhập bảng điểm không cần tài khoản |
| v2.0.0 | Tài khoản sinh viên, lưu bảng điểm, tiến trình, gợi ý và kế hoạch theo kỳ có hoàn tác (`/v2`); quản trị khung chương trình qua API; chính sách dữ liệu; triển khai bằng Docker Compose và Caddy, sao lưu hằng ngày |

## Tài liệu

| Tài liệu | Nội dung |
| --- | --- |
| [`docs/architecture/api-contract.md`](docs/architecture/api-contract.md) | Hợp đồng API v1 |
| [`docs/architecture/api-contract-v2.md`](docs/architecture/api-contract-v2.md) | Hợp đồng API v2: tài khoản, bảng điểm, kế hoạch, quản trị |
| [`docs/api/openapi.json`](docs/api/openapi.json) | OpenAPI sinh từ code, nguồn của kiểu TypeScript trong `src/web` |
| [`docs/architecture/data-model.md`](docs/architecture/data-model.md) | Lược đồ dữ liệu và cách đọc qua `Repository` |
| [`docs/architecture/ranking.md`](docs/architecture/ranking.md) | Sáu tiêu chí xếp hạng và cách dựng lời giải thích |
| [`docs/architecture/README.md`](docs/architecture/README.md) | Các quyết định kỹ thuật và lý do |
| [`docs/setup.md`](docs/setup.md) | Triển khai trên máy chủ, cập nhật, sao lưu |
| [`src/web/README.md`](src/web/README.md) | Giao diện web |
| [`src/README.md`](src/README.md) | Các gói mã nguồn và chiều phụ thuộc |
| [`tools/README.md`](tools/README.md) | Công cụ nạp và sinh dữ liệu, gói khung chương trình |
| [`test/README.md`](test/README.md) | Cài môi trường và chạy kiểm thử |
| [`build/deploy/README.md`](build/deploy/README.md) | Các file đóng gói và triển khai |

## Thành viên và phân công

Mỗi thành viên phụ trách một phần của hệ thống, từ code, kiểm thử tới tài liệu của phần đó.

| Thành viên | GitHub | Phụ trách chính |
| --- | --- | --- |
| Phạm Hữu Hưng (nhóm trưởng) | `HuuHungPham2004` | Lớp API (`src/api`), tài khoản và quản trị |
| Doãn Sơn Hoàng | `hoangdoanhus` | Dữ liệu, xếp hạng và giải thích (`src/data`, `src/recommender`, `src/explain`), triển khai |
| Hoàng Minh Đăng | `hoangminhdang2004` | Luật học vụ (`src/rules`) |
| Đinh Trường An | `truongan1203` | Giao diện web (`src/web`) |

### Phạm Hữu Hưng: lớp API, tài khoản và quản trị

- Ứng dụng FastAPI với các endpoint `/v1`: khung chương trình, tình trạng học phần, gợi ý, kiểm tra kế hoạch, và
  luồng bảng điểm tự nhập (tóm tắt, gợi ý theo khoảng tín chỉ, kiểm tra kế hoạch); xuất `docs/api/openapi.json` từ
  code.
- `/v2`: đăng ký, đăng nhập, phiên bằng cookie, phân quyền (`src/api/routers/auth.py`, `src/data/accounts.py`); các
  route `/v2/me/*` cho bảng điểm, tiến độ, gợi ý và kế hoạch.
- Kế hoạch đã lưu: luật phiên bản kế hoạch, bỏ môn và hoàn tác trong 5 phút (`src/rules/saved_plan.py`).
- Quản trị: các endpoint `/v2/admin/*` cho tài khoản và khung chương trình, công cụ `tools.create_admin`.
- Bảo mật và vận hành API: băm mật khẩu argon2id, cấu hình production, lỗi 422 bằng tiếng Việt, kiểm thử truy cập
  chéo giữa các tài khoản và load test `/v2` có đăng nhập.

### Doãn Sơn Hoàng: dữ liệu, xếp hạng, giải thích và triển khai

- Lược đồ PostgreSQL và migration Alembic, dữ liệu khung chương trình KHMT&TT và KHDL của HUS, bộ sinh dữ liệu sinh
  viên giả lập, lớp `Repository` có cache dữ liệu tham chiếu.
- Mô hình xếp hạng sáu tiêu chí có trọng số, what-if và danh sách môn chưa học được kèm lý do; tầng giải thích dựng
  câu từ chính dữ liệu đã tạo ra thứ hạng.
- Kho dữ liệu người dùng v2 (`src/data/user_data.py`), gói khung chương trình mỗi khung một file và kho khung cho
  quản trị viên (`tools.build_seed`, `tools.import_curricula`).
- Hợp đồng API v1 và v2, tài liệu mô hình dữ liệu, xếp hạng và các quyết định kỹ thuật.
- Triển khai: Docker Compose production, Caddy với HTTPS, sao lưu và khôi phục hằng ngày, CI kiểm backend và job
  dựng thử `deploy`.

### Hoàng Minh Đăng: luật học vụ

- Phân loại trạng thái từng học phần (đã hoàn thành, cần học lại, học được, chưa đủ điều kiện) theo lần học gần
  nhất, kèm chi tiết môn tiên quyết còn thiếu. Đây là bước lọc theo quy chế mà mọi gợi ý phải đi qua.
- Dựng sinh viên từ bảng điểm tự nhập, kiểm tra và chuẩn hóa bảng điểm trước khi lưu.
- Kiểm tra kế hoạch học kỳ: trần và sàn tín chỉ, trường hợp kỳ cuối, môn chưa đủ điều kiện.
- Đánh giá điều kiện tốt nghiệp và kiểm tra tính hợp lệ của gói khung chương trình.
- Bộ kiểm thử của tầng luật: bất biến trạng thái trên dữ liệu giả lập và dữ liệu mẫu, bảng điểm, kế hoạch, gói
  khung chương trình, và kiểm thử tích hợp luật qua API `/v2`.

### Đinh Trường An: giao diện web

- Ứng dụng React + TypeScript theo nhận diện HUS, API client dùng kiểu sinh từ OpenAPI, chế độ dữ liệu giả để chạy
  không cần backend.
- Luồng tự nhập bảng điểm: wizard chọn khung, nhập điểm theo kỳ, xuất và nhập file bảng điểm, gợi ý kèm giải thích
  và what-if.
- Các màn hình theo sinh viên: hồ sơ, tình trạng học phần, gợi ý, kiểm tra kế hoạch học kỳ, sơ đồ tiên quyết; danh
  mục khung chương trình.
- Các màn hình tài khoản `/v2`: đăng ký, đăng nhập, tài khoản, bảng điểm của tôi, tiến độ.
- Kiểm thử và công cụ chạy thử: bộ test Vitest, job CI của web (test, lint, kiểm kiểu API, build), script chạy thử
  live và smoke test bốn bảng điểm mẫu.
