"""Settings for the notes service, read from the environment at import."""

import os

DATABASE_URL = os.environ["NOTES_DATABASE_URL"]
SECRET_KEY = os.environ["NOTES_SECRET_KEY"]
REDIS_URL = os.environ["NOTES_REDIS_URL"]
SMTP_HOST = os.environ["NOTES_SMTP_HOST"]
SMTP_PORT = int(os.environ["NOTES_SMTP_PORT"])
SMTP_USER = os.environ["NOTES_SMTP_USER"]
SMTP_PASSWORD = os.environ["NOTES_SMTP_PASSWORD"]
S3_BUCKET = os.environ["NOTES_S3_BUCKET"]
S3_REGION = os.environ["NOTES_S3_REGION"]
SENTRY_DSN = os.environ["NOTES_SENTRY_DSN"]
LOG_LEVEL = os.environ["NOTES_LOG_LEVEL"]
FEATURE_SHARING = os.environ["NOTES_FEATURE_SHARING"] == "1"
ADMIN_EMAIL = os.environ["NOTES_ADMIN_EMAIL"]
BASE_URL = os.environ["NOTES_BASE_URL"]
