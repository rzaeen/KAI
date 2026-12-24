"""KAI skills package."""
from .index import (
    DEFAULT_INDEX_TOKEN_BUDGET,
    build_index_entries,
    build_skill_index,
    estimate_index_tokens,
    index_stats,
    render_skill_index,
)
from .loader import (
    CATEGORY_RE,
    RESOURCE_KINDS,
    Skill,
    discover_skill_files,
    folder_identity,
    load_skill_file,
    parse_frontmatter,
    scan_skill_resources,
    validate_skill,
)
from .package import (
    LOCK_FILENAME,
    MAX_PACKAGE_FILES,
    MAX_PACKAGE_FILE_BYTES,
    MAX_PACKAGE_TOTAL_BYTES,
    SkillConflictError,
    SkillNotFoundError,
    SkillPackageError,
    SkillPackageManager,
    SkillScanRefusedError,
    fetch_package,
    load_lock,
    package_fingerprint,
    parse_github_identifier,
    read_skill_directory,
    read_skill_zip,
    read_skill_zip_bytes,
    save_lock,
)
from .registry import DISABLED_FILENAME, DISABLED_SCHEMA, SkillsRegistry
from .revocation import (
    DEFAULT_REVOCATION_FILENAME,
    REVOCATION_SCHEMA,
    SAFETY_NOTICE,
    RevocationEntry,
    SkillRevocations,
    revocation_refusal,
    source_revocation_refusal,
)
from .source_identity import (
    SourceIdentity,
    identities_match,
    identity_for,
    normalize_repo_selector,
    normalize_url_selector,
)
from .scanner import (
    ScanFinding,
    ScanResult,
    scan_skill_directory,
    scan_skill_files,
    scan_text,
)
from .sources import (
    TRUSTED_INSTALL_SOURCES,
    excluded_registry,
    is_trusted_source,
    source_refusal_notice,
    validate_install_source,
)

__version__ = "0.2.0"


def __getattr__(name: str):
    """Lazily expose the agent skill tools from kai_tools without a hard import."""
    if name in ("SkillViewTool", "SkillsListTool"):
        from kai_tools import SkillViewTool, SkillsListTool
        return {"SkillViewTool": SkillViewTool, "SkillsListTool": SkillsListTool}[name]
    raise AttributeError(f"module 'kai_skills' has no attribute {name!r}")


__all__ = [
    "Skill", "SkillsRegistry", "load_skill_file", "parse_frontmatter", "validate_skill",
    "discover_skill_files", "folder_identity", "scan_skill_resources", "CATEGORY_RE", "RESOURCE_KINDS",
    "DEFAULT_REVOCATION_FILENAME", "REVOCATION_SCHEMA", "SAFETY_NOTICE", "RevocationEntry", "SkillRevocations",
    "revocation_refusal", "source_revocation_refusal",
    "SourceIdentity", "identity_for", "identities_match", "normalize_repo_selector", "normalize_url_selector",
    "TRUSTED_INSTALL_SOURCES", "excluded_registry", "is_trusted_source",
    "source_refusal_notice", "validate_install_source",
    "DEFAULT_INDEX_TOKEN_BUDGET", "build_index_entries", "build_skill_index",
    "estimate_index_tokens", "index_stats", "render_skill_index",
    "LOCK_FILENAME", "MAX_PACKAGE_FILES", "MAX_PACKAGE_FILE_BYTES", "MAX_PACKAGE_TOTAL_BYTES",
    "SkillConflictError", "SkillNotFoundError", "SkillPackageError", "SkillPackageManager",
    "SkillScanRefusedError", "fetch_package", "load_lock", "package_fingerprint",
    "parse_github_identifier", "read_skill_directory", "read_skill_zip", "read_skill_zip_bytes",
    "save_lock",
    "DISABLED_FILENAME", "DISABLED_SCHEMA",
    "ScanFinding", "ScanResult", "scan_skill_directory", "scan_skill_files", "scan_text",
]
