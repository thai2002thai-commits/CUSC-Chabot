# whisper_stt.py

from streamlit_mic_recorder import mic_recorder
import streamlit as st
import io
from openai import OpenAI
import os

# SVG icon micro giống ChatGPT
MIC_ICON = """
<svg xmlns="http://www.w3.org/2000/svg" height="20" width="20" fill="currentColor" viewBox="0 0 24 24">
  <path d="M12 14q-1.25 0-2.125-.875T9 11V5q0-1.25.875-2.125T12 2q1.25 0 2.125.875T15 5v6q0 1.25-.875 2.125T12 14Zm-1 7v-3.1q-2.05-.35-3.525-1.825T5.65 12H7.7q.325 1.45 1.475 2.375Q10.325 15.3 12 15.3q1.675 0 2.825-1.025Q16 13.25 16.35 12h2.05q-.35 2.25-1.825 3.725Q15.1 17.2 13 17.45V20.5h-2Z"/>
</svg>
"""

# SVG icon stop
STOP_ICON = """
<svg xmlns="http://www.w3.org/2000/svg" height="20" width="20" fill="currentColor" viewBox="0 0 24 24">
  <rect x="6" y="6" width="12" height="12" rx="2"/>
</svg>
"""

def whisper_stt(
    openai_api_key=None,
    start_prompt=None,
    stop_prompt=None,
    just_once=False,
    use_container_width=False,
    language=None,
    callback=None,
    args=(),
    kwargs=None,
    key=None
):
    # Gán icon mặc định nếu không truyền
    if start_prompt is None:
        start_prompt = f'<div style="background:white;border:1px solid #ccc;border-radius:50%;padding:8px;display:inline-flex;align-items:center;justify-content:center;">{MIC_ICON}</div>'
    if stop_prompt is None:
        stop_prompt = f'<div style="background:white;border:1px solid #ccc;border-radius:50%;padding:8px;display:inline-flex;align-items:center;justify-content:center;">{STOP_ICON}</div>'

    # Khởi tạo OpenAI client
    if 'openai_client' not in st.session_state:
        st.session_state.openai_client = OpenAI(api_key=openai_api_key or os.getenv('OPENAI_API_KEY'))

    # Biến lưu transcript cuối cùng
    if '_last_speech_to_text_transcript_id' not in st.session_state:
        st.session_state._last_speech_to_text_transcript_id = 0
    if '_last_speech_to_text_transcript' not in st.session_state:
        st.session_state._last_speech_to_text_transcript = None
    if key and key + '_output' not in st.session_state:
        st.session_state[key + '_output'] = None

    # Ghi âm
    audio = mic_recorder(
        start_prompt=start_prompt,
        stop_prompt=stop_prompt,
        just_once=just_once,
        use_container_width=use_container_width,
        format="webm",
        key=key
    )

    new_output = False
    if audio is None:
        output = None
    else:
        audio_id = audio['id']
        new_output = (audio_id > st.session_state._last_speech_to_text_transcript_id)
        if new_output:
            output = None
            st.session_state._last_speech_to_text_transcript_id = audio_id
            audio_bio = io.BytesIO(audio['bytes'])
            audio_bio.name = 'audio.webm'

            success = False
            err = 0
            while not success and err < 3:  # Thử lại tối đa 3 lần nếu OpenAI lỗi
                try:
                    transcript = st.session_state.openai_client.audio.transcriptions.create(
                        model="whisper-1",
                        file=audio_bio,
                        language=language
                    )
                except Exception as e:
                    print(str(e))
                    err += 1
                else:
                    success = True
                    output = transcript.text
                    st.session_state._last_speech_to_text_transcript = output
        elif not just_once:
            output = st.session_state._last_speech_to_text_transcript
        else:
            output = None

    if key:
        st.session_state[key + '_output'] = output
    if new_output and callback:
        callback(*args, **(kwargs or {}))

    return output
