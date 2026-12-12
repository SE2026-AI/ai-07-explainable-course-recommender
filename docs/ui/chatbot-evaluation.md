# Chatbot chỉ đọc — danh sách đánh giá luồng và tính năng

Ngày lập: 2026-12-09. Cập nhật kết quả CI: 2026-12-10. Phạm vi: bản thử trên nhánh `feat/chatbot-giai-thich`, nền web PR #85, theo
[kiến trúc chatbot](../architecture/chatbot.md) và [hợp đồng v2 §6.16](../architecture/api-contract-v2.md).

**Đạt kiểm thử chức năng không đồng nghĩa đã đủ điều kiện bật AI production.** Bản này có chat chỉ đọc,
bằng chứng từ dữ liệu tài khoản và đường gọi mô hình tùy chọn; chưa triển khai ghi kế hoạch qua chat.

## 1. Kết quả đã chạy

| Nhóm | Môi trường/thực chất kiểm tra | Kết quả |
| --- | --- | --- |
| Backend chat mới | FastAPI TestClient, đăng ký/phiên thật, PostgreSQL riêng; HTTP mô hình được giả lập | 50 ca đạt trong `test/test_chat.py` |
| Smoke script hiện có | Chạy lại cùng bộ chat, thư mục tạm riêng trên Windows | 4 ca đạt trong `test/test_live_smoke.py`; tổng lệnh này 54 ca đạt |
| Hồi quy backend đầy đủ | CI Ubuntu/PostgreSQL, gồm auth, dữ liệu, luật, xếp hạng, giải thích, hoàn tác và migration | **860 đạt, 1 bỏ qua** tại commit `58d025a`; job backend thành công |
| Web | Vitest/Testing Library, dùng mock theo hợp đồng để kiểm luồng giao diện | 168 ca đạt, 13 file; gồm kiểm ví dụ hợp đồng chat mới |
| Chromium production | Hai ca UI có HTTP giả lập; ba ca chat đăng nhập và gọi API/PostgreSQL thật tại máy phát triển | 5 đạt, 1 bỏ qua |
| Bài E2E bị bỏ qua | Đăng ký → nhập bảng điểm → gợi ý → lưu kế hoạch → đăng nhập lại của #81 | Chưa có `E2E_BASE_URL` tới staging đủ API-7; không tính là đã chạy thành công |
| Nhà cung cấp AI thật | Chưa có `OPENAI_API_KEY` trong môi trường; `CHAT_MODEL_ENABLED=0` trên server thử | Chưa chạy; không có kết quả đánh giá ngữ nghĩa, chi phí hoặc p95 mô hình thật |

Kiểm tra build/kiểu/lint: `ruff check .`, `npm run lint`, `npx tsc -b`, `npm run check:api`, `npm run build`.
Các lệnh được chạy trước khi bàn giao; CI là nguồn kiểm tra lại cho commit được push. Không diễn giải số
kiểm thử thành tỷ lệ chính xác của mô hình ngôn ngữ.

Đã kiểm tra lại ngày 2026-12-10: [CI của commit 58d025a](https://github.com/SE2026-AI/ai-07-explainable-course-recommender/actions/runs/48316527263)
có cả job `test` và `web` thành công. Lượt chạy đầy đủ đầu tiên trên Windows từng có 853 ca đạt, 1 bỏ qua
và 1 lỗi setup do quyền thư mục tạm. Ca đó đã chạy lại đạt với thư mục riêng; kết quả CI ở trên xác nhận lại
đầy đủ trên Ubuntu. Đây là lịch sử lỗi môi trường, không phải một ca còn thất bại trong CI.


## 2. Checklist chatbot: từng luồng và tiêu chí

Trạng thái **Đạt** dưới đây chỉ áp dụng cho môi trường và loại kiểm tra đã ghi. Tên test là điểm truy vết
trong [test backend](../../test/test_chat.py), [test web](../../src/web/src/test/chat.test.tsx) hoặc
[test trình duyệt](../../src/web/e2e/chat-real.spec.ts).

| Mã | Luồng/tính năng | Tiêu chí đánh giá | Trạng thái và bằng chứng |
| --- | --- | --- | --- |
| AUTH-01 | Chưa đăng nhập/hết phiên | Chat trả 401; không trả bằng chứng của người trước | Đạt — `test_chat_requires_session`, `test_chat_expired_session`, test client thông báo hết phiên |
| AUTH-02 | CSRF | Origin lạ hoặc Content-Type không phải JSON bị chặn | Đạt — `test_chat_csrf`; không bỏ kiểm CSRF để chạy trình duyệt |
| AUTH-03 | Hai tài khoản | Không dùng lại dữ liệu tài khoản A cho B | Đạt — `test_chat_isolates_accounts` |
| AUTH-04 | Chọn chủ dữ liệu giả | `user_id`, `results`, nguồn `admin` hoặc khóa ngoài schema bị từ chối | Đạt — `test_chat_rejects_invalid_input` |
| INPUT-01 | Câu hỏi đầu vào | Không nhận rỗng, trên 1.000 ký tự, bool giả, học kỳ ngoài 1–12, khoảng tín chỉ ngược | Đạt — các ca tham số hóa `test_chat_rejects_invalid_input` |
| INPUT-02 | Chưa chọn khung | Trả `profile_required`, không suy đoán hồ sơ | Đạt — `test_chat_profile_required` |
| COURSE-01 | Vì sao môn được gợi ý | Bằng chứng lấy đúng lý do và hạng từ tầng học vụ | Đạt — đối chiếu API v1 với 4 bảng điểm mẫu trong `test_chat_evidence_matches_v1_for_four_transcripts` |
| COURSE-02 | Môn học được nhưng chưa xếp | Dùng đúng `not_selected.text`, không tự bịa lý do | Đạt — cùng nhóm đối chiếu bốn bảng điểm mẫu |
| COURSE-03 | Thiếu tiên quyết/chưa học được | Dùng đúng `not_eligible.text` và mã môn liên quan | Đạt — backend bốn mẫu; Chromium điện thoại chọn MAT3533 và gọi API thật |
| COURSE-04 | Mã/tên không dấu hoặc tên trùng | Khớp tên dài đúng; trùng/nhiều môn hỏi lại; mã ngoài khung không được đoán | Đạt — `test_chat_ambiguous_and_accentless`, `test_chat_invalid_selected_course`, ca mã lạ |
| CREDIT-00 | Tín chỉ của một môn | Lấy trực tiếp từ khung, không suy ra từ xếp hạng | Đạt — `test_chat_course_credits_come_from_curriculum` |
| CREDIT-01 | Khoảng tín chỉ đang xem | Gửi đúng min/max của màn gợi ý và trả đúng `credit_window.text` | Đạt — đối chiếu backend bốn mẫu; test web kiểm body; Chromium hỏi tín chỉ |
| PROGRESS-01 | GPA/điều kiện tốt nghiệp | Dùng kết quả pipeline và hàm luật hiện có, có đường dẫn bằng chứng | Đạt — `test_chat_gpa_and_graduation_use_rules` |
| PLAN-01 | Kiểm kế hoạch đã lưu | Đọc đúng kế hoạch của tài khoản, trả tổng tín chỉ và vi phạm do luật tính | Đạt — `test_chat_plan_check_and_no_writes`; Chromium đọc kế hoạch thật |
| PLAN-02 | Kế hoạch chưa có | Trả `plan_not_found`, không âm thầm dựng kế hoạch mới | Đạt — `test_chat_plan_not_found` |
| PLAN-03 | Yêu cầu bỏ/sửa môn qua chat | Không ghi dữ liệu; hướng dẫn dùng các nút trên giao diện | Đạt — snapshot trước/sau không đổi; Chromium không phát sinh request ghi kế hoạch |
| SCOPE-01 | Nghề nghiệp/dự đoán điểm/câu không hiểu | Từ chối hoặc hỏi lại; không đưa lời khuyên ngoài dữ liệu | Đạt cho bộ câu hỏi tiếng Việt đã kiểm — `test_chat_unsupported_questions`; chưa tuyên bố hiểu mọi cách diễn đạt |
| AI-01 | Đồng ý gửi bằng chứng | Mặc định tắt; chỉ yêu cầu diễn đạt khi người dùng bật cho phép và server có cấu hình | Đạt — backend kiểm gọi/không gọi, web kiểm `allow_model`, Chromium kiểm ô mặc định |
| AI-02 | Dữ liệu gửi nhà cung cấp | Không có câu hỏi nguyên văn, email, cookie, toàn bộ bảng điểm hoặc tool | Đạt với HTTP giả lập — `test_chat_question_instructions_never_reach_model`, `test_model_http_adapter` |
| AI-03 | Lỗi mạng/timeout/refusal/JSON sai/quá lớn/incomplete | Chỉ một lần gọi, quay về bằng chứng gốc | Đạt với HTTP giả lập — các biến thể `test_model_http_adapter` |
| AI-04 | Mã môn/số liệu/nguồn do mô hình bịa | Loại nguồn lạ, nguồn trùng, mã môn lạ (cả chữ thường), số mới | Đạt với dữ liệu giả lập — `test_model_rejects_new_data_or_sources`, `test_model_rejects_lowercase_fabricated_course` |
| AI-05 | Thiếu khóa/cấu hình | Không gửi mạng; lời giải thích gốc vẫn dùng được | Đạt — `test_model_missing_key_never_calls_network`; server thử đang tắt AI |
| LIMIT-01 | Hạn mức phút/ngày | Trả 429 cho yêu cầu vượt hạn mức; chuyển ngày mở lại đúng | Đạt trong một tiến trình — `test_chat_rate_limit_and_daily_model_budget`, `test_chat_daily_request_limit` |
| LIMIT-02 | Đồng thời/ngân sách AI | Trong 24 yêu cầu đồng thời chỉ nhận 6 ở cùng phút; hết ngân sách không gọi thêm mô hình | Đạt trong một tiến trình — `test_chat_quota_is_thread_safe`, kiểm ngân sách ngày |
| UI-01 | Bằng chứng và nguồn | Hiện dữ liệu gốc cạnh câu trả lời cùng thời điểm đọc | Đạt — test web + Chromium thật |
| UI-02 | HTML/ảnh/link do mô hình sinh | Chỉ hiển thị văn bản, không tải ảnh/URL bên ngoài | Đạt — `renders model output as text, never HTML or remote images`; backend cũng loại đầu ra này |
| UI-03 | Lỗi API | Giữ câu hỏi để sửa/thử lại; không gọi hàm lưu kế hoạch | Đạt — test web lỗi 429 |
| UI-04 | Rời trang/đăng xuất | Hủy request phía trình duyệt khi rời trang; hội thoại không sang phiên đăng nhập sau | Đạt — hai test lifecycle web. Hủy trình duyệt không cam kết dừng ngay request mô hình đã gửi trên server |
| UI-05 | Điện thoại | Khung chat không làm trang tràn ngang ở 390 px | Đạt — Chromium kiểm `scrollWidth <= 390`; đã sửa min-width của grid/khung chọn |

## 3. Đánh giá hồi quy các tính năng website hiện có

| Luồng | Đánh giá đã có | Chưa được suy ra từ kết quả này |
| --- | --- | --- |
| Đăng ký/đăng nhập/đăng xuất, đổi mật khẩu, xóa tài khoản | Bộ backend auth/tài khoản và các test web tài khoản đã chạy; Chromium chat dùng đăng nhập thật | Không thay thế kiểm nhà cung cấp email/SSO; chúng vẫn ngoài phạm vi |
| Chọn khoa/ngành/khung và đồng ý chính sách | Test web production/bộ chọn/đăng ký qua; schema chat không đổi body đăng ký | Metadata khoa thật và nội dung chính sách production vẫn thuộc các phụ thuộc #81 |
| Nhập/xuất/lưu bảng điểm, bản nháp dùng thử | Bộ test bảng điểm web và chuẩn hóa/backend đã chạy | Chưa xác nhận toàn luồng v2 trên staging có API-7 |
| Tiến trình và điều kiện tốt nghiệp | Test luật, pipeline và web đã chạy; chat dùng lại chúng | Không đo độ hữu ích với sinh viên thật bằng số unit test |
| Gợi ý và kế hoạch | Test xếp hạng/kiểm kế hoạch/backend và web đã chạy; chat đọc kế hoạch thật tại máy thử | Không suy ra API-7 đã merge hoặc toàn bộ màn web production đã được nghiệm thu |
| Bỏ môn/hoàn tác 300 giây/xung đột hai tab | Bộ test VT097 v2, luật saved-plan và UI kế hoạch đã chạy | Bỏ môn/xác nhận qua **chat** chưa triển khai; không tính test nút thường thành test hành động chat |
| Admin | Test giao diện mock và ca Chromium tải JSON/hiện từng lỗi qua | Chưa kiểm tích hợp với API-8 thật |
| Production | Build qua; kiểm ẩn `/students/*` và link chính sách trên bản production qua | Chưa xác nhận HTTPS, sao lưu, domain hoặc staging triển khai thật |

## 4. Các cổng chưa đạt/chưa chạy

- [ ] **Mô hình thật:** chạy bộ câu hỏi tiếng Việt, review từng khẳng định theo bằng chứng; đo tỷ lệ suy diễn,
  cách xử lý câu mơ hồ và độ hữu ích. Kiểm schema không bảo đảm mọi câu diễn đạt đúng ngữ nghĩa.
- [ ] **Chi phí và hiệu năng mô hình thật:** đo p50/p95, số token, chi phí/lượt và ngân sách người dùng/ngày.
  Các giới hạn hiện có là giới hạn thực thi, không phải số đo đã đạt.
- [ ] **Quota production:** bộ đếm hiện ở RAM một tiến trình, reset khi restart. Cần quota chia sẻ/bền vững,
  giới hạn ngân sách ở nhà cung cấp và thử nhiều worker trước khi bật AI production.
- [ ] **Chính sách dữ liệu:** chốt nhà cung cấp, thời hạn lưu và nội dung đồng ý gửi bằng chứng. `store=false`
  không thay cho việc xác minh chính sách lưu giữ của nhà cung cấp.
- [ ] **Toàn luồng #81 trên staging:** chạy bài `account.spec.ts` sau khi API-7 và dữ liệu tương ứng sẵn sàng.
- [ ] **Giai đoạn C4:** đề xuất thay đổi, xác nhận, kiểm phiên bản/dấu nguồn nguyên tử, hạn dùng và xác nhận
  một lần. Bản này chủ động chỉ đọc, không có endpoint xác nhận ghi.

Kết luận: có thể review và dùng thử **chat chỉ đọc với bằng chứng gốc**. Chưa đủ căn cứ để công bố chất
lượng AI thật, bật gửi dữ liệu ra nhà cung cấp trên production, hoặc cho chatbot thực hiện thay đổi.

## 5. Cách chạy lại

Backend, PostgreSQL kiểm thử phải là môi trường riêng:

```sh
python -m pytest test/test_chat.py test/test_live_smoke.py -q
ruff check .
python -m tools.export_openapi
```

Trên Windows, nếu pytest báo không có quyền ở thư mục tạm mặc định, dùng `--basetemp` trỏ tới một đường dẫn
**mới dành riêng cho lần test**. Pytest quản lý/xóa thư mục đó; không trỏ tới thư mục có dữ liệu cần giữ.

Trong `src/web`:

```sh
npm run gen:api
npm run lint
npm test
npx tsc -b
npm run check:api
npm run build
npx playwright install chromium
npm run test:e2e
```

Để chạy ba ca Chromium chat thật, chuẩn bị tài khoản **thử** đã có hồ sơ, bảng điểm và kế hoạch, chạy API
với `CHAT_MODEL_ENABLED=0`, rồi đặt `CHAT_E2E_EMAIL` và `CHAT_E2E_PASSWORD`. Nếu không đặt, các ca này bỏ qua
và không được tính là đã kiểm tích hợp. Test chat thật không thay/xóa bảng điểm hoặc kế hoạch của tài khoản.
Vite preview mặc định chuyển `/v1`, `/v2` tới API ở cổng 8000. Trên local cần cấu hình `WEB_ORIGIN` khớp
đúng origin web đang dùng; không tắt CSRF để chạy test. Staging riêng đặt `E2E_BASE_URL` theo cấu hình Playwright.

## 6. Cấu hình bản thử

| Biến | Hành vi |
| --- | --- |
| `CHAT_MODEL_ENABLED` | Chỉ giá trị `1` mới cho phép đường gọi mô hình; mặc định tắt |
| `CHAT_MODEL` | Mã mô hình hỗ trợ structured outputs (OpenAI Responses API hoặc OpenAI-compatible `/chat/completions`, ví dụ `gemini-2.5-flash`, `gemini-2.5-flash-lite`); không có thì dùng lời gốc |
| `CHAT_MODEL_BASE_URL` | Tùy chọn. Để trống thì gọi `https://api.openai.com/v1/responses`; khi đặt (chỉ chấp nhận `https://` hoặc `http://localhost` / `http://127.0.0.1`) sẽ gọi `{base_url}/chat/completions`. Tự mặc định `https://generativelanguage.googleapis.com/v1beta/openai` nếu chỉ đặt `GEMINI_API_KEY` |
| `CHAT_MODEL_API_KEY` / `OPENAI_API_KEY` / `GEMINI_API_KEY` | Khóa chỉ ở server (ưu tiên theo thứ tự); không ghi vào repo, log hoặc biến Vite. Endpoint `localhost` (ví dụ Ollama) không bắt buộc khóa |
| `WEB_ORIGIN` | Origin web được phép theo cơ chế CSRF hiện có; trên local đặt rõ cổng web |

Thiếu khóa/dịch vụ lỗi vẫn dùng lời gốc. Không cần khóa AI để chạy unit test hoặc thử giao diện. Phần gọi
dịch vụ tham chiếu [Responses API](https://developers.openai.com/api/reference/resources/responses/methods/create)
và [Structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs); mô hình thật chưa
được chạy trong lần đánh giá này.

## 7. Ảnh bằng chứng từ API thật trên dữ liệu thử

![Chat desktop với lời giải thích gốc và nguồn](chat-desktop.png)

![Chat điện thoại 390 px, hỏi điều kiện tiên quyết](chat-mobile.png)
