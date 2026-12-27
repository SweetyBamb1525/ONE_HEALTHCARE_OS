# Database Architecture

## Strategy
ONE HEALTHCARE OS uses a shared PostgreSQL database with:
- `hospital_id` on tenant-owned tables
- PostgreSQL Row-Level Security
- backend JWT claims and session tenant context
- foreign keys and tenant composite constraints
- transactional locking for bed and appointment operations
- unique constraints for bed ownership and appointment slots
- append-only audit event records

This provides strong isolation while avoiding the operational cost of one database per hospital. A selected enterprise customer may later use schema-per-tenant or database-per-tenant, but that is outside the current foundation.

## Tenant enforcement
The backend sets `app.hospital_id` transaction-locally. Row-Level Security policies restrict tenant-owned reads and writes. Flutter filtering is never used as authorization.

The PostgreSQL application role must be non-owner and must not have `BYPASSRLS`. The initial Docker setup uses the `postgres` account only for bootstrapping and must be replaced in production.

## High-volume tables
Plan partitioning by month or year for:
- `audit_events`
- appointments
- patient timeline events
- observations
- medication administration
- billing transactions
- notification delivery
- monitoring events

Do not partition tables until supported by measured query patterns and volume.

## Connections
SQLAlchemy uses a bounded connection pool. Production deployments should use PgBouncer or a PostgreSQL pooler and separate analytical reads from transactional traffic.

## Backups
- Daily encrypted PostgreSQL backups
- Point-in-time recovery
- Pre-restoration staging
- Quarterly restore tests
- Documented retention and deletion schedule
