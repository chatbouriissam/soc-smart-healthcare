@echo off
set ROOT=%~dp0

start "gRPC 50051" cmd /k "cd /d %ROOT%telemetry-grpc && venv\Scripts\activate && python server.py"
timeout /t 2 /nobreak >nul

start "SOAP 8001" cmd /k "cd /d %ROOT%insurance-soap && venv\Scripts\activate && python -m uvicorn server:app --port 8001"
start "REST 8002" cmd /k "cd /d %ROOT%portal-rest && venv\Scripts\activate && python -m uvicorn server:app --port 8002"
start "GraphQL 8003" cmd /k "cd /d %ROOT%dashboard-graphql && node index.js"
timeout /t 3 /nobreak >nul

start "Orchestrateur 8005" cmd /k "cd /d %ROOT%orchestrator && venv\Scripts\activate && python -m uvicorn server:app --port 8005"
timeout /t 2 /nobreak >nul
start "Gateway 9000" cmd /k "cd /d %ROOT%gateway && venv\Scripts\activate && python -m uvicorn server:app --port 9000"
start "Web 3000" cmd /k "cd /d %ROOT%web-client && python -m http.server 3000 --bind 127.0.0.1"