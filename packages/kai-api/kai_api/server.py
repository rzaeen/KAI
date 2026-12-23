"""Run the KAI gateway with uvicorn."""
from __future__ import annotations

import os
import threading
import time
import webbrowser
from pathlib import Path


def serve(*, host: str = "127.0.0.1", port: int = 8765, data_dir: str | None = None,
          workspace: str | None = None, open_browser: bool = False, web_dist: str | None = None,
          token: str | None = None) -> None:
    import uvicorn

    from kai_gateway import create_app
    from .container import AppContainer, KAI_VERSION

    container = AppContainer(data_dir, workspace)
    app = create_app(container, token=token, web_dist=web_dist)
    url = f"http://{'127.0.0.1' if host in ('0.0.0.0', '::') else host}:{port}"
    print(f"KAI {KAI_VERSION} gateway → {url}")
    print(f"Data: {container.data_dir}")
    print(f"Workspace: {container.workspace}")
    if token or os.environ.get("KAI_TOKEN"):
        print("API token protection: ON (pass ?token=… or Authorization: Bearer …)")
    if open_browser and host in ("127.0.0.1", "localhost"):
        def _open() -> None:
            time.sleep(1.5)
            webbrowser.open(url)
        threading.Thread(target=_open, daemon=True).start()
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    serve(open_browser=True)
