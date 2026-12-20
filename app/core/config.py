import os


def database_url() -> str | None:
    return os.environ.get("DATABASE_URL")


def tenant_tokens() -> str:
    return os.environ.get("TENANT_TOKENS", "")
