# Tra cứu MST & BHXH — Streamlit

Ứng dụng web tra cứu MST và BHXH, được chuyển từ bản desktop Tkinter. Bản web dùng chung các thuật toán tra cứu/OCR, phân quyền, ánh xạ tỉnh sau sáp nhập và bộ điều phối xử lý của bản Python desktop.

## Đăng nhập và phân quyền

- Đăng nhập bằng Google OAuth/OIDC trên Streamlit.
- Chỉ chấp nhận email Google có `email_verified=true`.
- Sau đăng nhập, ứng dụng kiểm tra email trong Google Sheet `User` để lấy quyền MST/BHXH và thời hạn sử dụng.
- Đăng nhập Google thành công không đồng nghĩa được cấp quyền.
- Danh tính được quản lý theo từng phiên Streamlit.

## Deploy lên Streamlit Community Cloud

1. Đưa toàn bộ nội dung thư mục này vào thư mục gốc repository GitHub.
2. Không commit `.streamlit/secrets.toml`, OAuth Client Secret hoặc Apps Script usage key.
3. Tạo OAuth Client loại **Web application** trong Google Cloud Console.
4. Thêm redirect URI chính xác:
   `https://YOUR-APP-NAME.streamlit.app/oauth2callback`
5. Vào Streamlit Cloud → App settings → Secrets và cấu hình:

```toml
[auth]
redirect_uri = "https://YOUR-APP-NAME.streamlit.app/oauth2callback"
cookie_secret = "A_LONG_RANDOM_SECRET"
client_id = "GOOGLE_WEB_CLIENT_ID"
client_secret = "GOOGLE_WEB_CLIENT_SECRET"
server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"

# Optional. Only required if usage reporting is enabled.
TRA_CUU_USAGE_URL = ""
TRA_CUU_USAGE_KEY = ""
```

6. Deploy với `app.py` là Main file.
7. Nếu OAuth consent screen đang ở chế độ Testing, thêm email thử nghiệm vào Test users.

## Chạy local

```bash
py -3.11 -m venv .venv
.venv\\Scripts\\activate
pip install -r requirements.txt
```

Sao chép `.streamlit/secrets.toml.example` thành `.streamlit/secrets.toml`, thay thông tin OAuth và dùng redirect URI local:

`http://localhost:8501/oauth2callback`

Chạy:

```bash
streamlit run app.py
```

## Chức năng

- Tra cứu MST và BHXH.
- Nhập dữ liệu trực tiếp hoặc nạp Excel/CSV.
- Nhận diện Tỉnh/TP và tự dò theo CCCD khi để trống tỉnh.
- CAPTCHA/OCR, retry captcha, xử lý kết nối SSL/TLS cũ, throttling khi gặp HTTP 429.
- Dùng chung Scheduler tối đa 3 worker của bản desktop; tự dò BHXH theo thứ tự tỉnh được lập từ CCCD.
- Kiểm tra quyền và thời hạn sử dụng theo Google Sheet `User`.
- Kiểm tra phiên bản theo sheet `App version`, theo nguyên tắc fail-open khi không kết nối được.
- Xuất kết quả XLSX.
- Ghi nhận lượt sử dụng tùy chọn qua Apps Script nếu cấu hình trong Secrets.

## Khác biệt với bản desktop

Tkinter và Streamlit không có cùng hệ thống render. Bản web không thể giống tuyệt đối từng pixel và toàn bộ thao tác native của `ExcelGrid` trên desktop. Bản này dùng giao diện web tương đương về tông màu, cấu trúc trang, tab, bảng nhập, trạng thái, thống kê và xuất Excel. Các tương tác desktop như popup filter riêng, clipboard HTML, phím tắt Excel, pause/resume từng dòng và retry animation chưa được chuyển nguyên trạng.

## Bảo mật

Bản desktop gốc có OAuth Client Secret và Apps Script usage key được hard-code trong source. Vì source đã được chia sẻ/tải lên, hãy thu hồi hoặc rotate các thông tin đó trước khi tiếp tục sử dụng/public repository. Bản Streamlit trong ZIP không nhúng OAuth Client Secret hoặc usage key; chỉ cấu hình qua Streamlit Secrets.
