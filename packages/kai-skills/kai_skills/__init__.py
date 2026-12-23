"""KAI skills package."""
from .loader import Skill, load_skill_file, parse_frontmatter, validate_skill
from .registry import SkillsRegistry
from .revocation import (
    DEFAULT_REVOCATION_FILENAME,
    REVOCATION_SCHEMA,
    RevocationEntry,
    SkillRevocations,
    revocation_refusal,
)
from .sources import (
    TRUSTED_INSTALL_SOURCES,
    excluded_registry,
    is_trusted_source,
    source_refusal_notice,
    validate_install_source,
)

__version__ = "0.1.0"

__all__ = [
    "Skill", "SkillsRegistry", "load_skill_file", "parse_frontmatter", "validate_skill",
    "DEFAULT_REVOCATION_FILENAME", "REVOCATION_SCHEMA", "RevocationEntry", "SkillRevocations",
    "revocation_refusal",
    "TRUSTED_INSTALL_SOURCES", "excluded_registry", "is_trusted_source",
    "source_refusal_notice", "validate_install_source",
]
