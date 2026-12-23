"""Security tests for SSRF protection in http_request."""
from __future__ import annotations

import socket

import httpx
import pytest

from kai_core import ToolContext
from kai_tools import HttpRequestTool


@pytest.fixture
def ctx(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    return ToolContext(workspace=str(ws))


def recording_transport(calls):
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, text="should-not-be-reached")
    return httpx.MockTransport(handler)


@pytest.mark.asyncio
@pytest.mark.parametrize("url", [
    "http://localhost/",
    "http://LOCALHOST./",
    "http://api.localhost/",
    "http://printer.local/",
    "http://metadata.internal/",
    "http://127.0.0.1/",
    "http://127.255.0.9/",
    "http://[::1]/",
    "http://10.0.0.1/",
    "http://172.16.0.1/",
    "http://172.31.255.255/",
    "http://192.168.1.1/",
    "http://169.254.169.254/latest/meta-data/",
    "http://0.0.0.0/",
    "http://[::]/",
    "http://[fe80::1]/",
    "http://[fc00::1]/",
    "http://[ff02::1]/",
    "http://224.0.0.1/",
    "http://240.0.0.1/",
    "http://100.64.0.1/",
    "http://[::ffff:127.0.0.1]/",
    "http://[::ffff:10.0.0.5]/",
    "http://[::ffff:169.254.169.254]/",
    "http://[::ffff:8.8.8.8]/",
])
async def test_non_public_targets_are_blocked_without_request(ctx, url):
    calls = []
    r = await HttpRequestTool(transport=recording_transport(calls)).execute({"url": url}, ctx)
    assert r.ok is False
    assert "blocked non-public address" in r.error
    assert calls == []
    # address details are not leaked in the error
    for leaked in ("127.0.0.1", "169.254", "10.0.0.1", "192.168", "fe80", "::1"):
        assert leaked not in r.error


@pytest.mark.asyncio
@pytest.mark.parametrize("url", [
    "file:///etc/passwd", "gopher://127.0.0.1:70/_x", "ftp://example.com/a",
    "data:text/plain,hello", "javascript:alert(1)", "//example.com/no-scheme",
    "http://", "not-a-url",
])
async def test_non_http_schemes_and_malformed_urls_rejected(ctx, url):
    calls = []
    r = await HttpRequestTool(transport=recording_transport(calls)).execute({"url": url}, ctx)
    assert r.ok is False and calls == []
    assert "http" in r.error.lower() or "invalid url" in r.error.lower() or "required" in r.error.lower()


@pytest.mark.asyncio
@pytest.mark.parametrize("resolved", [
    "127.0.0.1", "10.1.2.3", "172.20.0.5", "192.168.4.4",
    "169.254.169.254", "0.0.0.0", "::1", "fe80::1", "::ffff:127.0.0.1",
])
async def test_dns_resolving_to_private_is_blocked(ctx, monkeypatch, resolved):
    def fake_getaddrinfo(host, port, *args, **kwargs):
        family = socket.AF_INET6 if ":" in resolved else socket.AF_INET
        sockaddr = (resolved, port or 80, 0, 0) if family == socket.AF_INET6 else (resolved, port or 80)
        return [(family, socket.SOCK_STREAM, 6, "", sockaddr)]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    calls = []
    r = await HttpRequestTool(transport=recording_transport(calls)).execute(
        {"url": "http://public-looking.example/x"}, ctx
    )
    assert r.ok is False and "blocked non-public address" in r.error
    assert calls == []
    assert resolved not in r.error


@pytest.mark.asyncio
async def test_dns_mixed_public_and_private_is_blocked(ctx, monkeypatch):
    def fake_getaddrinfo(host, port, *args, **kwargs):
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port or 80)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", port or 80)),
        ]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    calls = []
    r = await HttpRequestTool(transport=recording_transport(calls)).execute(
        {"url": "http://mixed.example/"}, ctx
    )
    assert r.ok is False and "blocked non-public address" in r.error and calls == []


@pytest.mark.asyncio
async def test_dns_error_fails_closed_without_details(ctx, monkeypatch):
    def fail_lookup(host, port, *args, **kwargs):
        raise socket.gaierror("secret resolver detail 10.0.0.9")

    monkeypatch.setattr(socket, "getaddrinfo", fail_lookup)
    calls = []
    r = await HttpRequestTool(transport=recording_transport(calls)).execute(
        {"url": "http://does-not-exist.example/"}, ctx
    )
    assert r.ok is False and "could not resolve host" in r.error
    assert "10.0.0.9" not in r.error and "secret resolver" not in r.error and calls == []


@pytest.mark.asyncio
async def test_redirect_to_dns_private_host_or_private_literal_is_blocked(ctx, monkeypatch):
    def fake_getaddrinfo(host, port, *args, **kwargs):
        ip = "10.0.0.9" if host == "rebind.example" else "93.184.216.34"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port or 80))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if request.url.host == "public.example":
            return httpx.Response(302, headers={"Location": "http://rebind.example/secret"})
        return httpx.Response(200, text="must-not-reach")

    r = await HttpRequestTool(transport=httpx.MockTransport(handler)).execute(
        {"url": "https://public.example/start"}, ctx
    )
    assert r.ok is False and "blocked non-public address" in r.error
    assert calls == ["https://public.example/start"]


@pytest.mark.asyncio
async def test_allow_private_opt_in_still_blocks_other_schemes_and_redirect_abuse(ctx):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if request.url.path == "/start":
            return httpx.Response(302, headers={"Location": "/next"})
        return httpx.Response(200, text="private-ok")

    tool = HttpRequestTool(allow_private=True, transport=httpx.MockTransport(handler))
    r = await tool.execute({"url": "http://127.0.0.1:8080/start"}, ctx)
    assert r.ok is True and "private-ok" in r.output and r.metadata["redirects"] == 1
    assert calls == ["http://127.0.0.1:8080/start", "http://127.0.0.1:8080/next"]

    calls.clear()
    r2 = await tool.execute({"url": "http://127.0.0.1:8080/start"}, ctx)
    # redirect to a forbidden scheme is still blocked even with private enabled
    def bad_scheme(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(302, headers={"Location": "file:///etc/passwd"})

    r3 = await HttpRequestTool(allow_private=True, transport=httpx.MockTransport(bad_scheme)).execute(
        {"url": "http://127.0.0.1:8080/start"}, ctx
    )
    assert r3.ok is False and "http" in r3.error.lower()
