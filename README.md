# Tra cứu MST & BHXH – Web

Bản web của app desktop `tra_cuu_v22_V1.0.py`. Mỗi lần mở trang đều bắt buộc đăng nhập Google; quyền MST/BHXH vẫn đọc từ sheet **User** như bản desktop.

```
tra-cuu-web/
├─ frontend/                 → GitHub Pages (giao diện, chạy trên trình duyệt)
│  ├─ index.html
│  ├─ css/style.css
│  ├─ js/config.js           ← SỬA: API_BASE, GOOGLE_CLIENT_ID, Admin
│  ├─ js/app.js              đăng nhập Google, tab, phân quyền, hết phiên
│  ├─ js/panel.js            tra cứu, hàng đợi 3 luồng, tạm dừng/tiếp tục, Copy, Xuất XLSX
│  ├─ js/grid.js             bảng kiểu Excel (dán, copy, lọc, Ctrl+Z, Ctrl+D, danh sách Tỉnh/TP)
│  ├─ js/provinces.js        nhận diện Tỉnh/TP, sáp nhập, tự dò theo CCCD
│  ├─ js/api.js, dialog.js, util.js
│  └─ assets/favicon.svg
├─ backend/                  → API Python (FastAPI) – chạy trên Render/Cloud Run/VPS
│  ├─ app/main.py            các API /api/...
│  ├─ app/security.py        xác thực Google ID token + phiên đăng nhập
│  ├─ app/access.py          đọc sheet User (MST/BHXH, ngày hiệu lực)
│  ├─ app/mst.py, bhxh.py    tra cứu + giải captcha (ddddocr)
│  ├─ app/usage.py           ghi Lần sử dụng cuối / Tổng lượt tra cứu
│  ├─ Dockerfile, requirements.txt, .env.example
├─ apps-script/Code.gs       (tùy chọn) Web App ghi lượt sử dụng – chỉ dùng nếu muốn làm lại; nhớ đổi USAGE_KEY
├─ .github/workflows/pages.yml   tự deploy frontend lên GitHub Pages
└─ render.yaml               cấu hình deploy backend lên Render
```

## Vì sao cần backend?

GitHub Pages chỉ chạy file tĩnh. Trình duyệt không thể gọi trực tiếp trang thuế/BHXH (bị chặn CORS, không giải được captcha) và không được để lộ Sheet ID, USAGE_KEY. Vì vậy:

- **Frontend (public trên GitHub Pages):** giao diện, đăng nhập Google.
- **Backend (API riêng):** kiểm tra token Google + quyền trong sheet User **ở mỗi request**, tra cứu, giải captcha, ghi lượt sử dụng. Người không có tên trong sheet thì không gọi được API, dù đọc được code frontend.

---

## Bước 1 – Tạo Google OAuth Client ID (loại Web)

Client ID cũ loại *Desktop app* không dùng được cho web.

1. Vào https://console.cloud.google.com → chọn project đang dùng.
2. **APIs & Services → OAuth consent screen**: User type *External*, điền tên app, email hỗ trợ → **Publish app** (nếu để *Testing* thì chỉ test user đăng nhập được).
3. **APIs & Services → Credentials → Create credentials → OAuth client ID**
   - Application type: **Web application**
   - **Authorized JavaScript origins**: thêm
     - `https://<ten-github>.github.io`
     - `http://localhost:5500` (để chạy thử trên máy)
   - Không cần Redirect URI.
4. Copy **Client ID** (dạng `xxxx.apps.googleusercontent.com`).

## Bước 2 – Deploy backend lên Render

1. Đẩy toàn bộ thư mục này lên một repo GitHub (xem Bước 4).
2. Vào https://dashboard.render.com → **New → Blueprint** → chọn repo → Render đọc `render.yaml` và tạo service `tracuu-api` (Docker, region Singapore).
3. Điền các biến môi trường khi được hỏi:

| Biến | Giá trị |
|---|---|
| `GOOGLE_CLIENT_ID` | Client ID ở Bước 1 |
| `SESSION_SECRET` | Render tự tạo |
| `ALLOWED_ORIGINS` | `https://<ten-github>.github.io` |
| `SHEET_ID` | ID Google Sheet phân quyền (sheet đang dùng cho app desktop) |
| `USAGE_URL` | Link Web App Apps Script đang dùng (`.../exec`) |
| `USAGE_KEY` | Giống `USAGE_KEY` trong Apps Script |
| `ADMIN_NAME`, `ADMIN_PHONE` | Thông tin Admin |

4. Chờ deploy xong, mở `https://tracuu-api.onrender.com/api/health` → thấy `{"ok":true,...}` là được. Ghi lại URL này.

> Gói Free của Render sẽ "ngủ" khi không dùng (lần mở đầu chờ khá lâu) và RAM thấp, dễ thiếu cho ddddocr → nên dùng gói trả phí (`plan: starter` trong `render.yaml`).
>
> Nếu tra cứu báo *hết thời gian chờ / máy chủ ngắt kết nối* liên tục, nghĩa là trang .gov.vn đang chặn IP nước ngoài → chạy backend trên VPS/máy chủ đặt tại Việt Nam bằng chính `Dockerfile` này:
> `docker build -t tracuu-api backend && docker run -d -p 8000:8000 --env-file backend/.env tracuu-api`

## Bước 3 – Cấu hình frontend

Sửa `frontend/js/config.js`:

```js
API_BASE: "https://tracuu-api.onrender.com",          // URL backend ở Bước 2
GOOGLE_CLIENT_ID: "xxxx.apps.googleusercontent.com",  // Client ID ở Bước 1
```

## Bước 4 – Đưa lên GitHub và bật GitHub Pages

```bash
cd tra-cuu-web
git init
git add .
git commit -m "Tra cuu MST BHXH web"
git branch -M main
git remote add origin https://github.com/<ten-github>/tra-cuu-web.git
git push -u origin main
```

Trên GitHub: **Settings → Pages → Build and deployment → Source: GitHub Actions**. Workflow `pages.yml` tự chạy; xong sẽ có link `https://<ten-github>.github.io/tra-cuu-web/`.

Mỗi lần sửa file trong `frontend/` và push, trang tự cập nhật (không cần gửi bản EXE mới cho người dùng).

## Bước 5 – Kiểm tra

1. Mở link GitHub Pages → bấm **Đăng nhập bằng Google**.
2. Tài khoản có trong sheet User (MST/BHXH = *Hoạt động*, còn hiệu lực) → vào app; tab không có quyền hiện khóa.
3. Dán dữ liệu → **Bắt đầu tra cứu** → kiểm tra cột *Lần sử dụng cuối / Tổng lượt tra cứu* trên sheet sau ~20 giây.

## Chạy thử trên máy

```bash
cd backend
pip install -r requirements.txt
copy .env.example .env      # rồi điền giá trị; Windows: dùng set/PowerShell để nạp biến
uvicorn app.main:app --port 8000
```
Mở terminal khác:
```bash
cd frontend
python -m http.server 5500
```
Đặt `API_BASE: "http://localhost:8000"` trong `config.js`, `ALLOWED_ORIGINS=http://localhost:5500`, rồi mở http://localhost:5500.

## Khác biệt so với bản desktop

- Luôn đăng nhập Google (bỏ kiểm tra tài khoản Windows). Phiên lưu trong tab trình duyệt, đóng tab là phải đăng nhập lại; mặc định hết hạn sau 8 giờ (`SESSION_HOURS`). Hết phiên giữa chừng → hiện hộp đăng nhập lại, dữ liệu trong bảng giữ nguyên và tự tra tiếp.
- Quyền được kiểm tra lại trên server ở mọi lượt tra (cache 60 giây) → thu hồi quyền trên sheet có hiệu lực gần như ngay.
- Bỏ kiểm tra phiên bản / Link update (web luôn là bản mới nhất); sheet *App version* không còn dùng.
- Giữ nguyên: bảng kiểu Excel (dán từ Excel, Ctrl+C/V/X/Z/D, lọc theo cột), 3 request đồng thời, tạm dừng/tiếp tục từng dòng và toàn bộ, nút tra lại, gộp dòng trùng, tự dò Tỉnh/TP theo CCCD + danh sách Tỉnh/TP, Copy bảng giữ định dạng, Xuất XLSX.
- Giới hạn tốc độ (HTTP 429): server tự chờ ngắn 1 lần; nếu vẫn bị chặn thì app tạm dừng và báo chờ 15–30 phút.

## Bảo mật – lưu ý trước khi public repo

- **Không** đưa file `tra_cuu_v22_V1.0.py` vào repo public: file đó chứa `GOOGLE_CLIENT_SECRET` và `USAGE_KEY`. Vì 2 giá trị này đã nằm trong bản EXE phát hành, nên tạo lại secret của OAuth client Desktop và đổi `USAGE_KEY` (cập nhật cả Apps Script và biến `USAGE_KEY` trên Render).
- Sheet ID, USAGE_URL, USAGE_KEY chỉ nằm trong biến môi trường backend, không nằm trong code.
- Sheet User đang được đọc qua link CSV công khai (giống bản desktop) → giữ kín Sheet ID.
