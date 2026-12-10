# Database migrations

ANSME uses **Alembic** for schema changes.

## Commands

Run these from `backend/` with `DATABASE_URL` set.

```bash
alembic upgrade head      # apply all migrations (safe to repeat)
alembic current           # show the applied revision
alembic check             # fail if the ORM models and migrations have drifted
alembic revision -m "describe change" --autogenerate   # new migration
```

The Docker entrypoint runs `alembic upgrade head` before starting the server. Set `RUN_MIGRATIONS=false` to skip this, for example when migrations are run as a separate release step.

## Adopting an existing database

Before ANSME 2.0, the schema came from two sources: `Base.metadata.create_all()` on startup, and the hand-run SQL files in `migrations/001`–`006`. Revision `0001_baseline` is written to **adopt any such database without data loss**:

- tables that are missing are created;
- columns that are missing are added (the same columns as the SQL files);
- indexes that are missing are created;
- nothing is dropped, renamed or rewritten;
- its downgrade is a deliberate no-op.

On an existing production database, the first `alembic upgrade head` therefore only fills gaps and records the revision. **Take a backup first anyway.** Tests cover an empty database, a pre-001 legacy schema with data, and a repeated upgrade (`tests/test_reliability.py::MigrationTests`).

The SQL files in `migrations/` are kept for reference only. Do not add new ones; write Alembic revisions instead.

## Rules for new migrations

1. Keep migrations additive. To change or remove a column, use expand → migrate data → contract across separate releases.
2. Never drop user data in `upgrade()`.
3. Run `alembic check` in CI; it must report no drift.
4. `AUTO_CREATE_TABLES=true` exists only for throwaway local databases.

## Legacy data notes

`analyses.sentiment_score` holds rating-derived values from older versions. They are kept, not exposed by the API, and new rows store `NULL`. A later contract migration can drop the column once nothing reads it.
