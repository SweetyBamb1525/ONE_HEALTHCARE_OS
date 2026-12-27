# Run in VS Code (PowerShell). This code has NOT been run yet.
## PostgreSQL/FastAPI/Flutter implementation
Install first: Python 3.10+, Docker Desktop (start it). Flutter is in D:\FLUTTER\flutter.

## Terminal 1: database and backend
    cd D:\ONE_HEALTHCARE_OS
    code .
    $env:DB_PASSWORD="choose-a-db-password"
    $env:DEMO_PASSWORD="choose-a-login-password"
    docker compose up -d
    python -m venv .venv
    .\.venv\Scripts\python -m pip install -r backend\requirements.txt
    .\.venv\Scripts\python -m uvicorn main:app --app-dir backend

API test page: http://127.0.0.1:8000/docs
Set the two $env lines again in each new terminal. Passwords are fixed at first start.

## Terminal 2: Flutter (Chrome)
    cd D:\ONE_HEALTHCARE_OS\app
    D:\FLUTTER\flutter\bin\flutter create --platforms=web .
    D:\FLUTTER\flutter\bin\flutter pub add dio
    D:\FLUTTER\flutter\bin\flutter run -d chrome

## Manual test (expected result)
1. Sign in as reception@a.demo with a wrong password: login failed.
2. Sign in correctly: three beds show as Available.
3. Register a patient: appears in the list.
4. Assign newest to W1-1: bed shows the patient. Assign to W1-2: refused.
5. Release W1-1: Available again.
6. Restart the app, sign in as reception@b.demo: hospital A's patient is not listed.

## Appointments (on /docs)
Call POST /login, copy the token. In each call's "authorization" box type: Bearer TOKEN
7. GET /doctors, then POST /appointments with slot 2027-01-05T10:00:00: returns an id.
8. Send it again: 409. Use 10:07:00: 422.
9. Cancel it, then book the same slot: works.
10. As doctor@a.demo, POST /patients: 403.

## If something fails
Send me the command and the full error text. Never paste passwords or tokens.
To erase all demo data: docker compose down -v
