@echo off
set ROOT=%~dp0
start "gRPC 50051" cmd /k "cd /d %ROOT%telemetry-grpc && venv\Scripts\activate && python server.py"
start "SOAP 8001" cmd /k "cd /d %ROOT%insurance-soap && venv\Scripts\activate && python -m uvicorn server:app --port 8001"
start "REST 8002" cmd /k "cd /d %ROOT%portal-rest && venv\Scripts\activate && python -m uvicorn server:app --port 8002"
start "GraphQL 8003" cmd /k "cd /d %ROOT%dashboard-graphql && node index.js"
timeout /t 8 /nobreak >nul
start "Orchestrateur 8005" cmd /k "cd /d %ROOT%orchestrator && venv\Scripts\activate && python -m uvicorn server:app --port 8005"
echo Services lances.