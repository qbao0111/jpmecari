# Hướng dẫn test cục bộ (UAT) — Mercari Hunter

> Ứng dụng chạy hoàn toàn trên máy bạn (127.0.0.1:8765). Không tự mua hàng. Telegram chưa có (Phase C).

## 1. Cài đặt & chạy
1. Cần Python 3.12 và Node 20+. Mọi thứ (venv, cache npm/pip, trình duyệt Playwright) nằm trong thư mục dự án trên ổ D.
2. Chạy `setup.bat` một lần (tạo `.venv`, cài thư viện, build giao diện, tạo `.env`, khởi tạo DB).
3. Chạy `start.bat` → trình duyệt mở `http://127.0.0.1:8765/`. Chạy lại khi đang chạy sẽ chỉ mở lại tab (không chạy 2 bản).

## 2. Ba loại nguồn dữ liệu — đọc kỹ
| Nguồn | Thu thập | Cần bạn thao tác? | Dữ liệu |
|---|---|---|---|
| `fixture` | dữ liệu mẫu | không | **GIẢ**, chỉ để thử giao diện |
| `companion` | thủ công | **CÓ** — bạn phải mở và tải lại trang Mercari | thật |
| `searchapi` | **tự động** | không | thật, qua bên thứ ba SearchApi.io (trả phí) |

Banner trên trang Giám sát luôn ghi rõ: tự động hay thủ công, có cần người thao tác không, thời điểm snapshot mới gần nhất, và cảnh báo khi dữ liệu mới ngừng về.

## 3. Bật giám sát tự động (SearchApi) — tùy chọn, tốn phí
1. Đăng ký tại searchapi.io (100 request dùng thử miễn phí), lấy API key.
2. Mở `.env`, điền `MH_SEARCHAPI_KEY=...` (giữ bí mật, không gửi cho ai). Có thể đặt `MH_SEARCHAPI_MAX_PER_HOUR` để chặn chi phí.
3. Khởi động lại `start.bat`. Cài đặt → mục SearchApi phải báo “đã có API key”.
4. Tạo watch với nguồn **searchapi**, bấm “Bắt đầu giám sát”. Banner phải chuyển xanh: “Đang giám sát TỰ ĐỘNG”.

Chi phí ước tính cho **mỗi** tìm kiếm: 30 s ≈ 86 400 request/tháng (gói BigData $250), 60 s ≈ 43 200, 120 s ≈ 21 600 (gói Production $100). SearchApi không liên kết với Mercari; bạn chịu điều khoản của họ.

## 4. Thêm watch
- Dán URL tìm kiếm Mercari (`https://jp.mercari.com/search?...`) vào ô nhập nhanh → từ khóa, giá, tình trạng được nhận diện.
- Chọn đơn vị giá **VND** hoặc **JPY** và khoảng giá “từ – đến”. Giá trong URL Mercari luôn là JPY.
- VND: dùng giá VND Mercari hiển thị; nếu nguồn trả JPY thì quy đổi bằng tỷ giá trong Cài đặt (đánh dấu “ước tính”).
- Lần quét đầu là **baseline**: tin có sẵn không báo; chỉ tin mới sau đó mới báo.

## 5. Kiểm tra cảnh báo
- Cài đặt → “Gửi cảnh báo thử”: phải có thông báo desktop + tiếng bíp + số chưa đọc tăng. Lần đầu trình duyệt sẽ hỏi quyền thông báo.
- Giảm giá: chỉ báo khi giá vượt xuống dưới mức tối đa của watch.

## 6. So sánh tốc độ thủ công
1. Mở song song tìm kiếm gốc trên Mercari (nút “Mở tìm kiếm gốc”).
2. Khi thấy tin mới trên Mercari, so với cột “Phát hiện lúc” (giờ chính xác đến giây) trong ứng dụng.
3. Trang Benchmark: chọn preset 30/60/90/120 s, xem P50/P95 của request, xử lý, độ trễ scheduler, **khoảng cách giữa 2 snapshot mới**, và **đăng bán → phát hiện** (chỉ có với SearchApi). Xuất CSV.
4. “Lô trùng snapshot cũ” không được tính là một lần quét thành công.

## 7. Companion (thủ công)
Cài Tampermonkey → Cài đặt → “cài userscript Mercari Hunter” → mở trang tìm kiếm Mercari và **tự tải lại** khi muốn cập nhật. Script không tự tải lại trang (không được xác minh là được Mercari cho phép).

## 8. Chạy nền khi khởi động Windows (tùy chọn)
Task Scheduler → Create Basic Task → Trigger “When I log on” → Action “Start a program” → `D:\jpmecariwatcher\start.bat`, thêm biến môi trường `MH_NO_BROWSER=1` nếu không muốn mở tab.

## 9. Sao lưu
`scripts\backup_db.bat` → bản sao DB vào `data\backups\`.

## 10. Sự cố thường gặp
- Banner vàng “không còn nhận dữ liệu mới”: xem trang Sức khỏe (401 = key sai/hết hạn → nguồn bị tạm dừng; 429 = hết hạn mức giờ, app tự chờ theo Retry-After).
- Không có thông báo: kiểm tra quyền thông báo của trình duyệt và Windows Focus Assist.
- Lỗi chữ Nhật trong console: `start.bat` đã đặt `PYTHONUTF8=1`.

## 11. Giới hạn
- Không có nguồn tự động miễn phí được Mercari cho phép. SearchApi là bên thứ ba trả phí, **chưa được kiểm chứng thực tế** (chưa có key).
- Companion cần bạn thao tác; fixture là dữ liệu giả.
