# ChatBotMini.py
import re
import json
import streamlit as st
import requests
import uuid
import datetime
from streamlit.components.v1 import html
from whisper_stt import whisper_stt
import streamlit.components.v1 as components

# Tự động đăng nhập user 0
USER_0 = {
    "username": "nhviet",
    "role": "user"
}

def main():
    st.set_page_config(page_title="Mini Chatbot", layout="centered", initial_sidebar_state="collapsed")

    st.markdown("""
        <style>
            header, footer {
                display: none !important;
            }
            .block-container {
                padding-top: 0rem;
                margin-top: -20px;
            }
        </style>
    """, unsafe_allow_html=True)

    # Đăng nhập user_0 mặc định
    st.session_state.username = USER_0["username"]
    st.session_state.role = USER_0["role"]

    # Khởi tạo các biến trạng thái để lưu trữ câu truy vấn của người dùng, câu trả lời của Chatbot, trạng thái của câu trả lời và toàn bộ đoạn hội thoại
    if "session_id" not in st.session_state:
        st.session_state.session_id = str(uuid.uuid4())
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
                width: 100px;
                height: 100px;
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
                const frame = window.parent.document.getElementById("fixed-avatar");

                if (frame && frame.contentWindow) {{
                    if (stopReadingNow) {{
                        frame.contentWindow.postMessage({{
                            type: "stop_reading"
                        }}, "https://cbot.cusc.vn/model");
                    }} else if (botReply && shouldRead) {{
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
    st.markdown("<h1 style='color: #e4bc93; margin-top: 20px;'><span style='color: #2c5088;'>CUSC</span> Chatbot</h1>", unsafe_allow_html=True)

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

    # --- RESET INPUT NẾU CẦN ---
    if st.session_state.get("reset_question_flag", False):
        st.session_state["question"] = ""
        st.session_state["reset_question_flag"] = False

    # --- CHUẨN BỊ GIÁ TRỊ CHO TEXT_INPUT ---
    question_input_value = st.session_state.get("pending_text_result", st.session_state.get("question", ""))

    # Xoá pending_text_result nếu có (sau khi lấy ra)
    if "pending_text_result" in st.session_state:
        del st.session_state["pending_text_result"]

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
        
        with col_submit:
            submit_button = st.form_submit_button("⬆️")

    with st.container():
        col1, col2 = st.columns([70, 16])  # mic nằm bên phải, dưới input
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

        reformated_question = re.sub(r"cusc", "trung tâm", raw_question, flags=re.IGNORECASE)

        # Thêm câu truy vấn vào lịch sử hội thoại ngay lập tức
        st.session_state.conversation.append({"role": "user", "content": raw_question})

        # Đặt flag và lưu câu hỏi để gọi API ở lần rerun tiếp theo
        st.session_state.pending_api_call = True
        st.session_state.pending_question = reformated_question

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
                            "username": "GUEST",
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

if __name__ == "__main__":
    main()
