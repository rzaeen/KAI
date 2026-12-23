"""Locations of builtin skills (shipped inside the package)."""
from pathlib import Path


def builtin_skills_dir() -> Path:
    return Path(__file__).resolve().parent / "builtin_skills"
