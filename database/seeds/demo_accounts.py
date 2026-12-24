"""Seed configuration for isolated synthetic workspaces."""
import os

from app.core.config import settings


def demo_password(role: str) -> str:
    if settings.ENVIRONMENT == "test":
        return os.environ[f"KAMPPRO_TEST_DEMO_{role.replace('placement_officer', 'placement').upper()}"]
    value = os.environ.get("KAMPPRO_DEMO_PASSWORD", "")
    if len(value) < 16:
        raise SystemExit("Set KAMPPRO_DEMO_PASSWORD to a fresh password of at least 16 characters for this disposable demo.")
    return value
