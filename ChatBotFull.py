import re
import json
import uuid
import base64
import os.path
import requests
import time
import datetime
import calendar
import streamlit as st
import streamlit.components.v1 as components
from whisper_stt import whisper_stt
from streamlit_javascript import st_javascript

LOGIN_STATUS_DIR = "login_status"  # thư mục chứa file trạng thái

def get_login_status_file(username):
    return os.path.join(LOGIN_STATUS_DIR, f"login_status_{username}.json")

def save_login_status(username, role):
    login_data = {
        "username": username,
        "role": role
    }
    file_path = get_login_status_file(username)
    with open(file_path, "w") as f:
        json.dump(login_data, f)

def load_login_status(username):
    file_path = get_login_status_file(username)
    if os.path.exists(file_path):
        with open(file_path, "r") as f:
            try:
                return json.load(f)
            except json.JSONDecodeError:
                return None
    return None

def delete_login_status(username):
    file_path = get_login_status_file(username)
    if os.path.exists(file_path):
        os.remove(file_path)

def process_rules_file(image_input):
    # Bước 1. Kiểm tra loại đầu vào
    if isinstance(image_input, str) and (image_input.startswith("http://") or image_input.startswith("https://")):
        # Trường hợp là URL
        image_url_payload = {"url": image_input}
    else:
        # Trường hợp là file
        if isinstance(image_input, str):
            file_extension = os.path.splitext(image_input)[1][1:]  # bỏ dấu chấm
            with open(image_input, 'rb') as f:
                base64_image = base64.b64encode(f.read()).decode('utf-8')
        else:
            file_extension = image_input.name.split(".")[-1].lower()
            base64_image = base64.b64encode(image_input.read()).decode('utf-8')

        image_url_payload = {
            "url": f"data:image/{file_extension};base64,{base64_image}"
        }

    # Bước 2. Gửi request
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {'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'}"
    }
    payload = {
        "model": "gpt-4o",
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Hãy trích xuất văn bản từ hình ảnh này."},
                    {"type": "image_url", "image_url": image_url_payload}
                ]
            }
        ],
    }
    response = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers=headers,
        json=payload
    )

    # Xử lý kết quả trả về
    try:
        file_content = response.json()['choices'][0]['message']['content']
    except KeyError:
        print("Response error:", response.json())
        file_content = "Không trích xuất được văn bản."

    return file_content

# Hàm thực thi
def main():
    st.set_page_config(page_title="CUSC Chatbot")

    # Khởi tạo session_id giúp backend nhận diện từng phiên làm việc của người dùng
    if 'session_id' not in st.session_state:
        st.session_state.session_id = str(uuid.uuid4())
    if 'username' not in st.session_state:
        st.session_state.username = None
    if 'personal_title' not in st.session_state:
        st.session_state.personal_title = None   
    if 'personal_role' not in st.session_state:
        st.session_state.personal_role = None   
    if 'role' not in st.session_state:
        st.session_state.role = None   
    if "page" not in st.session_state:
        st.session_state.page = "Đăng nhập"

    # Lấy username đã lưu (nếu có)
    username_from_local = st_javascript("localStorage.getItem('saved_username');", key="get_saved_user")

    if st.session_state.get("username") is None and username_from_local:
        login_data = load_login_status(username_from_local)
        if login_data:
            st.session_state.username = login_data.get('username')
            st.session_state.role = login_data.get('role')

    if st.session_state.get("just_registered", False):
        st.toast("Đăng ký thành công! Đang chuyển hướng đến trang đăng nhập...", icon="✅")
        time.sleep(2)  # Cho người dùng thấy thông báo
        st.session_state.page = "Đăng nhập"
        st.session_state.just_registered = False
        st.rerun()

    query_params = st.query_params
    from_minichat = query_params.get("from_minichat", [None])[0]

    # --- Nếu mở từ minichat thì buộc đăng xuất ---
    if from_minichat:
        delete_login_status(st.session_state.username)
        st.session_state.username = None
        st.session_state.role = None
        st.session_state.session_id = str(uuid.uuid4())
        st.session_state.conversation = []
        st.session_state.bot_reply = None
        st.session_state.just_received_reply = False
        st.session_state.pending_api_call = False
        st.session_state.pending_question = ""
        st.session_state.stop_reading_now = False

    # Nếu chưa đăng nhập, hiển thị form đăng nhập
    if st.session_state.username is None:
        # Dừng giọng đọc nếu có
        components.html("""
            <iframe id="avatar-frame" src="https://cbot.cusc.vn/model/Avatar.html" width="0" height="0" style="border:none;"></iframe>
            <script>
                const frame = document.getElementById("avatar-frame");
                if (frame && frame.contentWindow) {
                    frame.contentWindow.postMessage({ type: "stop" }, "https://cbot.cusc.vn/model");
                }
            </script>
        """, height=0)

        st.sidebar.image("CUSC Logo Series.png", width=150)
        st.sidebar.markdown(
            "<h2 style='color: #2c5088; text-align:center;'>CUSC CHATBOT: LOGIN</h2>",
            unsafe_allow_html=True
        )

        st.markdown("<h1 style='color: #2c5088;'>🔐 Đăng nhập</h1>", unsafe_allow_html=True)
        with st.form("login_form"):
            username = st.text_input("Tài khoản CUSC", key="login_username", autocomplete="off")
            password = st.text_input("Mật khẩu CUSC", type="password", key="login_password")
            login_submit = st.form_submit_button("Đăng nhập")
        
        if login_submit:
            try:
                response = requests.post(
                    "http://localhost:8000/login",
                    json={"username": username, "password": password}
                )
                if response.status_code == 200:
                    result = response.json()
                    st.session_state.username = result['username']
                    st.session_state.role = result['role']
                    st.session_state.personal_title = result.get('personal_title')
                    st.session_state.personal_role = result.get('personal_role')
                    save_login_status(result['username'], result['role'])

                    # Lưu username vào localStorage để ghi nhớ lần sau
                    st_javascript(f"localStorage.setItem('saved_username', '{result['username']}');", key="save_user")

                    st.success(f"Đăng nhập thành công! Xin chào {result['username']}.")
                    st.toast("✅ Đăng nhập thành công! Đang chuyển hướng...")
                    time.sleep(2)
                    st.query_params.clear() 
                    st.rerun()
                else:
                    st.error(response.json().get("detail", "Đăng nhập thất bại."))
            except Exception as e:
                st.error(f"Lỗi kết nối server: {e}")

    else:
        # Nếu đã đăng nhập:
        st.sidebar.image("CUSC Logo Series.png", width=150)
        st.sidebar.markdown(
            f"""
            <h2 style='color: #2c5088; text-align:center;'>CUSC CHATBOT</h2>
            <p style='color: #2c5088; text-align:center;'>Xin chào, {st.session_state.username}!</p>
            """,
            unsafe_allow_html=True
        )
        # Thêm nút đăng xuất
        if st.sidebar.button("🚪 Đăng xuất"):
            delete_login_status(st.session_state.username)

            st_javascript("localStorage.removeItem('saved_username');", key="clear_user")

            st.session_state.username = None
            st.session_state.role = None
            st.session_state.session_id = str(uuid.uuid4())
            st.session_state.conversation = []
            st.session_state.question = ""
            st.session_state.bot_reply = None
            st.session_state.just_received_reply = False
            st.session_state.pending_api_call = False
            st.session_state.pending_question = ""
            st.session_state.stop_reading_now = False
            st.rerun()

        # Phân quyền sidebar
        if st.session_state.role == "admin":
            menu_option = st.sidebar.selectbox(
                "Chọn Chức Năng", 
                ["Chatbot", "Bổ Sung Thông Tin & Quy Định", "Danh Sách Thông Tin & Quy Định - Administrator", "Xét Duyệt Thông Tin & Quy Định", "Quản Lý Sử Dụng Chatbot", "Quản Lý Chi Phí OpenAI API", "Quản Lý Thao Tác Bổ Sung Thông Tin & Quy Định", "Hướng Dẫn Sử Dụng - Administrator", "Thông Tin Tài Khoản"]
            )
        else:
            menu_option = st.sidebar.selectbox("Chọn Chức Năng", ["Chatbot", "Danh Sách Thông Tin & Quy Định - User", "Hướng Dẫn Sử Dụng - User", "Thông Tin Tài Khoản"])

        # Trang Thông Tin Tài Khoản
        if menu_option == "Thông Tin Tài Khoản":
            st.markdown("<h1 style='color: #2c5088;'>👤 Thông Tin Tài Khoản</h1>", unsafe_allow_html=True)

            tab1, tab2 = st.tabs(["🔑 Thông Tin Chung", "🎯 Cá Nhân Hóa"])

            with tab1:
                st.write(f"**Tên đăng nhập:** {st.session_state.username}")
                st.write(f"**Quyền hạn:** {st.session_state.role}")

            with tab2:
                st.markdown("### ✨ CUSC Chatbot nên gọi bạn là gì?")

                # Gửi yêu cầu lấy thông tin cá nhân hóa từ backend
                try:
                    response = requests.post(
                        "http://localhost:8000/get_personal_info",
                        json={
                            "username": st.session_state.username
                        }
                    )
                    if response.status_code == 200:
                        result = response.json()
                        st.session_state.personal_title = result.get("personal_title") or "Chưa thiết lập"
                        st.session_state.personal_role = result.get("personal_role") or "Chưa thiết lập"
                    else:
                        st.session_state.personal_title = "Chưa thiết lập"
                        st.session_state.personal_role = "Chưa thiết lập"
                except Exception as e:
                    st.error(f"Lỗi khi tải thông tin cá nhân hóa: {e}")
                    st.session_state.personal_title = "Chưa thiết lập"
                    st.session_state.personal_role = "Chưa thiết lập"

                # Hiển thị giao diện nhập
                title_input = st.text_input("", placeholder="Danh xưng")
                st.markdown(f"<small style='color:gray;'>Danh xưng hiện tại: {st.session_state.personal_title}</small>", unsafe_allow_html=True)

                st.markdown("### 👤 Bạn đang dùng CUSC Chatbot với vai trò gì?")
                role_input = st.text_input("", placeholder="Nhân viên, sinh viên, quản trị viên,...?")
                st.markdown(f"<small style='color:gray;'>Vai trò hiện tại: {st.session_state.personal_role}</small>", unsafe_allow_html=True)

                # Xử lý khi nhấn nút lưu
                if st.button("💾 Lưu"):
                    # Chỉ lấy giá trị mới nếu người dùng có nhập
                    new_personal_title = title_input.strip() or st.session_state.personal_title
                    new_personal_role = role_input.strip() or st.session_state.personal_role

                    try:
                        response = requests.post(
                            "http://localhost:8000/update_personal_info",
                            json={
                                "username": st.session_state.username,
                                "personal_title": new_personal_title,
                                "personal_role": new_personal_role
                            }
                        )
                        if response.status_code == 200:
                            st.success("Lưu cá nhân hóa thành công! Trang sẽ tự làm mới.")
                            st.session_state.personal_title = new_personal_title
                            st.session_state.personal_role = new_personal_role
                            st.rerun()
                        else:
                            st.error("Không thể lưu. Vui lòng thử lại.")
                    except Exception as e:
                        st.error(f"Lỗi kết nối server: {e}")

        # Trang Chatbot
        if menu_option == "Chatbot":
        # Khởi tạo các biến trạng thái để lưu trữ câu truy vấn của người dùng, câu trả lời của Chatbot, trạng thái của câu trả lời và toàn bộ đoạn hội thoại 
            if "question" not in st.session_state:
                st.session_state.question = ""
            if "bot_reply" not in st.session_state:
                st.session_state.bot_reply = None
            if "just_received_reply" not in st.session_state:
                st.session_state.just_received_reply = False
            if "conversation" not in st.session_state:
                st.session_state.conversation = []
            if "stop_reading_now" not in st.session_state:
                st.session_state.stop_reading_now = False
            if "is_recording" not in st.session_state:
                st.session_state.is_recording = False
            if "prev_is_recording" not in st.session_state:
                st.session_state.prev_is_recording = False
            if "reading_enabled" not in st.session_state:
                st.session_state.reading_enabled = True

            # Nếu là phiên mới (conversation trống) thì thêm lời chào
            if len(st.session_state.conversation) == 0:
                welcome_message = """✨ Xin chào bạn!
            Mình là CUSC Chatbot, trợ lý ảo của Trung tâm Công nghệ Phần mềm Đại học Cần Thơ. Mình ở đây để giúp giải đáp nhanh chóng các thắc mắc của bạn về thông tin & quy định của Trung tâm.
            Hãy đặt câu hỏi ngay, mình sẽ cố gắng đem đến câu trả lời rõ ràng, chính xác và hữu ích nhất cho bạn.
            """
                st.session_state.conversation.append({
                    "role": "bot",
                    "content": welcome_message,
                    "qa_id": None,      # không có qa_id
                    "rating": None,     # không cần đánh giá
                    "welcome": True     # flag để nhận diện đây là message chào
                })

            # Tự động lấy personal info nếu chưa có
            if not st.session_state.personal_title or not st.session_state.personal_role:
                try:
                    response = requests.post(
                        "http://localhost:8000/get_personal_info",
                        json={
                            "username": st.session_state.username,
                        }
                    )
                    if response.status_code == 200:
                        result = response.json()
                        st.session_state.personal_title = result.get("personal_title") or "Chưa thiết lập"
                        st.session_state.personal_role = result.get("personal_role") or "Chưa thiết lập"
                    else:
                        st.session_state.personal_title = "Chưa thiết lập"
                        st.session_state.personal_role = "Chưa thiết lập"
                except Exception as e:
                    st.session_state.personal_title = "Chưa thiết lập"
                    st.session_state.personal_role = "Chưa thiết lập"
                    st.error(f"Lỗi khi tải thông tin cá nhân hóa: {e}")

            def handle_audio_result():
                transcript = st.session_state.get("mic_component_output")
                if transcript:
                    st.session_state.pending_text_result = transcript
                    st.rerun()

            # Hiển thị mô hình 3D dính bên phải và chạy theo cuộn chuột
            st.markdown(f"""
                <style>
                    #fixed-avatar {{
                        position: fixed;
                        top: 85%;
                        right: 10px;
                        transform: translateY(-50%);
                        width: 120px;
                        height: 120px;
                        border: none;
                        background: transparent;
                        z-index: 9999;
                    }}
                </style>

                <iframe id="fixed-avatar"
                        src="https://cbot.cusc.vn/model/Avatar.html"
                        frameborder="0"
                        allowtransparency="true"
                        style="background: transparent;">
                </iframe>
            """, unsafe_allow_html=True)

            # Chỉ chạy đoạn JS khi có hành động cần gửi tới mô hình
            if st.session_state.bot_reply or st.session_state.stop_reading_now:
                unique_id = hash(str(st.session_state.bot_reply) + str(st.session_state.stop_reading_now))

                components.html(f"""
                    <!-- force_rerender_{unique_id} -->
                    <script>
                        const botReply = {json.dumps(st.session_state.get("bot_reply", ""))};
                        const shouldRead = {str(st.session_state.get("just_received_reply", False)).lower()};
                        const stopReadingNow = {str(st.session_state.get("stop_reading_now", False)).lower()};
                        const readingEnabled = {str(st.session_state.get("reading_enabled", True)).lower()};
                        const frame = window.parent.document.getElementById("fixed-avatar");

                        if (frame && frame.contentWindow) {{
                            if (stopReadingNow) {{
                                frame.contentWindow.postMessage({{
                                    type: "stop_reading"
                                }}, "https://cbot.cusc.vn/model");
                            }} else if (botReply && shouldRead && readingEnabled) {{
                                setTimeout(() => {{
                                    frame.contentWindow.postMessage({{
                                        type: "read_text",
                                        text: botReply
                                    }}, "https://cbot.cusc.vn/model");
                                }}, 300);
                            }}
                        }}
                    </script>
                """, height=0, width=0)

                # Reset flag
                st.session_state.just_received_reply = False
                st.session_state.stop_reading_now = False

            # Tiêu đề giao diện Chatbot
            st.markdown("<h1 style='color: #e4bc93;'><span style='color: #2c5088;'>CUSC</span> Chatbot</h1>", unsafe_allow_html=True)
            st.markdown("<h3 style='color: #2c5088;'>🔹Chatbot Giải Đáp Thông Tin & Quy Định Trung Tâm</h3>", unsafe_allow_html=True)

            # Lịch sử hội thoại thuộc phiên làm việc hiện tại
            for i, exchange in enumerate(st.session_state.conversation):
                if exchange['role'] == "user":
                    st.markdown(f"**👤 Bạn:** {exchange['content']}")
                else:
                    content_html = exchange['content'].replace('\n', '<br>')
                    st.markdown(
                        f"<p style='color: #2c5088;'><strong>👾 Chatbot:</strong> {content_html}</p>",
                        unsafe_allow_html=True
                    )

                    # Thêm khung đánh giá sao
                    qa_id = exchange.get('qa_id')
                    if not exchange.get("welcome") and qa_id is not None:
                        current_rating = exchange.get('rating', 0) or 0

                        cols = st.columns([1, 12, 12, 12, 12, 12, 227])
                        with cols[6]: 
                            st.write("🥰 Bạn hài lòng với phản hồi trên chứ ?")
                        for j in range(5):
                            if cols[j+1].button(f"⭐", key=f"star_{i}_{j}", help=f"Đánh giá {j+1} sao", use_container_width=True):
                                # Cập nhật rating
                                exchange['rating'] = j + 1

                                # Gửi rating lên backend (không cần hiện thông báo)
                                try:
                                    requests.post(
                                        "http://localhost:8000/rate_qa_log",
                                        json={"qa_id": qa_id, "rating": j + 1}
                                    )
                                except Exception as e:
                                    pass  # Im lặng luôn, không cần báo lỗi

                                # Tô lại sao ngay lập tứcs
                                current_rating = j + 1

                        # Render lại các sao bé sau khi đánh giá
                        star_display = "".join(
                            f"<span style='color:{'#FFD700' if k < current_rating else '#CCCCCC'}; font-size:20px;'>&#9733;</span>"
                            for k in range(5)
                        )
                        st.markdown(f"<div style='margin-top:-10px;'>{star_display}</div>", unsafe_allow_html=True)
                    elif not exchange.get("welcome"):
                        # chỉ khi KHÔNG phải welcome và cũng không có qa_id
                        st.warning("Không tìm thấy qa_id cho câu trả lời này. Không thể đánh giá.")

            # --- RESET INPUT NẾU CẦN ---
            if st.session_state.get("reset_question_flag", False):
                st.session_state["question"] = ""
                st.session_state["reset_question_flag"] = False

            # --- CHUẨN BỊ GIÁ TRỊ CHO TEXT_INPUT ---
            question_input_value = st.session_state.get("pending_text_result", st.session_state.get("question", ""))

            # Xoá pending_text_result nếu có (sau khi lấy ra)
            if "pending_text_result" in st.session_state:
                del st.session_state["pending_text_result"]

            # CSS để tăng chiều cao text_input
            st.markdown(
                """
                <style>
                div[data-baseweb="input"] {
                    min-height: 70px !important; /* Tăng chiều cao */
                }
                </style>
                """,
                unsafe_allow_html=True
            )

            # Form text input để nhập câu truy vấn, nút submit gửi câu truy vấn & nút ghi âm
            with st.form(key="chat_form", clear_on_submit=True):
                st.text_input(
                    "",
                    placeholder="🤗  Bạn muốn biết điều gì về CUSC ?",
                    key="question",
                    value=question_input_value
                )
                
                # Hàng dưới: toggle (trái) + nút submit và ghi âm (phải)
                col_left, col_submit, col_stop_reading = st.columns([64, 7, 9])
                
                with col_left:
                    st.toggle("Cung cấp thông tin qua truy vấn", value=False, key="submit_toggle")
                
                with col_submit:
                    submit_button = st.form_submit_button("⬆️")
                
                with col_stop_reading:
                    # Đổi icon tùy trạng thái
                    icon = "🔇" if not st.session_state.reading_enabled else "🔊"
                    toggle_reading_button = st.form_submit_button(icon)

                if toggle_reading_button:
                    st.session_state.reading_enabled = not st.session_state.reading_enabled
                    # Nếu tắt thì gửi lệnh stop luôn
                    if not st.session_state.reading_enabled:
                        st.session_state.stop_reading_now = True
                    st.rerun()

            with st.container():
                col1, col2 = st.columns([73, 13])  # mic nằm bên phải, dưới input
                with col2:
                    whisper_stt(
                        openai_api_key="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",
                        start_prompt="🎙️ Ghi âm",
                        stop_prompt="⏹️  Dừng ",
                        just_once=True,
                        use_container_width=False,
                        language="vi",
                        callback=handle_audio_result,
                        key="mic_component"
                    )

            # Bước 1: Xử lý nút submit gửi câu truy vấn
            if submit_button and st.session_state.question:
                raw_question = st.session_state.question

                # Thêm câu truy vấn vào lịch sử hội thoại ngay lập tức
                st.session_state.conversation.append({"role": "user", "content": raw_question})

                reformated_question = re.sub(r"cusc", "trung tâm", raw_question, flags=re.IGNORECASE)

                # ================================================================================

                # Tạo prefix cá nhân hóa nếu có thông tin
                personal_info_prefix = ""
                if st.session_state.get("personal_title") and st.session_state.personal_title != "Chưa thiết lập":
                    personal_info_prefix += f"(Danh xưng của tôi là \"{st.session_state.personal_title}\", "
                if st.session_state.get("personal_role") and st.session_state.personal_role != "Chưa thiết lập":
                    personal_info_prefix += f"vai trò của tôi là \"{st.session_state.personal_role}\"). "

                # Ghép câu truy vấn nếu có thông tin cá nhân hóa
                final_query = reformated_question if personal_info_prefix.strip() == "" else f"{reformated_question}. {personal_info_prefix.strip()}"

                # Nếu toggle được bật thì gửi lên endpoint add_unverified_query
                if st.session_state.submit_toggle:
                    try:
                        add_response = requests.post(
                            "http://localhost:8000/add_unverified_query",
                            json={"text": raw_question}
                        )
                        if add_response.status_code == 200:
                            st.info("Đã thêm câu hỏi vào danh sách xét duyệt.")
                        else:
                            st.error(f"Lỗi khi thêm câu hỏi vào DB: {add_response.text}")
                    except Exception as e:
                        st.error(f"Lỗi khi kết nối đến server: {e}")

                # Đặt flag và lưu câu hỏi để gọi API ở lần rerun tiếp theo
                st.session_state.pending_api_call = True
                st.session_state.pending_question = final_query

                # ✅ Reset input sau khi gửi
                st.session_state["reset_question_flag"] = True

                # Rerun để hiển thị câu hỏi ngay
                st.rerun()

            # Bước 2: Gọi API khi có flag pending_api_call
            if st.session_state.get("pending_api_call", False):
                question = st.session_state.get("pending_question", "")

                with st.spinner("👾 Suy nghĩ..."):
                    # Gọi API backend chatbot
                    response = requests.post(
                        "http://localhost:8000/chatbot",
                        json={"query": st.session_state.pending_question, "session_id": st.session_state.session_id}
                    )
                    if response.status_code == 200:
                        result = response.json()
                        bot_reply = result.get("response", "Không có phản hồi.")

                        # ======= Trích xuất usage và log chi phí =========
                        usage = result.get("usage")
                        model = result.get("model", "unknown")
                        print("➡️ usage: ", usage)

                        if usage:
                            response = requests.post(
                                "http://localhost:8000/log_openai_usage",
                                json={
                                    "username": st.session_state.username,
                                    "model": model,
                                    "endpoint": "chat/completions",
                                    "usage": usage,
                                    "audio_duration_sec": 0.0
                                }
                            )

                            if response.status_code != 200:
                                st.warning("⚠️ Ghi log chi phí thất bại!")
                                print("❗ Phản hồi từ backend:", response.text)

                        # ======= PHẦN MỚI: XỬ LÝ file_key & MÔ TẢ FILE ============
                        file_key_match = re.search(r"file\s*=\s*([0-9,\s]+)", bot_reply)
                        file_keys = []
                        if file_key_match:
                            key_str = file_key_match.group(1)
                            key_list = [int(k.strip()) for k in key_str.split(",") if k.strip().isdigit()]
                            file_keys = list(set(key_list))  # loại bỏ trùng

                        file_descriptions = []
                        for key in file_keys:
                            try:
                                file_resp = requests.post(
                                    "http://localhost:8000/getfiledescribe",
                                    json={"file_key": key}
                                )
                                if file_resp.status_code == 200:
                                    file_desc = file_resp.json().get("file_describe", f"Tài liệu {key}")
                                    file_descriptions.append(file_desc)
                            except Exception as e:
                                st.warning(f"Lỗi khi truy vấn mô tả file {key}: {e}")

                        # Loại bỏ dòng "file_key = ..." khỏi câu trả lời
                        bot_reply_cleaned = re.sub(r"\n*file\s*=\s*[0-9,\s]+", "", bot_reply).strip()

                        # Thêm phần mô tả tài liệu tham khảo
                        if file_descriptions:
                            source_sentence = "Thông tin trên được cung cấp từ tài liệu: " + ", ".join(file_descriptions) + "."
                            bot_reply_final = f"{bot_reply_cleaned}\n\n{source_sentence}"
                        else:
                            bot_reply_final = bot_reply_cleaned
                        # ==========================================================

                        st.session_state.bot_reply = bot_reply_final
                        st.session_state.just_received_reply = True
                        # Gọi API lưu log
                        try:
                            save_log_response = requests.post(
                                "http://localhost:8000/save_qa_log",
                                json={
                                    "user_query": question,
                                    "bot_reply": bot_reply_final,
                                    "username": st.session_state.username,
                                    "appeared_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                    "rating": None  # Chưa có rating
                                }
                            )
                            if save_log_response.status_code == 200:
                                qa_id = save_log_response.json().get('qa_id', None)
                            else:
                                qa_id = None
                                st.warning(f"Lưu log thất bại: {save_log_response.text}")

                            st.session_state.conversation.append({
                                "role": "bot",
                                "content": bot_reply_final,
                                "qa_id": qa_id,
                                "rating": None
                            })
                        except Exception as e:
                            st.warning(f"Lỗi khi lưu log: {e}")
                    else:
                        st.error(f"Lỗi từ server: {response.status_code}")

                # Xóa flag và câu hỏi pending, rerun để hiển thị câu trả lời
                st.session_state.pending_api_call = False
                st.session_state.pending_question = ""
                st.rerun()

        # Giao diện chức năng Bổ Sung Thông Tin & Quy Định
        elif menu_option == "Bổ Sung Thông Tin & Quy Định":
            # Tiêu đề giao diện Bổ Sung Thông Tin & Quy Định
            st.markdown("<h1 style='color: #2c5088;'>Bổ Sung <span style='color: #e4bc93;'>Thông Tin & Quy Định </span></h1>", unsafe_allow_html=True)

            # Form nhập thông tin, quy định mới hoặc URL ảnh chứa thông tin, quy định
            with st.form(key='add_rule_form', clear_on_submit=True):
                new_rule = st.text_input("", placeholder="Nhập quy định mới hoặc URL ảnh chứa quy định.")
                submit_button = st.form_submit_button(label="Gửi")

            # Xử lý nút submit thêm quy định
            if submit_button:
                if new_rule:
                    with st.spinner("Đang thêm thông tin..."):
                        if new_rule.startswith('http'):
                            # Gọi tới hàm process_rules_file để trích xuất thông tin & quy định nếu đối tượng là ảnh
                            extracted_text = process_rules_file(new_rule)

                            # Gọi tới save_info_adding để lưu log vào bảng info_adding
                            save_payload = {
                                "admin": st.session_state.username,
                                "info": extracted_text,
                                "added_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                            }
                            save_resp = requests.post("http://localhost:8000/save_info_adding", json=save_payload)

                            if save_resp.status_code != 200:
                                st.error(f"Lỗi khi lưu: {save_resp.text}")

                            restructured_text = requests.post("http://localhost:8000/text_extract", json={"text": extracted_text}).json().get("result")

                            addrules_payload = {
                                "file_key": 1,
                                "full_text": restructured_text
                            }

                            # Gọi tới /addrules để thêm các thông tin & quy định đã được trích xuất vào backend
                            response = requests.post("http://localhost:8000/addrules", json=addrules_payload)
                            if response.status_code == 200:
                                st.success("Các quy định mới từ hình ảnh đã được bổ sung.")
                            else:
                                st.error("Thêm thất bại!")   

                        # Gọi tới /addrules để thêm trực tiếp thông tin & quy định vào backend nếu đối tượng không phải ảnh 
                        else:
                            # Gọi tới save_info_adding để lưu log vào bảng info_adding
                            save_payload = {
                                "admin": st.session_state.username,
                                "info": new_rule,
                                "added_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                            }
                            save_resp = requests.post("http://localhost:8000/save_info_adding", json=save_payload)

                            if save_resp.status_code != 200:
                                st.error(f"Lỗi khi lưu: {save_resp.text}")

                            restructured_rule = requests.post("http://localhost:8000/text_extract", json={"text": new_rule}).json().get("result")

                            addrules_payload_2 = {
                                "file_key": 1,
                                "full_text": restructured_rule
                            }

                            response = requests.post("http://localhost:8000/addrules", json=addrules_payload_2)
                            if response.status_code == 200:
                                st.success("Thông tin hoặc quy định mới đã được bổ sung.")
                            else:
                                st.error("Thêm thất bại!")
                else:
                    st.warning("Hãy nhập quy định mới.")

            # Khởi tạo biến trạng thái để lưu trữ các thông tin & quy định được thêm vào từ file
            if 'rules_added_from_file' not in st.session_state:
                st.session_state.rules_added_from_file = False

            # Giao diện thêm thông tin & quy định bằng cách tải lên file
            st.markdown("### Tải Lên File Chứa Quy Định Mới:")
            uploaded_file = st.file_uploader("Chọn File", type=["txt", "docx", "pdf", "jpg", "jpeg", "png", "webp"])

            # Xử lý file và gửi tới backend để trích xuất, sau đó thêm vào DB
            if uploaded_file is not None and not st.session_state.rules_added_from_file:
                file_describe = st.text_input("Nhập mô tả cho file quy định:")

                # Hiển thị nút Submit để gửi file và mô tả
                if st.button("Upload"):
                    if not file_describe.strip():
                        st.error("Vui lòng nhập mô tả cho file.")
                    else:
                        with st.spinner("Đang thêm thông tin & quy định trong file..."):
                            # Gửi file trước để extract
                            files = {'file': (uploaded_file.name, uploaded_file, uploaded_file.type)}
                            try:
                                extract_response = requests.post("http://localhost:8000/file_extract", files=files)
                            except Exception as e:
                                st.error(f"Lỗi khi gửi file: {e}")
                                st.stop()

                            if extract_response.status_code == 200:
                                if not extract_response.text.strip():
                                    st.error("Nội dung trích xuất từ file rỗng, vui lòng kiểm tra lại file.")
                                else:

                                    # Lưu vào info_adding (trường file)
                                    save_payload = {
                                        "admin": st.session_state.username,
                                        "file": uploaded_file.name,
                                        "added_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                                    }
                                    save_resp = requests.post("http://localhost:8000/save_info_adding", json=save_payload)
                                    if save_resp.status_code != 200:
                                        st.error(f"Lỗi khi lưu log file: {save_resp.text}")

                                    # Gửi thông tin mô tả file để tạo file_key mới (addfile)
                                    addfile_payload = {
                                        "file_describe": file_describe,
                                        "file_name": uploaded_file.name
                                    }

                                    try:
                                        addfile_response = requests.post("http://localhost:8000/addfile", json=addfile_payload)
                                    except Exception as e:
                                        st.error(f"Lỗi khi gửi thông tin file: {e}")
                                        st.stop()

                                    if addfile_response.status_code == 200:
                                        file_key = addfile_response.json().get("file_key")
                                        if not file_key:
                                            st.error("Không nhận được file_key từ server.")
                                            st.stop()

                                        # Bước 2: Gửi tiếp nội dung file lên addrules
                                        addrules_payload = {
                                            "file_key": file_key,
                                            "full_text": extract_response.text
                                        }

                                        try:
                                            addrules_response = requests.post("http://localhost:8000/addrules", json=addrules_payload)
                                        except Exception as e:
                                            st.error(f"Lỗi khi gửi quy định: {e}")
                                            st.stop()

                                        if addrules_response.status_code == 200:
                                            st.session_state.rules_added_from_file = True
                                            st.rerun()
                                        else:
                                            st.error(f"Lỗi khi thêm quy định: {addrules_response.text}")
                                    else:
                                        st.error(f"Lỗi khi thêm file vào Files_Database: {addfile_response.text}")
                            else:
                                try:
                                    error_text = extract_response.json().get("detail") or extract_response.text
                                except:
                                    error_text = extract_response.text
                                st.error(f"❌ Lỗi khi trích xuất văn bản từ file: {error_text}")

            # Reset trạng thái sau khi thêm thông tin & quy định thành công
            if st.session_state.rules_added_from_file == True:
                st.session_state.pop('uploaded_file', None)
                st.success("Các thông tin & quy định mới từ file của bạn đã được bổ sung.")
                st.session_state.rules_added_from_file = False

        # Giao diện chức năng Danh Sách Thông Tin & Quy Định - User
        elif menu_option == "Danh Sách Thông Tin & Quy Định - User":
            st.markdown("<h1 style='color: #2c5088;'>Danh Sách <span style='color: #e4bc93;'>Thông Tin & Quy Định </span></h1>", unsafe_allow_html=True)

            # Gọi API backend để lấy danh sách file
            try:
                response = requests.get("http://localhost:8000/get_all_files")
                if response.status_code == 200:
                    file_list = response.json().get("files", [])
                else:
                    st.error("Lỗi khi lấy danh sách file từ server.")
                    file_list = []
            except Exception as e:
                st.error(f"Lỗi kết nối server: {e}")
                file_list = []

            # Duyệt qua từng file
            for file in file_list:
                file_key = file.get("file_key")
                file_describe = file.get("file_describe")
                file_name = file.get("file_name")

                with st.container():
                    # Tiêu đề khung file
                    if file_key == 1:
                        st.markdown("<div style='margin-top:20px;'></div>", unsafe_allow_html=True)
                        st.markdown(f"**{file_key}. Thông tin & quy định được thêm trực tiếp:** không có file.")
                    else:
                        display_file_name = file_name if file_name else "không có file."
                        st.markdown(f"**{file_key}. {file_describe}:** {display_file_name}")

                    # Toggle hiển thị quy định
                    toggle_key = f"show_rules_{file_key}"
                    toggle_value = st.toggle(
                        "Danh sách thông tin & quy định",
                        value=st.session_state.get(toggle_key, False),
                        key=f"toggle_{file_key}"
                    )

                    if toggle_value:
                        try:
                            response = requests.get(f"http://localhost:8000/get_rules_by_file/{file_key}")
                            if response.status_code == 200:
                                rules = response.json().get("rules", [])
                                if not rules:
                                    st.info("Không có quy định nào cho file này.")
                                else:
                                    for rule in rules:
                                        full_content = rule.get("full_content")
                                        cleaned_content = full_content.replace("```", "").replace("#", "\\#").replace("---", "")
                                        st.text(f"- {cleaned_content}")
                                        st.markdown("""
                                            <hr style='border: 0.5px solid #ccc; width: 100%; margin-top: 5px; margin-bottom: 5px;'>
                                            """, unsafe_allow_html=True)
                            else:
                                st.error("Lỗi khi lấy danh sách quy định từ server.")
                        except Exception as e:
                            st.error(f"Lỗi kết nối server: {e}")

                # Gạch ngang giữa các file
                st.markdown("""
                    <hr style='border: 1px solid gray; width: 100%; margin-top: 10px; margin-bottom: 20px;'>
                    """, unsafe_allow_html=True)

        # Giao diện chức năng Danh Sách Thông Tin & Quy Định - Administrator
        elif menu_option == "Danh Sách Thông Tin & Quy Định - Administrator":
            st.markdown("<h1 style='color: #2c5088;'>Danh Sách <span style='color: #e4bc93;'>Thông Tin & Quy Định </span></h1>", unsafe_allow_html=True)

            # Gọi API backend để lấy danh sách file
            try:
                response = requests.get("http://localhost:8000/get_all_files")
                if response.status_code == 200:
                    file_list = response.json().get("files", [])
                else:
                    st.error("Lỗi khi lấy danh sách file từ server.")
                    file_list = []
            except Exception as e:
                st.error(f"Lỗi kết nối server: {e}")
                file_list = []

            # Duyệt qua từng file
            for file in file_list:
                file_key = file.get("file_key")
                file_describe = file.get("file_describe")
                file_name = file.get("file_name")

                with st.container():
                    # Tạo 2 cột: cột 1 là tiêu đề, cột 2 là nút chỉnh sửa và xóa bên phải
                    col_title, col_buttons = st.columns([85, 15])

                    # Tiêu đề khung bên trái
                    with col_title:
                        if file_key == 1:
                            st.markdown("<div style='margin-top:20px;'></div>", unsafe_allow_html=True)
                            st.markdown(f"**{file_key}. Thông tin & quy định được thêm trực tiếp:** không có file.")
                        else:
                            display_file_name = file_name if file_name else "không có file."
                            st.markdown(f"**{file_key}. {file_describe}:** {display_file_name}")

                        # Toggle key cho trạng thái
                        toggle_key = f"show_rules_{file_key}"

                        toggle_value = st.toggle(
                            "Danh sách thông tin & quy định",
                            value=st.session_state.get(toggle_key, False),
                            key=f"toggle_{file_key}"
                        )

                        if toggle_value:
                            try:
                                response = requests.get(f"http://localhost:8000/get_rules_by_file/{file_key}")
                                if response.status_code == 200:
                                    rules = response.json().get("rules", [])
                                    if not rules:
                                        st.info("Không có quy định nào cho file này.")
                                    else:     
                                        if file_key == 1:
                                            # Chia cột cho từng quy định
                                            for rule in rules:
                                                full_content = rule.get("full_content")
                                                doc_id = rule.get("doc_id")

                                                col_left, col_right = st.columns([85, 15])
                                                with col_left:
                                                    cleaned_content = full_content.replace("```", "").replace("#", "\\#").replace("---", "\\-")
                                                    st.text(f"- {cleaned_content}")
                                                    st.markdown("""
                                                        <hr style='border: 0.5px solid #ccc; width: 100%; margin-top: 5px; margin-bottom: 5px;'>
                                                        """, unsafe_allow_html=True)
                                                with col_right:
                                                    delete_rule_key = f"delete_rule_{doc_id}"
                                                    confirm_delete_rule_key = f"confirm_delete_rule_{doc_id}"
                                                    if st.button("🗑️ Xóa", key=delete_rule_key):
                                                        st.session_state[confirm_delete_rule_key] = True

                                                # Hiển thị confirm **ngoài col_right** để không bị bó hẹp
                                                if st.session_state.get(confirm_delete_rule_key, False):
                                                    # Tạo anchor cho scroll
                                                    components.html(f"""
                                                        <div id="confirm-change-{doc_id}"></div>
                                                        <script>
                                                            const element = document.getElementById("confirm-change-{doc_id}");
                                                            if (element) {{
                                                                element.scrollIntoView({{behavior: "smooth", block: "center"}});
                                                            }}
                                                        </script>
                                                    """, height=0)

                                                    st.warning("⚠️ Bạn chắc chắn muốn xóa thông tin này?")
                                                    if st.button("Xác nhận", key=f"confirm_delete_btn_{doc_id}"):
                                                        st.session_state[confirm_delete_rule_key] = False
                                                        with st.spinner("Đang xóa thông tin..."):
                                                            try:
                                                                delete_response = requests.post(
                                                                    "http://localhost:8000/delete_single_rule",
                                                                    json={"doc_id": doc_id}
                                                                )
                                                                if delete_response.status_code == 200:
                                                                    st.success("Xóa thông tin thành công!")
                                                                    st.session_state[confirm_delete_rule_key] = False
                                                                    st.rerun()
                                                                else:
                                                                    st.error(f"Lỗi khi xóa thông tin: {delete_response.text}")
                                                            except Exception as e:
                                                                st.error(f"Lỗi kết nối server: {e}")
                                        else:
                                            # Trường hợp khác thì hiển thị bình thường
                                            for rule in rules:
                                                full_content = rule.get("full_content")
                                                cleaned_content = full_content.replace("```", "").replace("#", "\\#").replace("---", "")
                                                st.text(f"- {cleaned_content}")
                                                st.markdown("""
                                                    <hr style='border: 0.5px solid #ccc; width: 100%; margin-top: 5px; margin-bottom: 5px;'>
                                                    """, unsafe_allow_html=True)
                                else:
                                    st.error("Lỗi khi lấy danh sách quy định từ server.")
                            except Exception as e:
                                st.error(f"Lỗi kết nối server: {e}")
                    
                    # Xử lý change click
                    change_key = f"change_clicked_{file_key}"

                    # Check xem nút Đổi có được click hay chưa
                    if change_key not in st.session_state:
                        st.session_state[change_key] = False

                    # Xử lý delete click
                    delete_key = f"delete_clicked_{file_key}"

                    # Check xem nút Xóa có được click hay chưa
                    if delete_key not in st.session_state:
                        st.session_state[delete_key] = False

                    # Nút Chỉnh Sửa và Xóa bên phải với viền màu
                    if file_key != 1:
                        with col_buttons:
                            if st.button("🔄 Đổi", key=f"change_{file_key}"):
                                st.session_state[change_key] = True
                            if st.button("🗑️ Xóa", key=f"delete_{file_key}"):
                                st.session_state[delete_key] = True

                    # Hiển thị confirm đổi **ngoài col_buttons**
                        if st.session_state[change_key]:
                            # Tạo anchor cho scroll
                            components.html(f"""
                                <div id="confirm-change-file"></div>
                                <script>
                                    const element = document.getElementById("confirm-change-file");
                                    if (element) {{
                                        element.scrollIntoView({{behavior: "smooth", block: "center"}});
                                    }}
                                </script>
                            """, height=0)

                            uploaded_file = st.file_uploader("Chọn File", type=["txt", "docx", "pdf", "jpg", "jpeg", "png", "webp"], key=f"uploader_{file_key}")
                            if uploaded_file is not None:
                                st.warning(f"⚠️ Bạn chắc chắn muốn thay đổi toàn bộ thông tin & quy định với file mới ?")

                                if st.button("Xác Nhận", key=f"confirm_change_{file_key}"):
                                    st.session_state[change_key] = False
                                    with st.spinner("Đang đổi file thông tin & quy định mới..."):
                                        try:
                                            # 1. Xóa các quy định cũ (nếu có) bằng cách gọi delete_file_rules
                                            try:
                                                delete_response = requests.post(
                                                    "http://localhost:8000/delete_file_rules",
                                                    json={"file_key": file_key}
                                                )
                                                if delete_response.status_code == 200:
                                                    st.info("Đã xóa thành công các thông tin cũ (nếu có).")
                                                elif delete_response.status_code == 404:
                                                    st.info("Không tìm thấy dữ liệu cũ để xóa — tiếp tục thay thế file.")
                                                else:
                                                    st.warning(f"Lỗi khi xóa dữ liệu cũ: {delete_response.text}")
                                            except Exception as e:
                                                st.warning(f"Lỗi kết nối server khi xóa: {e}")

                                            # 2. Gửi file mới để extract
                                            files = {'file': (uploaded_file.name, uploaded_file, uploaded_file.type)}
                                            try:
                                                extract_response = requests.post("http://localhost:8000/file_extract", files=files)
                                            except Exception as e:
                                                st.error(f"Lỗi khi gửi file: {e}")
                                                st.stop()

                                            if extract_response.status_code == 200:
                                                if not extract_response.text.strip():
                                                    st.error("Nội dung trích xuất từ file rỗng, vui lòng kiểm tra lại file.")
                                                    st.stop()

                                                # Lưu vào info_adding (trường file)
                                                save_payload = {
                                                    "admin": st.session_state.username,
                                                    "file": uploaded_file.name,
                                                    "added_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                                                }
                                                save_resp = requests.post("http://localhost:8000/save_info_adding", json=save_payload)
                                                if save_resp.status_code != 200:
                                                    st.error(f"Lỗi khi lưu log file: {save_resp.text}")

                                                # 3. Gửi file_name mới vào file_key cũ trong MySQL trước
                                                addfilename_payload = {
                                                    "file_key": file_key,
                                                    "file_name": uploaded_file.name
                                                }
                                                try:
                                                    addfilename_response = requests.post("http://localhost:8000/addfilename", json=addfilename_payload)
                                                except Exception as e:
                                                    st.error(f"Lỗi khi cập nhật file_name: {e}")
                                                    st.stop()

                                                if addfilename_response.status_code == 200:

                                                    # 4. Gửi quy định mới với file_key cũ và full_text
                                                    addrules_payload = {
                                                        "file_key": file_key,
                                                        "full_text": extract_response.text
                                                    }
                                                    try:
                                                        addrules_response = requests.post("http://localhost:8000/addrules", json=addrules_payload)
                                                    except Exception as e:
                                                        st.error(f"Lỗi khi gửi thông tin: {e}")
                                                        st.stop()

                                                    if addrules_response.status_code == 200:
                                                        st.success("Đổi file và cập nhật thông tin thành công!")
                                                        st.session_state.rules_added_from_file = True
                                                        st.session_state[change_key] = False
                                                        st.rerun()
                                                    else:
                                                        st.error(f"Lỗi khi thêm thông tin: {addrules_response.text}")
                                                else:
                                                    st.error(f"Lỗi khi cập nhật file_name: {addfilename_response.text}")

                                            else:
                                                st.error(f"Lỗi khi trích xuất văn bản từ file: {extract_response.text}")
                                        except Exception as e:
                                            st.error(f"Lỗi không xác định khi xử lý đổi file: {e}")

                    # Hiển thị confirm xóa **ngoài col_buttons**
                        if st.session_state[delete_key]:
                            # Tạo anchor cho scroll
                            components.html(f"""
                                <div id="confirm-delete-{file_key}"></div>
                                <script>
                                    const element = document.getElementById("confirm-delete-{file_key}");
                                    if (element) {{
                                        element.scrollIntoView({{behavior: "smooth", block: "center"}});
                                    }}
                                </script>
                            """, height=0)
                            
                            # Hiển thị cảnh báo
                            st.warning(f"⚠️ Bạn chắc chắn muốn xóa toàn bộ thông tin & quy định trong file này?")

                            if st.button("Xác Nhận", key=f"confirm_delete_{file_key}"):
                                st.session_state[delete_key] = False
                                with st.spinner("Đang xóa file thông tin & quy định..."):
                                    try:
                                        delete_response = requests.post(
                                            "http://localhost:8000/delete_file_rules",
                                            json={"file_key": file_key}
                                        )
                                        if delete_response.status_code == 200:
                                            st.success("Xóa thành công toàn bộ thông tin trong file!")
                                            st.session_state[delete_key] = False
                                            st.rerun()
                                        elif delete_response.status_code == 404:
                                            st.error("File không tồn tại trong database.")
                                        else:
                                            st.error(f"Lỗi khi xóa thông tin: {delete_response.text}")
                                    except Exception as e:
                                        st.error(f"Lỗi kết nối server: {e}")

                    # Thêm gạch ngang giữa các khung file
                    st.markdown("""
                        <hr style='border: 1px solid gray; width: 100%; margin-top: 10px; margin-bottom: 20px;'>
                        """, unsafe_allow_html=True)

        # Giao diện chức năng Xét Duyệt Thông Tin & Quy Định
        elif menu_option == "Xét Duyệt Thông Tin & Quy Định":
            st.markdown("<h1 style='color: #2c5088;'>Xét Duyệt <span style='color: #e4bc93;'>Thông Tin & Quy Định </span></h1>", unsafe_allow_html=True)
            st.markdown("<h3 style='color: #2c5088;'>🔹Thông tin & Quy định cần xét duyệt:</h3>", unsafe_allow_html=True)

            # Gọi API backend để lấy danh sách các thông tin chưa được duyệt từ bảng unverified_query
            try:
                response = requests.get("http://localhost:8000/get_unverified_queries")
                if response.status_code == 200:
                    unverified_queries = response.json().get("queries", [])
                else:
                    st.error("Lỗi khi lấy danh sách thông tin chưa được duyệt từ server.")
                    unverified_queries = []
            except Exception as e:
                st.error(f"Lỗi kết nối server: {e}")
                unverified_queries = []

            if not unverified_queries:
                st.info("Hiện không có thông tin nào chờ xét duyệt.")
            else:
                for query in unverified_queries:
                    query_key = query.get("query_key")
                    query_content = query.get("query_content")

                    with st.container():
                        st.markdown(query_content)

                        col1, col2 = st.columns([10, 10])
                        
                        with col1:
                            # Nút Duyệt để mở form
                            if st.button("✅ Duyệt", key=f"approve_{query_key}"):
                                st.session_state[f"show_form_{query_key}"] = True

                            # Hiển thị form nếu nút Duyệt đã được nhấn
                            if st.session_state.get(f"show_form_{query_key}", False):
                                with st.form(key=f"approve_form_{query_key}"):
                                    approved_text = st.text_area(
                                        "Bạn có thể chỉnh sửa trước khi xét duyệt:",
                                        value=query_content,
                                        key=f"text_area_{query_key}"
                                    )
                                    confirm_button = st.form_submit_button(label="Xác Nhận")

                                    if confirm_button:
                                        with st.spinner("Đang thêm thông tin..."):
                                            try:
                                                # Gọi endpoint text_extract
                                                extract_response = requests.post(
                                                    "http://localhost:8000/text_extract",
                                                    json={"text": approved_text}
                                                )
                                                if extract_response.status_code == 200:
                                                    restructured_text = extract_response.json().get("result")
                                                    
                                                    addrules_payload_3 = {
                                                        "file_key": 1,
                                                        "full_text": restructured_text
                                                    }

                                                    # Gọi endpoint addrules_directly
                                                    addrules_response = requests.post(
                                                        "http://localhost:8000/addrules",
                                                        json=addrules_payload_3
                                                    )
                                                    if addrules_response.status_code == 200:
                                                        # Xoá khỏi unverified_query
                                                        delete_response = requests.delete(
                                                            "http://localhost:8000/delete_unverified_query",
                                                            json={"number": query_key}
                                                        )
                                                        if delete_response.status_code == 200:
                                                            st.success("Thông tin đã được duyệt và thêm vào DB thành công!")
                                                            # Reset state để ẩn form
                                                            st.session_state[f"show_form_{query_key}"] = False
                                                            st.rerun()
                                                        else:
                                                            st.error(f"Lỗi khi xoá thông tin đã duyệt: {delete_response.text}")
                                                    else:
                                                        st.error(f"Lỗi khi thêm thông tin vào DB: {addrules_response.text}")
                                                else:
                                                    st.error(f"Lỗi khi tái cấu trúc văn bản: {extract_response.text}")
                                            except Exception as e:
                                                st.error(f"Lỗi kết nối server: {e}")

                        with col2:
                            with st.spinner("Đang xóa thông tin..."):
                                if st.button("🗑️ Xóa", key=f"delete_{query_key}"):
                                    try:
                                        delete_response = requests.delete(
                                            "http://localhost:8000/delete_unverified_query",
                                            json={"number": query_key}
                                        )
                                        if delete_response.status_code == 200:
                                            st.success("Thông tin đã được xóa!")
                                            st.rerun()
                                        else:
                                            st.error(f"Lỗi khi xóa thông tin: {delete_response.text}")
                                    except Exception as e:
                                        st.error(f"Lỗi kết nối server: {e}")

        # Giao diện chức năng Quản Lý Sử Dụng Chatbot
        elif menu_option == "Quản Lý Sử Dụng Chatbot":
            st.markdown("<h1 style='color: #2c5088;'>Quản Lý Sử Dụng ChatBot</h1>", unsafe_allow_html=True)

            # Chọn năm, tháng, ngày
            selected_year = st.selectbox("Chọn năm", [2025])
            selected_month = st.selectbox("Chọn tháng", list(range(1, 13)), format_func=lambda x: f"Tháng {x}")
            num_days = calendar.monthrange(selected_year, selected_month)[1]
            day_options = ["Tất cả"] + list(range(1, num_days + 1))
            selected_day = st.selectbox("Chọn ngày", day_options)

            if selected_day != "Tất cả":
                selected_date = datetime.datetime(selected_year, selected_month, selected_day)
                selected_date_str = selected_date.strftime("%Y-%m-%d")
            else:
                selected_date_str = None

            if st.button("Xem"):
                with st.spinner("Đang tải dữ liệu..."):
                    try:
                        if selected_day == "Tất cả":
                            response = requests.get(
                                "http://localhost:8000/get_qa_logs_by_month",
                                params={"year": selected_year, "month": selected_month},
                                timeout=10
                            )
                        else:
                            response = requests.get(
                                "http://localhost:8000/get_qa_logs_by_day",
                                params={"date": selected_date_str},
                                timeout=10
                            )

                        if response.status_code == 200:
                            qa_data = response.json()
                            if qa_data and qa_data.get("qa_logs"):
                                records = []
                                for row in qa_data["qa_logs"]:
                                    records.append({
                                        "Thời gian": row.get("appeared_at", "N/A"),
                                        "Truy vấn": row.get("user_query", "N/A"),
                                        "Phản hồi": row.get("bot_reply", "N/A"),
                                        "Đánh giá": row.get("rating", "Chưa đánh giá"),
                                        "Trạng thái": "✅" if row.get("reply_status", 0) else "❌",
                                        "User": row.get("username", "N/A")
                                    })

                                st.write(f"🔎 Tổng lượt truy vấn Chatbot: {len(records)}")
                                st.dataframe(records)

                            else:
                                st.info("Không có lượt sử dụng Chatbot nào.")
                        else:
                            st.error("Lỗi khi truy xuất dữ liệu từ backend.")
                    except Exception as e:
                        st.error(f"Lỗi kết nối backend: {str(e)}")

        # Giao diện chức năng Quản Lý Chi Phí OpenAI API
        elif menu_option == "Quản Lý Chi Phí OpenAI API":
            st.markdown("<h1 style='color: #2c5088;'>Quản Lý Chi Phí OpenAI API</h1>", unsafe_allow_html=True)

            # Chọn năm, tháng, ngày
            selected_year = st.selectbox("Chọn năm", [2025])
            selected_month = st.selectbox("Chọn tháng", list(range(1, 13)), format_func=lambda x: f"Tháng {x}")
            num_days = calendar.monthrange(selected_year, selected_month)[1]
            day_options = ["Tất cả"] + list(range(1, num_days + 1))
            selected_day = st.selectbox("Chọn ngày", day_options)

            if selected_day != "Tất cả":
                selected_date = datetime.datetime(selected_year, selected_month, selected_day)
                selected_date_str = selected_date.strftime("%Y-%m-%d")
            else:
                selected_date_str = None

            if st.button("Xem"):
                with st.spinner("Đang tải dữ liệu..."):
                    try:
                        if selected_day == "Tất cả":
                            response = requests.get(
                                "http://localhost:8000/get_openai_usage_by_month",
                                params={"year": selected_year, "month": selected_month},
                                timeout=10
                            )
                        else:
                            response = requests.get(
                                "http://localhost:8000/get_openai_usage_by_day",
                                params={"date": selected_date_str},
                                timeout=10
                            )

                        if response.status_code == 200:
                            usage_data = response.json()
                            if usage_data:
                                records = []
                                total_cost = 0.0
                                for row in usage_data.get("usage", []):
                                    cost = row.get("cost_usd", 0)
                                    total_cost += cost
                                    records.append({
                                        "Thời gian": row.get("called_at", "N/A"),
                                        "Model": row.get("model", "N/A"),
                                        "Endpoint": row.get("endpoint", "N/A"),
                                        "Tổng tokens": row.get("total_tokens", 0),
                                        "Chi phí ($)": round(row.get("cost_usd", 0), 6),
                                        "User": row.get("username", "N/A")
                                    })

                                st.write(f"🔎 Tổng lượt gọi tới API: {len(records)}")
                                st.dataframe(records)

                                if selected_day == "Tất cả":
                                    st.markdown(
                                        f"**Tổng chi phí tháng {selected_month}/{selected_year}: ${round(total_cost, 6)}**"
                                    )
                                else:
                                    st.markdown(
                                        f"**Tổng chi phí ngày {selected_day}/{selected_month}/{selected_year}: ${round(total_cost, 6)}**"
                                    )
                            else:
                                st.info("Không có lượt gọi tới API nào.")
                        else:
                            st.error("Lỗi khi truy xuất dữ liệu từ backend.")
                    except Exception as e:
                        st.error(f"Lỗi kết nối backend: {str(e)}")

        # Giao diện chức năng Quản Lý Info Adding
        elif menu_option == "Quản Lý Thao Tác Bổ Sung Thông Tin & Quy Định":
            st.markdown("<h1 style='color: #2c5088;'>Quản Lý Thao Tác Bổ Sung Thông Tin & Quy Định</h1>", unsafe_allow_html=True)

            # Chọn năm, tháng, ngày
            selected_year = st.selectbox("Chọn năm", [2025])
            selected_month = st.selectbox("Chọn tháng", list(range(1, 13)), format_func=lambda x: f"Tháng {x}")
            num_days = calendar.monthrange(selected_year, selected_month)[1]
            day_options = ["Tất cả"] + list(range(1, num_days + 1))
            selected_day = st.selectbox("Chọn ngày", day_options)

            if selected_day != "Tất cả":
                selected_date = datetime.datetime(selected_year, selected_month, selected_day)
                selected_date_str = selected_date.strftime("%Y-%m-%d")
            else:
                selected_date_str = None

            if st.button("Xem"):
                with st.spinner("Đang tải dữ liệu..."):
                    try:
                        if selected_day == "Tất cả":
                            response = requests.get(
                                "http://localhost:8000/get_info_adding_by_month",
                                params={"year": selected_year, "month": selected_month},
                                timeout=10
                            )
                        else:
                            response = requests.get(
                                "http://localhost:8000/get_info_adding_by_day",
                                params={"date": selected_date_str},
                                timeout=10
                            )

                        if response.status_code == 200:
                            data = response.json()
                            records = data.get("data", [])

                            if records:
                                formatted_records = []
                                for row in records:
                                    formatted_records.append({
                                        "Thời gian": row.get("added_at", "N/A"),
                                        "Thông tin": row.get("info", "N/A"),
                                        "Tên file": row.get("file", "N/A"),
                                        "Admin": row.get("admin", "N/A")
                                    })

                                st.write(f"🔎 Tổng số thao tác bổ sung thông tin & quy định: {len(formatted_records)}")
                                st.dataframe(formatted_records)
                            else:
                                st.info("Không có dữ liệu trong khoảng thời gian đã chọn.")
                        else:
                            st.error("Lỗi khi truy xuất dữ liệu từ backend.")
                    except Exception as e:
                        st.error(f"Lỗi kết nối backend: {str(e)}")

        # Giao diện chức năng Hướng Dẫn Sử Dụng - User
        elif menu_option == "Hướng Dẫn Sử Dụng - User":
            st.markdown("<h1 style='color: #2c5088;'>❓Hướng Dẫn Sử Dụng</h1>", unsafe_allow_html=True)

            st.markdown(
                """
                ### 🔹 Chatbot  
                - Nhập câu hỏi vào khung soạn thảo → ấn **Enter** hoặc nút ⬆️ để gửi câu hỏi.  
                - Có thể **ghi âm câu hỏi bằng giọng nói** bằng cách ấn nút 🎙️ → ghi âm xong ấn nút ⏹️ → hệ thống tự chuyển thành văn bản và in lên khung soạn thảo.  
                - Câu trả lời luôn kèm **nguồn trích dẫn + cá nhân hóa cách xưng hô**.  
                - Có thể **đánh giá từ 1 tới 5 ⭐** để phản hồi chất lượng câu trả lời.  
                - Mô hình **Trợ lý 3D** đọc to câu trả lời (bật/tắt bằng nút 🔊 và 🔇).  

                ### 🔹 Danh Sách Thông Tin & Quy Định  
                - Xem toàn bộ các tài liệu, thông tin & quy định được lưu trong hệ thống, cũng là tập hợp dữ liệu mà Chatbot dùng để trả lời câu hỏi của bạn.  

                ### 🔹 Thông Tin Tài Khoản  
                - Xem **tên đăng nhập, quyền hạn**.  
                - **Cá Nhân Hóa**: nhập *Danh xưng + Vai trò* → **Lưu** → Chatbot sẽ xưng hô dựa trên thiết lập của bạn.  
                """,
                unsafe_allow_html=True
            )

            # Tạo khoảng trắng trước nút tải về
            st.markdown("<br>", unsafe_allow_html=True)

            # Nút tải về file PDF hướng dẫn chi tiết
            with open("HuongDanSuDung_CUSCChatbot_2025.pdf", "rb") as pdf_file:
                st.download_button(
                    label="📥 Tải về file Hướng dẫn sử dụng chi tiết",
                    data=pdf_file,
                    file_name="HuongDanSuDung_CUSCChatbot_2025.pdf",
                    mime="application/pdf"
                )

        # Giao diện chức năng Hướng Dẫn Sử Dụng - Amdinistrator
        elif menu_option == "Hướng Dẫn Sử Dụng - Administrator":
            st.markdown("<h1 style='color: #2c5088;'>❓Hướng Dẫn Sử Dụng</h1>", unsafe_allow_html=True)

            st.markdown(
                """
                ### 🔹 Chatbot  
                - Nhập câu hỏi vào khung soạn thảo → ấn **Enter** hoặc nút ⬆️ để gửi câu hỏi.  
                - Có thể **ghi âm câu hỏi bằng giọng nói** bằng cách ấn nút 🎙️ → ghi âm xong ấn nút ⏹️ → hệ thống tự chuyển thành văn bản và in lên khung soạn thảo.  
                - Câu trả lời luôn kèm **nguồn trích dẫn + cá nhân hóa cách xưng hô**.  
                - Có thể **đánh giá từ 1 tới 5 ⭐** để phản hồi chất lượng câu trả lời.  
                - Mô hình **Trợ lý 3D** đọc to câu trả lời (bật/tắt bằng nút 🔊 và 🔇).  

                ### 🔹 Bổ Sung Thông Tin & Quy Định  
                - Thêm mới thông tin & quy định bằng cách nhập trực tiếp, dán link ảnh hoặc tải file tài liệu.  
                - Khi tải file cần nhập mô tả → nhấn **Upload** → hệ thống cập nhật dữ liệu.  

                ### 🔹 Danh Sách Thông Tin & Quy Định
                - Xem toàn bộ các tài liệu, thông tin & quy định được lưu trong hệ thống, cũng là tập hợp dữ liệu mà Chatbot dùng để trả lời câu hỏi của bạn. 
                - Có thể **xóa thông tin/file** hoặc **đổi file bằng phiên bản mới** để cập nhật dữ liệu.  

                ### 🔹 Xét Duyệt Thông Tin & Quy Định  
                - Kiểm tra danh sách thông tin do người dùng cung cấp.  
                - Nếu thông tin chính xác & chưa có trong cơ sở dữ liệu → nhấn **Duyệt** để thêm vào hệ thống.  
                - Nếu thông tin sai hoặc trùng lặp → nhấn **Xóa** để loại bỏ.  

                ### 🔹 Quản Lý Sử Dụng Chatbot  
                - Thống kê lịch sử toàn bộ cặp **câu hỏi – trả lời** của người dùng.  
                - Có thể lọc theo ngày/tháng/năm.  
                - Hiển thị kèm thời gian, đánh giá ⭐, trạng thái câu trả lời và tài khoản thực hiện thao tác.

                ### 🔹 Quản Lý Chi Phí OpenAI API  
                - Thống kê lịch sử toàn bộ lượt gọi tới OpenAI API.
                - Có thể lọc theo ngày/tháng/năm. 
                - Hiển thị kèm thời gian, model, endpoint, số tokens, chi phí💲 và tài khoản thực hiện thao tác
                - Có hiển thị thông số tổng chi phí.

                ### 🔹 Quản Lý Thao Tác Bổ Sung Thông Tin & Quy Định
                - Thống kê lịch sử toàn bộ thao tác bổ sung thông tin & quy định của các quản trị viên.  
                - Có thể lọc theo ngày/tháng/năm.  
                - Hiển thị kèm thời gian, nội dung, tên file và tài khoản quản trị viên thực hiện thao tác.

                ### 🔹 Thông Tin Tài Khoản  
                - Xem **tên đăng nhập, quyền hạn**.  
                - **Cá Nhân Hóa**: nhập *Danh xưng + Vai trò* → **Lưu** → Chatbot sẽ xưng hô dựa trên thiết lập của bạn.  
                """,
                unsafe_allow_html=True
            )

            # Tạo khoảng trắng trước nút tải về
            st.markdown("<br>", unsafe_allow_html=True)

            # Nút tải về file PDF hướng dẫn chi tiết
            with open("HuongDanSuDung_CUSCChatbot_2025.pdf", "rb") as pdf_file:
                st.download_button(
                    label="📥 Tải về file Hướng dẫn sử dụng chi tiết",
                    data=pdf_file,
                    file_name="HuongDanSuDung_CUSCChatbot_2025.pdf",
                    mime="application/pdf"
                )

        # Dừng giọng đọc khi rời khỏi giao diện Chatbot
        if menu_option != "Chatbot":
            st.session_state.just_received_reply = False
            components.html("""
                <iframe id="avatar-frame" src="https://cbot.cusc.vn/model/Avatar.html" width="0" height="0" style="border:none;"></iframe>
                <script>h
                    const frame = document.getElementById("avatar-frame");
                    if (frame && frame.contentWindow) {
                        frame.contentWindow.postMessage({ type: "stop" }, "https://cbot.cusc.vn/model");
                    }
                </script>
            """, height=0)

# Khởi chạy hàm thực thi
if __name__ == "__main__":
    main()