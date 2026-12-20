import os


def database_url() -> str | None:
    return os.environ.get("DATABASE_URL")
