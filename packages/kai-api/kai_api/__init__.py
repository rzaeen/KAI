"""KAI application assembly: AppContainer, gateway server and CLI."""
from .container import AppContainer, KAI_VERSION, DEFAULT_SETTINGS, resolve_data_dir
from .backup import (
    BACKUP_SCHEMA,
    BackupError,
    RestoreConfirmationRequired,
    create_backup,
    inspect_backup,
    restore_backup,
)

__version__ = KAI_VERSION
__all__ = [
    "AppContainer", "KAI_VERSION", "DEFAULT_SETTINGS", "resolve_data_dir",
    "BACKUP_SCHEMA", "BackupError", "RestoreConfirmationRequired",
    "create_backup", "inspect_backup", "restore_backup",
]
