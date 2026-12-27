# ONE HEALTHCARE OS Setup and Testing Guide

## 1. Requirements
- Windows 10 or 11
- Python 3.11+
- Docker Desktop
- Flutter stable at `D:\FLUTTER\flutter`
- Chrome or Edge

## 2. Extract and open
```powershell
cd D:\ONE_HEALTHCARE_OS
code .
```

## 3. Configure secrets
Copy `.env.example` to `.env` and replace placeholders.
Generate a secret:
```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```
Do not commit `.env`.

## 4. Start PostgreSQL and Redis
```powershell
$env:DB_PASSWORD="your-database-password"
$env:DEMO_PASSWORD="your-demo-password"
$env:JWT_SECRET="your-jwt-secret"
docker compose up --build -d
docker compose ps
```

## 5. Start the backend
```powershell
cd D:\ONE_HEALTHCARE_OS
$env:DB_PASSWORD="your-database-password"
$env:DEMO_PASSWORD="your-demo-password"
$env:JWT_SECRET="your-jwt-secret"
.venv\Scripts\python.exe -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Open:
- http://127.0.0.1:8000/docs
- http://127.0.0.1:8000/health

## 6. Start Flutter
```powershell
cd D:\ONE_HEALTHCARE_OS\app
D:\FLUTTER\flutter\bin\flutter.bat pub get
D:\FLUTTER\flutter\bin\flutter.bat run -d chrome
```

## 7. Demo accounts
Use the password configured in `DEMO_PASSWORD`.
- reception@a.demo
- receptionist@b.demo
- administrator@a.demo
- doctor@a.demo
- nurse@a.demo
- pharmacist@a.demo

All data is synthetic.

## 8. Tests
```powershell
cd D:\ONE_HEALTHCARE_OS
python -m unittest -v

cd D:\ONE_HEALTHCARE_OS\app
D:\FLUTTER\flutter\bin\flutter.bat test
D:\FLUTTER\flutter\bin\flutter.bat analyze
```

## 9. Reset demo data
```powershell
docker compose down -v
docker compose up --build -d
```

## 10. Troubleshooting
- Docker not found: start Docker Desktop or reboot after installation.
- Port 8000 in use: stop the process using port 8000.
- Database unavailable: run `docker compose logs db`.
- Password rejected: reset demo volume or use the password from `DEMO_PASSWORD`.
