# Cài đặt thông báo Telegram

Mercari Hunter gửi deal mới qua Telegram bằng Bot API chính thức. Mọi thứ chạy trên máy bạn: không webhook, không ngrok, không server ngoài. **Ứng dụng phải đang chạy** (cửa sổ “Mercari Hunter backend”); không cần mở tab dashboard.

## Các bước (khoảng 2 phút)
1. Mở Telegram, tìm **@BotFather** (có dấu tích xanh).
2. Gửi `/newbot`.
3. Đặt tên hiển thị, rồi username kết thúc bằng `bot` (vd `qb_mercari_bot`). BotFather trả về token dạng `123456789:AA…` — copy nó.
4. Mở Mercari Hunter → **Cài đặt** → mục **Telegram** → dán token vào ô “Bot token” → **Lưu**.
5. Trên Telegram, mở bot vừa tạo và bấm **Start** (gửi `/start`).
6. Quay lại Mercari Hunter, bấm **Tự dò Chat ID**. Nếu tìm thấy đúng một chat, Chat ID được lưu luôn; nếu nhiều, chọn tên của bạn.
7. Bấm **Kiểm tra kết nối** → phải hiện “Kết nối OK: @tên_bot”.
8. Bấm **Gửi tin thử** → Telegram nhận tin “Mercari Hunter — tin nhắn thử”.
9. Tick **Bật thông báo Telegram**.

## Tùy chọn
| Cài đặt | Mặc định | Ý nghĩa |
|---|---|---|
| Gửi kèm ảnh sản phẩm | bật | `sendPhoto` với ảnh thumbnail; lỗi ảnh → tự gửi lại dạng chữ có link |
| Báo giảm giá qua ngưỡng | bật | khi giá tụt xuống dưới giá tối đa của watch |
| Báo sức khỏe giám sát | tắt | báo khi nguồn ngừng có dữ liệu mới / có lại |
| Bỏ thông báo cũ hơn | 5 phút | sau mất mạng, deal cũ hơn mức này bị bỏ, không xả hàng loạt |

Mỗi watchlist (trang Watchlist → Sửa) có thêm: **Telegram**, **deal mới**, **giảm giá**. Công tắc chung trong Cài đặt luôn có quyền cao hơn.

## Hành vi cần biết
- Lần quét đầu (baseline) không gửi gì. Bật Telegram **không** gửi lại deal cũ hay deal chưa đọc.
- Một tin khớp nhiều watchlist → **một** tin Telegram, ghi đủ tên các watchlist.
- Tạm dừng giám sát → không tạo thông báo mới, thông báo đang chờ bị huỷ (không gửi muộn).
- Tắt Telegram → giám sát và cảnh báo trên máy vẫn chạy; không tích lại thông báo để gửi sau.
- “Phát hiện” là lúc ứng dụng thấy tin, **không** phải lúc người bán đăng. Giờ hiển thị theo giờ Việt Nam.
- Giá VND có chữ “ước tính” khi được quy đổi bằng tỷ giá trong Cài đặt; “giá Mercari hiển thị” khi Mercari tự hiện VND.
- Không đảm bảo “đúng một lần”: nếu Telegram không trả lời sau khi đã gửi (timeout), tin được đánh dấu “không rõ” và **không gửi lại** để tránh trùng.

## Bảo mật
- Token lưu trong `data/mercari_hunter.db` trên máy bạn (thư mục `data/` không vào git). API chỉ trả về dạng che `123456789:…abcd`; log tự che token.
- Có thể đặt `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` trong `.env` để nạp sẵn lần đầu; Telegram vẫn tắt cho tới khi bạn bật.
- Lộ token? Vào @BotFather → `/revoke` để cấp token mới, rồi dán lại.

## Sự cố
| Thông báo | Cách xử lý |
|---|---|
| “bot token không hợp lệ” | Copy lại token từ BotFather (không thừa dấu cách) |
| “Chat ID không tồn tại” / “bot bị chặn” | Mở bot, bấm Start (hoặc bỏ chặn), Tự dò Chat ID lại |
| “Chưa thấy tin /start nào” | Gửi `/start` cho bot rồi bấm dò ngay (Telegram chỉ giữ tin chờ trong 24 giờ) |
| Không nhận gì dù bật | Kiểm tra giám sát đang chạy, watchlist bật Telegram, trang Sức khỏe → dòng Telegram |
| HTTP 429 | Telegram giới hạn tốc độ; ứng dụng tự chờ `retry_after` rồi gửi |
