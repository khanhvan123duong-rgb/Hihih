# Shop VKhanh - Bán Acc Free Fire

## Deploy lên Render

### Bước 1: Upload lên GitHub
Upload toàn bộ file trong folder này lên GitHub repo (không có thư mục con).

### Bước 2: Deploy
- Build Command: `pip install -r requirements.txt`
- Start Command: `gunicorn server:app --bind 0.0.0.0:$PORT --workers 2 --timeout 120`

### Bước 3: Persistent Disk (BẮT BUỘC)
Settings → Disks → Mount Path: `/data` → Size: 1GB

### Bước 4: Cài Webhook Bot Telegram
```
https://api.telegram.org/bot8986910167:AAE1VcSt2YAIAvMhOhfZATuy3hYkC8GKjGQ/setWebhook?url=https://[domain].onrender.com/tg-webhook
```

## Admin Web
- URL: `/admin`
- Username: `vkhanh`
- Password: `2011`

## Bot Telegram (lệnh cho admin)
- `/notice [nội dung]` — Đặt thông báo nổi
- `/notice_clear` — Xóa thông báo
- `/addbal [user] [số tiền]` — Cộng tiền
- `/subbal [user] [số tiền]` — Trừ tiền
- `/addacc [loại] [user|pass|platform|mô tả]` — Thêm acc
- `/listacc` — Xem acc còn
- `/listuser` — Danh sách users
- `/stats` — Thống kê
- `/sendmsg [user] [nội dung]` — Gửi thông báo cho user

## Loại acc: `kim_cuong` | `bach_kim` | `lv5`
