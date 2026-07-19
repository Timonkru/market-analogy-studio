@echo off
rem Market Analogy Studio - development start (double-click)
rem Starts backend (FastAPI :8020) and frontend (Vite :5173), then opens the browser.
title Market Analogy Studio

start "Studio API :8020" cmd /k "cd /d %~dp0backend && python -m uvicorn main:app --host 127.0.0.1 --port 8020"
start "Studio UI :5173" cmd /k "cd /d %~dp0frontend && npm run dev"

timeout /t 5 >nul
start http://localhost:5173
