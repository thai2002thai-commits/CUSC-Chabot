#!/bin/bash

SESSION="chatbot_services"
PROJECT_DIR="$HOME/myproject/CUSC_ChatBot_HDCD"

echo "=== 🚀 Khởi chạy CUSC ChatBot bằng tmux ==="

# Kiểm tra nếu session đã tồn tại
if tmux has-session -t $SESSION 2>/dev/null; then
    echo "⚠️ Session '$SESSION' đã tồn tại. Dừng session cũ..."
    tmux kill-session -t $SESSION
fi

# Tạo session mới
tmux new-session -d -s $SESSION -c "$PROJECT_DIR"

# Pane 0: http-server (port 3001)
tmux send-keys -t $SESSION:0 "source venv/bin/activate && http-server ./ -p 3001 --host 0.0.0.0" C-m

# Pane 1: FastAPI backend (port 8000)
tmux split-window -v -t $SESSION:0 -c "$PROJECT_DIR"
tmux send-keys -t $SESSION:0.1 "source venv/bin/activate && uvicorn ChatBotFastAPI:app --host 0.0.0.0 --port 8000" C-m

# Pane 2: ChatBotMini (port 8502)
tmux split-window -h -t $SESSION:0.1 -c "$PROJECT_DIR"
tmux send-keys -t $SESSION:0.2 "source venv/bin/activate && streamlit run ChatBotMini.py --server.port 8502 --server.address 0.0.0.0" C-m

# Pane 3: ChatBotFull (port 8501)
tmux split-window -v -t $SESSION:0.2 -c "$PROJECT_DIR"
tmux send-keys -t $SESSION:0.3 "source venv/bin/activate && streamlit run ChatBotFull.py --server.address 0.0.0.0" C-m

echo "✅ Tất cả services đã khởi chạy trong tmux session '$SESSION'."
echo "👉 Dùng lệnh sau để vào xem: tmux attach -t $SESSION"
