# notes

A small notes service.

## Setup

1. Create the database and export `NOTES_DATABASE_URL`.
2. Generate a secret and export `NOTES_SECRET_KEY`.
3. Start Redis and export `NOTES_REDIS_URL`.
4. Export the four `NOTES_SMTP_*` values for mail.
5. Export `NOTES_S3_BUCKET` and `NOTES_S3_REGION` for attachments.
6. Export `NOTES_SENTRY_DSN`, `NOTES_LOG_LEVEL`, `NOTES_FEATURE_SHARING`, `NOTES_ADMIN_EMAIL` and `NOTES_BASE_URL`.

## Start

    python -m app
