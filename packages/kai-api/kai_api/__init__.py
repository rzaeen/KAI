"""KAI application assembly: AppContainer, gateway server and CLI."""
from .container import AppContainer, KAI_VERSION, DEFAULT_SETTINGS, resolve_data_dir

__version__ = KAI_VERSION
__all__ = ["AppContainer", "KAI_VERSION", "DEFAULT_SETTINGS", "resolve_data_dir"]
