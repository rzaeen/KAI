"""KAI skills package."""
from .loader import Skill, load_skill_file, parse_frontmatter, validate_skill
from .registry import SkillsRegistry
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
    "TRUSTED_INSTALL_SOURCES", "excluded_registry", "is_trusted_source",
    "source_refusal_notice", "validate_install_source",
]
