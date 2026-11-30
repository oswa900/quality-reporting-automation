"""Project paths, shared column names, and database settings."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
REFERENCE_DIR = PROJECT_ROOT / "data" / "reference"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
REJECTED_DIR = PROJECT_ROOT / "data" / "rejected"
SQL_DIR = PROJECT_ROOT / "sql"

INSPECTIONS_SHEET = "Inspecciones"
DEFECTS_SHEET = "Defectos"

INSPECTION_COLUMNS = [
    "inspection_code", "inspection_date", "shift", "line_code", "part_number",
    "lot_number", "qty_inspected", "qty_approved", "qty_rejected",
]
DEFECT_COLUMNS = ["inspection_code", "defect_code", "defect_qty"]


class ConfigError(Exception):
    """A required setting is missing or invalid."""


@dataclass(frozen=True)
class DatabaseConfig:
    host: str
    port: int
    name: str
    user: str
    password: str = field(repr=False)  # never show the password when printed


def load_database_config(test: bool = False) -> DatabaseConfig:
    """Read database settings from environment variables or the .env file."""
    load_dotenv(PROJECT_ROOT / ".env")
    name_variable = "TEST_DB_NAME" if test else "DB_NAME"
    required = ["DB_HOST", "DB_PORT", "DB_USER", "DB_PASSWORD", name_variable]
    missing = [name for name in required if not os.getenv(name)]
    if missing:
        raise ConfigError(f"Missing database settings: {', '.join(missing)}. See .env.example.")
    try:
        port = int(os.environ["DB_PORT"])
    except ValueError as error:
        raise ConfigError("DB_PORT must be a whole number.") from error
    return DatabaseConfig(
        host=os.environ["DB_HOST"],
        port=port,
        name=os.environ[name_variable],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
    )
