# Implementation gaps

## Implemented foundation
- PostgreSQL models for tenant, branch, patient, bed, appointment, department, admission, vitals, prescription, laboratory, inventory, invoice, task, notification and consent domains.
- FastAPI endpoints for core registration, clinical, laboratory, pharmacy, inventory, finance, task and consent workflows.
- JWT authentication, role checks, transaction locking, idempotency keys and audit events.
- PostgreSQL RLS policies for tenant-owned tables.
- Flutter login and role-aware operational screens.
- Docker Compose definitions for PostgreSQL and Redis.
- Automated SQLite unit tests and Flutter widget test.

## Not yet production-complete
- Full screen and API coverage for every hospital role and every module listed in the master specification.
- MFA and refresh-token rotation.
- Production-only database account separation and RLS user provisioning.
- Object-storage document service, malware scanning and signed download APIs.
- Official ABDM/ABHA, FHIR, DICOM/PACS, payment, SMS, email and WhatsApp integrations.
- Automated backup, restore, retention and disaster-recovery workflows.
- Load benchmarks across 10/100/500/1000 tenant scenarios.
- Complete Indian regional localization across every screen and report.
- Clinical sign-off, regulatory validation and external hospital certification.

## Honest limitation
This release is a substantial runnable commercial foundation. It must not be presented as a certified, regulatory-approved or clinically validated hospital system. Real patient workflows require a controlled implementation program, clinical governance and vendor integrations.
