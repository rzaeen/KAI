"""KAI native bots: profiles, SQLite store, resolver, persona, dispatcher and service."""
from .dispatcher import BotDispatcher
from .errors import (
    BotAccessDenied,
    BotConflictError,
    BotError,
    BotNotFoundError,
    BotValidationError,
    BotWorkspaceError,
)
from .persona import (
    BotSkillView,
    bot_skill_provider,
    build_bot_system_prompt,
    build_persona_prompt,
    compose_persona,
    language_instruction,
)
from .profile import (
    APPROVAL_POLICIES,
    DEFAULT_BOT_ID,
    DEFAULT_BOT_SLUG,
    LANGUAGES,
    MAX_PERSONA_CHARS,
    SLUG_RE,
    BotProfile,
    default_bot_profile,
    validate_bot_id,
    validate_profile,
    validate_slug,
    validate_workspace_subdir,
)
from .resolver import BotResolver
from .service import BotService
from .store import BotStore
from .templates import TEMPLATES, BotTemplate, get_template, list_templates, template_ids

__version__ = "0.1.0"

__all__ = [
    "BotProfile", "BotStore", "BotResolver", "BotService", "BotDispatcher", "BotSkillView",
    "BotTemplate", "TEMPLATES", "list_templates", "get_template", "template_ids",
    "BotError", "BotValidationError", "BotNotFoundError", "BotConflictError",
    "BotAccessDenied", "BotWorkspaceError",
    "default_bot_profile", "validate_profile", "validate_slug", "validate_bot_id",
    "validate_workspace_subdir", "bot_skill_provider", "build_persona_prompt",
    "compose_persona", "build_bot_system_prompt", "language_instruction",
    "SLUG_RE", "MAX_PERSONA_CHARS", "LANGUAGES", "APPROVAL_POLICIES",
    "DEFAULT_BOT_ID", "DEFAULT_BOT_SLUG",
]
