"""Settings for the notes service, read from the environment at import."""

import os

DATABASE_URL = os.environ["NOTES_DATABASE_URL"]
