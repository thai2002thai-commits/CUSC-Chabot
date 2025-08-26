@echo off
echo Running Avatar (http-server)...
start cmd /k "http-server ./ -p 3001"

echo Running ChatBotFastAPI...
start cmd /k "uvicorn ChatBotFastAPI:app --reload"

:: Wait until backend is ready (on port 8000)
:wait_loop
echo Checking if backend is ready...
curl http://localhost:8000/docs >nul 2>&1
if errorlevel 1 (
    timeout /t 1 >nul
    goto wait_loop
)

echo Backend is ready!

:: Now launch frontends
echo Running ChatBotMini...
start cmd /k "streamlit run ChatBotMini.py --server.port 8502"

echo Running ChatBotFull...
start cmd /k "streamlit run ChatBotFull.py"

echo DONE!
pause
