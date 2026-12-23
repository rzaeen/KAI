"""Unit tests for SSRF-protected http_request (public mock, redirects, setting)."""
from __future__ import annotations

import json
import socket

import httpx
import pytest

from kai_core import ToolContext
from kai_tools import HttpRequestTool, create_default_registry


def public_dns(monkeypatch, mapping=None):
    mapping = mapping or {
        "public.example": "93.184.216.34",
        "other.example": "142.250.72.14",
    }
    calls = []

    def fake_getaddrinfo(host, port, *args, **kwargs):
        calls.append((host, port))
        ip = mapping.get(str(host).lower())
        if ip is None:
            raise socket.gaierror("unknown host")
        family = socket.AF_INET6 if ":" in ip else socket.AF_INET
        sockaddr = (ip, port or 80, 0, 0) if family == socket.AF_INET6 else (ip, port or 80)
        return [(family, socket.SOCK_STREAM, 6, "", sockaddr)]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    return calls


@pytest.fixture
def ctx(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    return ToolContext(workspace=str(ws))


@pytest.mark.asyncio
async def test_public_http_request_with_mock_transport(ctx, monkeypatch):
    calls = public_dns(monkeypatch)
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, text="hello-public")

    tool = HttpRequestTool(transport=httpx.MockTransport(handler))
    r = await tool.execute({"url": "https://public.example/path?x=1", "headers": {"X-Test": "ok"}}, ctx)
    assert r.ok is True and "HTTP 200" in r.output and "hello-public" in r.output
    assert r.metadata == {"status": 200, "redirects": 0}
    assert calls and calls[0][0] == "public.example"
    assert len(seen) == 1 and str(seen[0].url) == "https://public.example/path?x=1"
    assert seen[0].headers["x-test"] == "ok"

    # literal public IP is accepted without needing DNS resolution
    seen.clear()
    r2 = await tool.execute({"url": "http://93.184.216.34/ip"}, ctx)
    assert r2.ok and "hello-public" in r2.output and len(seen) == 1


@pytest.mark.asyncio
async def test_redirects_are_manual_validated_and_limited(ctx, monkeypatch):
    public_dns(monkeypatch)
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(str(request.url))
        path = request.url.path
        if path == "/start":
            return httpx.Response(302, headers={"Location": "/next"})
        if path == "/next":
            return httpx.Response(303, headers={"Location": "https://public.example/final"})
        return httpx.Response(200, text="redirected-ok")

    tool = HttpRequestTool(transport=httpx.MockTransport(handler))
    r = await tool.execute({"url": "https://public.example/start"}, ctx)
    assert r.ok is True and "redirected-ok" in r.output
    assert r.metadata["status"] == 200 and r.metadata["redirects"] == 2
    assert requests == [
        "https://public.example/start",
        "https://public.example/next",
        "https://public.example/final",
    ]

    # exactly 5 redirects are allowed; the 6th redirect is refused
    hops = []

    def chain_handler(request: httpx.Request) -> httpx.Response:
        hops.append(str(request.url))
        if request.url.path == "/final":
            return httpx.Response(200, text="done")
        step = int((request.url.path or "/0").strip("/") or 0)
        if step < 4:
            return httpx.Response(302, headers={"Location": f"/{step + 1}"})
        return httpx.Response(302, headers={"Location": "/final"})

    tool5 = HttpRequestTool(transport=httpx.MockTransport(chain_handler))
    r5 = await tool5.execute({"url": "https://public.example/0"}, ctx)
    assert r5.ok is True and r5.metadata["redirects"] == 5 and len(hops) == 6  # 0..4 + final

    hops.clear()

    def loop_handler(request: httpx.Request) -> httpx.Response:
        hops.append(str(request.url))
        return httpx.Response(307, headers={"Location": "/loop"})

    r6 = await HttpRequestTool(transport=httpx.MockTransport(loop_handler)).execute(
        {"url": "https://public.example/loop"}, ctx
    )
    assert r6.ok is False and "redirect" in r6.error.lower() and "5" in r6.error
    assert len(hops) == 6  # initial + 5 followed; sixth redirect refused


@pytest.mark.asyncio
async def test_redirect_to_private_or_unsupported_scheme_is_blocked(ctx, monkeypatch):
    public_dns(monkeypatch)
    requested = []

    def to_private(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        return httpx.Response(302, headers={"Location": "http://127.0.0.1/admin"})

    r = await HttpRequestTool(transport=httpx.MockTransport(to_private)).execute(
        {"url": "https://public.example/go"}, ctx
    )
    assert r.ok is False and "blocked non-public address" in r.error
    assert requested == ["https://public.example/go"]

    for location in ("file:///etc/passwd", "gopher://127.0.0.1:70/_x", "ftp://public.example/a"):
        requested.clear()

        def redirect_to_scheme(request: httpx.Request, loc=location) -> httpx.Response:
            requested.append(str(request.url))
            return httpx.Response(301, headers={"Location": loc})

        res = await HttpRequestTool(transport=httpx.MockTransport(redirect_to_scheme)).execute(
            {"url": "https://public.example/go"}, ctx
        )
        assert res.ok is False and "http" in res.error.lower(), location
        assert len(requested) == 1

    # relative redirect resolving to a local hostname is blocked too
    requested.clear()

    def to_local_name(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        return httpx.Response(302, headers={"Location": "http://sub.localhost/secret"})

    res2 = await HttpRequestTool(transport=httpx.MockTransport(to_local_name)).execute(
        {"url": "https://public.example/go"}, ctx
    )
    assert res2.ok is False and "blocked non-public address" in res2.error and len(requested) == 1


@pytest.mark.asyncio
async def test_redirect_cross_host_drops_sensitive_headers(ctx, monkeypatch):
    public_dns(monkeypatch)
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((str(request.url), dict(request.headers)))
        if request.url.host == "public.example":
            return httpx.Response(302, headers={"Location": "https://other.example/next"})
        return httpx.Response(200, text="other")

    r = await HttpRequestTool(transport=httpx.MockTransport(handler)).execute(
        {"url": "https://public.example/start", "headers": {"Authorization": "Bearer abc", "X-Keep": "yes"}}, ctx
    )
    assert r.ok is True and len(seen) == 2
    assert seen[1][0] == "https://other.example/next"
    assert "authorization" not in seen[1][1] and seen[1][1].get("x-keep") == "yes"


@pytest.mark.asyncio
async def test_allow_private_permits_local_but_keeps_scheme_and_redirect_limits(ctx):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, text="local-ok")

    tool = HttpRequestTool(allow_private=True, transport=httpx.MockTransport(handler))
    for url in ("http://127.0.0.1:8080/x", "http://localhost/y", "http://10.0.0.5/z", "http://foo.internal/a"):
        r = await tool.execute({"url": url}, ctx)
        assert r.ok is True and "local-ok" in r.output, url
    assert len(seen) == 4
    # scheme rule still applies even when private is allowed
    assert (await tool.execute({"url": "file:///etc/passwd"}, ctx)).ok is False
    assert (await tool.execute({"url": "gopher://127.0.0.1/1"}, ctx)).ok is False

    # redirect limit still applies with private allowed
    count = []

    def loop(request: httpx.Request) -> httpx.Response:
        count.append(1)
        return httpx.Response(302, headers={"Location": "http://127.0.0.1:8080/again"})

    res = await HttpRequestTool(http_allow_private=True, transport=httpx.MockTransport(loop)).execute(
        {"url": "http://127.0.0.1:8080/start"}, ctx
    )
    assert res.ok is False and "redirect" in res.error.lower() and len(count) == 6

    # explicit setter aliases work
    t2 = HttpRequestTool()
    assert t2.allow_private is False and t2.http_allow_private is False
    t2.http_allow_private = True
    assert t2.allow_private is True
    t2.allow_private = False
    assert t2.http_allow_private is False


@pytest.mark.asyncio
async def test_client_construction_disables_env_proxies_and_auto_redirects(ctx, monkeypatch):
    public_dns(monkeypatch)
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("ALL_PROXY", "http://127.0.0.1:9")
    captured = {}

    class CapturingClient:
        def __init__(self, **kwargs):
            captured.update(kwargs)
            self.kwargs = kwargs

        async def request(self, method, url, **kwargs):
            return httpx.Response(200, text="proxy-safe")

        async def aclose(self):
            captured["closed"] = True

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: CapturingClient(**kwargs))
    r = await HttpRequestTool().execute({"url": "https://public.example/x"}, ctx)
    assert r.ok is True and "proxy-safe" in r.output
    assert captured["trust_env"] is False
    assert captured["follow_redirects"] is False
    assert captured.get("closed") is True


def test_create_default_registry_wires_http_allow_private():
    reg_default = create_default_registry(".")
    assert reg_default.get("http_request").allow_private is False
    reg_private = create_default_registry(".", http_allow_private=True)
    assert reg_private.get("http_request").allow_private is True


def test_http_allow_private_setting_defaults_validation_and_persistence(tmp_path):
    from kai_api.container import AppContainer, DEFAULT_SETTINGS, EDITABLE_SETTINGS

    assert DEFAULT_SETTINGS["http_allow_private"] is False
    assert "http_allow_private" in EDITABLE_SETTINGS
    data = tmp_path / "data"
    ws = tmp_path / "ws"
    c = AppContainer(data_dir=data, workspace=ws, start_scheduler=False)
    try:
        assert c.settings["http_allow_private"] is False
        assert c.tools.get("http_request").allow_private is False
        c.update_settings({"http_allow_private": True})
        assert c.settings["http_allow_private"] is True
        assert c.tools.get("http_request").allow_private is True
        disk = json.loads((data / "settings.json").read_text(encoding="utf-8"))
        assert disk["http_allow_private"] is True
        # string booleans accepted; invalid ignored keeping current
        assert c.update_settings({"http_allow_private": "false"})["http_allow_private"] is False
        assert c.tools.get("http_request").allow_private is False
        assert c.update_settings({"http_allow_private": "true"})["http_allow_private"] is True
        assert c.tools.get("http_request").allow_private is True
        for bad in ("maybe", None, [], {}):
            assert c.update_settings({"http_allow_private": bad})["http_allow_private"] is True
        assert c.tools.get("http_request").allow_private is True
    finally:
        c.bots.close()
        c.memory.close()
        c.scheduler_store.close()

    c2 = AppContainer(data_dir=data, workspace=ws, start_scheduler=False)
    try:
        assert c2.settings["http_allow_private"] is True
        assert c2.tools.get("http_request").allow_private is True
    finally:
        c2.bots.close()
        c2.memory.close()
        c2.scheduler_store.close()

    # invalid persisted value falls back safely to default false
    (data / "settings.json").write_text(json.dumps({"http_allow_private": "not-a-bool"}), encoding="utf-8")
    c3 = AppContainer(data_dir=data, workspace=ws, start_scheduler=False)
    try:
        assert c3.settings["http_allow_private"] is False
        assert c3.tools.get("http_request").allow_private is False
    finally:
        c3.bots.close()
        c3.memory.close()
        c3.scheduler_store.close()
