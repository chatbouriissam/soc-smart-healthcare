@echo off
for %%P in (50051 8001 8002 8003 8005 9000 3000) do (
  for /f "tokens=5" %%I in ('netstat -ano ^| findstr ":%%P " ^| findstr "LISTENING"') do (
    taskkill /PID %%I /F >nul 2>&1
  )
)
echo Services arretes.
