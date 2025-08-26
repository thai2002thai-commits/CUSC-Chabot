### Hướng dẫn cài đặt CUSC ChatBot

## 🤖 CUSC ChatBot

CUSC ChatBot là một ứng dụng ChatBot hỗ trợ giải đáp thông tin & quy định nội bộ cho Trung tâm CUSC. Ứng dụng được viết bằng Python, UI Streamlit.

## 🚀 Cài đặt và chạy ChatBot

1. Cài Python 3.10 trở lên nếu chưa có: [https://www.python.org/downloads/](https://www.python.org/downloads/)  
   > Khi cài, nhớ chọn **“Add Python to PATH”** để có thể sử dụng Python trong terminal.

2. Tải thư mục mã nguồn ChatBot về máy nếu chưa có (giải nén nếu là file nén).
    > Cấu trúc thư mục cần thiết để chạy ChatBot:
    CUSC_CHATBOT & HƯỚNG DẪN CÀI ĐẶT/
        ├── docstore_bytes/            # Thư mục cơ sở dữ liệu docstore
            ├── doc1...
            ├── doc2...
            ├── doc3...
            ...
        ├── login_status/              # Thư mục lưu các file trạng thái đăng nhập người dùng
            ├── login_status_account1...
            ├── login_status_account2...
            ...
        ├── Avatar.html                # File mô hình nữ trợ lý 3D
        ├── ChatBotFastAPI.py          # File backend FastAPI
        ├── ChatBotMini.py             # File frontend Streamlit (phiên bản ChatBot thu gọn)
        ├── ChatBotTest3.py            # File frontend Streamlit (phiên bản ChatBot đầy đủ)
        ├── CUSC Logo Series.png       # Hình ảnh logo trung tâm CUSC
        ├── hashpassword.py            # File hash password cho tài khoản quản trị viên
        ├── qdrantvectorstore.py       # File tạo QDRant vectorstore mới khi cần
        ├── README.md                  # File hướng dẫn cài đặt
        ├── requirements.txt           # File danh sách thư viện cần cài
        ├── Run_ChatBot.bat            # File khởi động chatbot
        ├── whisper_stt.py             # File xử lý chức năng ghi âm
        ...

3. Mở terminal (CMD hoặc PowerShell) ngay tại thư mục chứa chatbot.  
   👉 Bấm `Shift + chuột phải` vào thư mục, chọn **“Open PowerShell window here”**.

4. Tạo và kích hoạt môi trường ảo (khuyến nghị):
   ```powershell
   python -m venv venv
   .\venv\Scripts\activate

5. Cài đặt thư viện cần thiết:
    > pip install -r requirements.txt

6. Khởi động chatbot:
    > .\Run_ChatBot.bat

Sau khi chạy, chatbot sẽ tự động khởi động backend, frontend. Người dùng có thể tương tác với chatbot thông qua giao diện Streamlit trên trình duyệt.