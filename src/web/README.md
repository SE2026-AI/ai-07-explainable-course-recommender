# AI-07 Web

React + Vite + TypeScript. Thành phần *Web* của AI-07 (`src/web/`, ảnh chụp và ghi chú giao diện ở `docs/ui/`).

**Nguồn sự thật duy nhất của tầng gọi API là [`docs/api/openapi.json`](../../docs/api/openapi.json)**, đọc
cùng [`docs/architecture/api-contract.md`](../../docs/architecture/api-contract.md). Không lấy đường dẫn
hay kiểu dữ liệu từ đặc tả nào khác.

## Chạy

Trong `src/web/` (PowerShell dùng `npm.cmd` nếu `npm.ps1` bị chặn):

```sh
npm install
npm run dev        # http://localhost:5173
npm run lint
npm test
npm run build
```

### Biến môi trường

Đặt trong `src/web/.env.local` (xem `.env.example`).

| Biến | Giá trị | Ý nghĩa |
| --- | --- | --- |
| `VITE_API_MODE` | `mock` (mặc định) \| `live` | `mock` phát lại ví dụ JSON của hợp đồng, không cần backend. `live` gọi backend thật |
| `VITE_API_BASE_URL` | mặc định `/v1` | Gốc của API. Dev server proxy `/v1` về `http://127.0.0.1:8000` |

Chạy `live`: dựng database và chạy backend theo [`docs/setup.md`](../../docs/setup.md)
(`uvicorn src.api.main:app --port 8000` ở thư mục gốc repo), rồi `VITE_API_MODE=live npm run dev`.

## Tầng API (`src/api/`)

| File | Vai trò |
| --- | --- |
| `types.ts` | **Sinh tự động** bằng `npm run gen:api` từ `docs/api/openapi.json`. Không sửa tay |
| `schema.ts` | Tên gọn cho các kiểu trong `types.ts` (`Meta`, `CurriculumCourse`, …) |
| `client.ts` | `ApiClient`, `createLiveClient`, `createMockClient`, `createApiClient` (chọn theo `VITE_API_MODE`) |
| `errors.ts` | `ApiError` theo §5: `status`, `code`, `message`, `details`; `userMessage` là câu tiếng Việt cho người dùng |
| `mock.ts`, `mocks/` | Mock, ba kịch bản `success`, `empty`, `error` |

Khi `openapi.json` đổi, chạy `npm run gen:api` rồi thêm phương thức vào
`client.ts`. `npm run check:api` báo lỗi nếu `types.ts` đã cũ so với `openapi.json`.

Client gọi đủ 14 endpoint của `openapi.json`: `/v1/health`, `/v1/meta`, `/v1/universities`, `.../terms`,
`.../curricula`, `.../curricula/{code}`, `.../curricula/{code}/courses`, `.../curricula/{code}/prerequisite-graph`,
`/v1/data-issues`, và các endpoint sinh viên `.../students/{student}/profile`, `course-status`,
`recommendations` (GET và POST), `plan-check`.

## Màn hình

| Route | Nội dung |
| --- | --- |
| `/students` | Chọn trường, nhập mã sinh viên (không có đăng nhập) |
| `/students/:uni/:student/profile` | Hồ sơ (§6.4) |
| `.../status` | Trạng thái học phần (§6.5) |
| `.../recommendations` | Gợi ý, trọng số, giả định (§6.6) |
| `.../plan` | Kế hoạch học kỳ, kiểm tra bằng plan-check (§6.7) |
| `.../graph` | Sơ đồ tiên quyết (§6.9) |
| `/catalog`, `/data-issues` | Khung chương trình, vấn đề dữ liệu |

Ghi chú và ảnh chụp: [`docs/ui/web-2-4-screens.md`](../../docs/ui/web-2-4-screens.md).

### Lỗi

- Mọi lỗi từ API thành `ApiError`. `userMessage` map `code` sang câu tiếng Việt; mã chưa biết thì dùng
  `message` của server.
- `route_not_found`, `method_not_allowed`, `http_error` có `isRoutingError = true`: client gọi sai đường dẫn
  hoặc phương thức. Giao diện hiện chúng như lỗi lập trình, không phải lỗi dữ liệu của sinh viên.
- `validation_error`: `fieldErrors` đọc từ `details.fields`.
- Client tự đặt hai mã không bao giờ đến từ server: `network_error` (không kết nối được, `status = 0`) và
  `bad_response` (phản hồi không phải JSON hoặc lỗi không đúng định dạng §5).

### Mock

- `mocks/contract/`: **nguyên văn** các khối JSON của `api-contract.md` §5 và §6.1–6.9. Test
  `contract-fixtures.test.ts` đọc lại file hợp đồng và so từng khối, nên hợp đồng đổi mà mock không đổi thì
  test đỏ.
- `mocks/seed/`: hợp đồng không có ví dụ cho health, universities, terms, curricula. Bốn file này là phản hồi
  thật của backend trên `data/seed`.
- Mock phát lại cố định, không lọc theo mã trường hay mã khung được chọn.

## Quy ước

- §9.5: trường lạ trong phản hồi được bỏ qua, không làm vỡ client.
- §4.2: `prerequisite_groups` hiện đúng hai tầng, các nhóm nối bằng **và**, mã trong một nhóm nối bằng
  **hoặc** (`components/Prerequisites.tsx`). Không làm phẳng.
- `algorithm_version` từ `/v1/meta` luôn hiện ở đầu trang (§6.1).
- Không tính điểm, thứ hạng hay điều kiện tiên quyết ở client. Câu giải thích lấy từ `text` của server.
- Không hiện hay ghi log `fairness_group`, `gender`.
- `npm test` và `npm run check:api` chưa chạy trong CI; chạy tay trước khi mở PR.


## WEB-9–11: tài khoản và bảng điểm v2

Các đường dẫn: `/dang-ky`, `/dang-nhap`, `/tai-khoan`, `/cua-toi`,
`/cua-toi/tien-trinh`. Ba đường dẫn cuối yêu cầu phiên đăng nhập.
401 `unauthenticated` đưa về đăng nhập và giữ đường dẫn nội bộ ban đầu.
Danh mục vẫn dùng v1; tài khoản, hồ sơ, bảng điểm và tiến trình dùng v2.
Mọi request live của v2 gửi `credentials: include` và `Content-Type: application/json`. Client v1 công khai, không gửi cookie (để GET không bị preflight CORS).

`api/v2/types.ts` là kiểu viết tay theo PR #65, tách khỏi kiểu v1 sinh tự động.
Chuyển sang kiểu sinh tự động khi OpenAPI có v2. `examples.json` sao chép các
khối JSON §6.1–6.15; `v2-contract.test.ts` đối chiếu trực tiếp tài liệu.

Mock tài khoản chỉ tồn tại trong RAM: không lưu mật khẩu, không kiểm tra mật khẩu
khi đăng nhập, không đại diện cơ chế xác thực. Reload mất toàn bộ tài khoản mock.
Đăng xuất/đăng nhập trong cùng lượt chạy vẫn giữ bảng điểm từng tài khoản.
Tiến trình dùng phản hồi mẫu ghép từ hợp đồng v1/v2 vì ví dụ v2 còn dấu `...`;
không tính lại GPA/tín chỉ từ dữ liệu vừa nhập. Không dùng thông tin thật.

Bảng điểm tài khoản không tự lưu vào localStorage. Bản nháp v1 cùng khung chỉ
được đưa lên tài khoản sau đồng ý rõ ràng; lưu thành công mới xóa đúng khóa đó.
Đổi khung khi có bảng điểm hiện cảnh báo 409, yêu cầu xác nhận xóa bảng điểm trước.
Giữ nhập/xuất JSON; lỗi 422 hiển thị cạnh đúng trường/dòng môn.

Kiểm tra: `npm test -- --run`, `npm run lint`, `npm run build`, `npm run check:api`.
Ảnh và kết quả: [docs/ui/web-v2-account.md](../../docs/ui/web-v2-account.md).
