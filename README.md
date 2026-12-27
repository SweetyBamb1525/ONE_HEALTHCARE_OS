# ONE HEALTHCARE OS - core demo (synthetic data only)
## PostgreSQL implementation status
The project now contains a PostgreSQL/FastAPI core plus a Flutter web/Android client for:
- JWT login and role checks
- Hospital tenant isolation
- PostgreSQL Row-Level Security policies
- Patient registration
- Bed allocation/release
- Appointment booking/cancellation
- Immutable audit events
- Idempotent appointment requests

This is a production foundation, not a certified medical system. Clinical decisions and real patient data require proper regulatory, privacy and security review.

## Run the PostgreSQL version
Docker Desktop is required. Docker is not installed or available in the current Windows environment.

```powershell
cd D:\ONE_HEALTHCARE_OS
Copy-Item .env.example .env
```

Edit `.env` with strong unique values. Generate a JWT secret:
```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

PowerShell Docker environment variables are required for Compose:
```powershell
$env:DB_PASSWORD="replace"
$env:DEMO_PASSWORD="replace"
$env:JWT_SECRET="replace"
docker compose up --build -d
docker compose logs -f backend
```

Open:
- API docs: http://127.0.0.1:8000/docs
- Flutter: run the commands below

```powershell
cd D:\ONE_HEALTHCARE_OS\app
D:\FLUTTER\flutter\bin\flutter run -d chrome
```
## Run on Windows (PowerShell)
1. Install Python 3.10+ if `python --version` fails.
2. Extract the ZIP into D:\ (it creates D:\ONE_HEALTHCARE_OS).
3. `cd D:\ONE_HEALTHCARE_OS; code .`
4. Test: `python -m unittest -v`
5. Run: `python app.py`, note the printed password, open http://127.0.0.1:8000

Accounts: admin@a.demo, reception@a.demo, doctor@a.demo, pharmacist@a.demo (and @b.demo for hospital B).
Pharmacist has no screens yet, so sees "not allowed". Admin audit log: API GET /audit.
Sign in as reception to use the web page (other roles lack screens).
Upgrading from the first ZIP: delete demo.db once (this erases demo entries).
Reset demo: stop the server, then `Remove-Item demo.db`.

Troubleshooting: port in use = close the other server; lost password = reset.

## FastAPI + Flutter version
See SETUP_AND_MANUAL_TEST.md. Not run or tested. Uses no Alembic, row-level security, Riverpod or GoRouter yet.
The earlier app.py and its tests are unchanged.
