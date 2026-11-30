# Tra cứu MST & BHXH — Streamlit

Ứng dụng tra cứu MST và BHXH được chuyển từ phiên bản desktop Tkinter sang Streamlit, có thể deploy bằng GitHub + Streamlit Community Cloud.

## Đăng nhập và phân quyền

- Chỉ đăng nhập bằng Google OAuth/OIDC; ứng dụng **không đọc, không xác thực và không dùng tài khoản Windows**.
- Chỉ chấp nhận email Google có claim `email_verified=true`.
- Sau khi Google xác thực email, ứng dụng kiểm tra email trong Google Sheet `User` để lấy quyền MST/BHXH và thời hạn sử dụng.
- Đăng nhập Google thành công không đồng nghĩa được quyền sử dụng: email vẫn phải được Admin cấp quyền trong Sheet.
- Email được lưu theo từng phiên Streamlit, tránh dùng chung danh tính giữa những người truy cập đồng thời.

## 1. Đưa source lên GitHub

1. Tạo một repository GitHub (có thể Public).
2. Upload toàn bộ nội dung folder này vào thư mục gốc repository.
3. Không upload `.streamlit/secrets.toml`, OAuth Client Secret hoặc Apps Script usage key.
4. File `.gitignore` đã chặn `secrets.toml` và các file dữ liệu local.

## 2. Cấu hình Google OAuth một lần cho ứng dụng public

Vì app chạy trên Streamlit Cloud và người dùng đăng nhập qua trình duyệt, cần OAuth Client loại **Web application**. OAuth Client loại **Desktop app** trong bản desktop cũ không có redirect URL phù hợp với website Streamlit public.

Trong Google Cloud Console:

1. Chọn/tạo Google Cloud project và cấu hình OAuth consent screen.
2. Tạo OAuth Client ID, Application type = **Web application**.
3. Thêm Authorized redirect URI chính xác:
   `https://YOUR-APP-NAME.streamlit.app/oauth2callback`
4. Lưu `Client ID` và `Client Secret` để đưa vào Streamlit Cloud Secrets, không đưa lên GitHub.
5. Nếu OAuth consent screen ở chế độ External/Testing, thêm các tài khoản cần thử nghiệm vào Test users; nếu tổ chức Google Workspace cho phép, có thể cấu hình audience phù hợp với chính sách công ty.

Đây là cấu hình một lần cho app, không phải mỗi người dùng phải tự cấu hình. Mỗi người chỉ cần bấm **Đăng nhập Google** và chọn tài khoản của họ.

## 3. Deploy trên Streamlit Community Cloud

1. Đăng nhập https://share.streamlit.io/ bằng tài khoản GitHub.
2. Chọn **Create app** và chọn repository, branch `main`, file `app.py`.
3. Deploy app. Ghi lại URL được cấp, ví dụ `https://your-app-name.streamlit.app`.
4. Quay lại Google Cloud Console, cập nhật Authorized redirect URI bằng URL thật:
   `https://your-app-name.streamlit.app/oauth2callback`
5. Mở App settings → **Secrets** trên Streamlit Cloud và dán nội dung tương tự mẫu dưới đây, thay bằng thông tin thật:

```toml
[auth]
redirect_uri = "https://your-app-name.streamlit.app/oauth2callback"
cookie_secret = "CHUOI_NGAU_NHIEN_DAI_VA_BI_MAT"
client_id = "GOOGLE_WEB_CLIENT_ID"
client_secret = "GOOGLE_WEB_CLIENT_SECRET"
server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"

TRA_CUU_USAGE_URL = "YOUR_APPS_SCRIPT_WEB_APP_URL"
TRA_CUU_USAGE_KEY = "YOUR_APPS_SCRIPT_USAGE_KEY"
```

6. Save secrets và reboot/redeploy app nếu được yêu cầu.

## 4. Chạy local để kiểm tra

```bash
py -3.11 -m venv .venv
.venv\\Scripts\\activate
pip install -r requirements.txt
```

Tạo `.streamlit/secrets.toml` từ `.streamlit/secrets.toml.example`, dùng redirect URI local:

`http://localhost:8501/oauth2callback`

Sau đó chạy:

```bash
streamlit run app.py
```

## 5. Cấu trúc thư mục

```text
tra_cuu_streamlit/
├── app.py
├── requirements.txt
├── runtime.txt
├── README.md
├── .gitignore
└── .streamlit/
    ├── config.toml
    └── secrets.toml.example
```

## Chức năng

- Hai trang tra cứu MST và BHXH.
- Tải dữ liệu đầu vào từ Excel/CSV hoặc nhập/chỉnh sửa trực tiếp trong bảng.
- Tự động dò Tỉnh/TP BHXH nếu để trống theo logic trong bản gốc.
- Hiển thị tiến độ, kết quả, trạng thái, thống kê và xuất Excel.
- Kiểm tra quyền và thời hạn sử dụng theo Google Sheet `User`.
- Ghi nhận lượt sử dụng qua Apps Script nếu khai báo `TRA_CUU_USAGE_URL` và `TRA_CUU_USAGE_KEY`.

## Lưu ý vận hành

- Phiên bản Streamlit chạy xử lý tuần tự; các thao tác điều khiển hàng đợi/nhấn tạm dừng từng dòng của giao diện Tkinter chưa được chuyển đầy đủ.
- CAPTCHA/OCR và website nguồn có thể thay đổi; cần kiểm thử thực tế trên môi trường deploy.
- Streamlit Community Cloud là môi trường public: chỉ chia sẻ URL cho người cần dùng, nhưng lớp Google login và phân quyền Google Sheet vẫn được áp dụng.
- Không commit file `secrets.toml` hoặc bất kỳ OAuth secret/API key nào.
- File desktop ban đầu có OAuth Client Secret và Apps Script usage key được hard-code. Vì các giá trị này đã xuất hiện trong source được tải lên, nên thu hồi/rotate chúng trước khi public repository; dùng thông tin mới trong Streamlit Secrets.
