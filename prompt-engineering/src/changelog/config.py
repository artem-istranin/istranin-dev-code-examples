import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    db_path: str


def load_settings() -> Settings:
    return Settings(
        db_path=os.environ.get("CHANGELOG_DB", "changelog.db")
    )
