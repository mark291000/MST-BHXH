# Tra cứu MST & BHXH (Streamlit)

## Cấu trúc
app.py · excel_grid_comp/index.html · requirements.txt · packages.txt · .streamlit/config.toml · .streamlit/secrets.toml.example

## Deploy Streamlit Cloud
1. Đẩy toàn bộ thư mục lên GitHub (giữ nguyên thư mục excel_grid_comp và .streamlit).
2. Advanced settings → Python 3.12.
3. Secrets: dán nội dung secrets.toml.example và điền giá trị thật.
4. PROXY_URL: bắt buộc nếu "Kiểm tra kết nối" báo Trang MST/BHXH lỗi 403 hoặc timeout.
   Định dạng: http://user:pass@ip:port (proxy đặt tại Việt Nam).

## Chạy trên máy ở Việt Nam (không cần proxy)
pip install -r requirements.txt
streamlit run app.py
