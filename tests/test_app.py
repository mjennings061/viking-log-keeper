"""test_app.py - Tests that visitors must come in through Cloudflare."""

import asyncio

import pytest

from dashboard import app


def visit(kind, path="/", secret=None):
    """Send one request through the check and return the first reply."""
    replies = []

    async def dashboard(scope, receive, send):
        await send({"type": "let in"})

    async def receive():
        return {"type": f"{kind}.connect"}

    async def send(message):
        replies.append(message)

    headers = [(b"x-proxy-secret", secret)] if secret else []
    scope = {"type": kind, "path": path, "headers": headers}
    asyncio.run(app.CloudflareOnly(dashboard)(scope, receive, send))
    return replies[0]


@pytest.fixture(autouse=True)
def proxy_secret(monkeypatch):
    """Pretend the secret is set, as it is on Google Cloud."""
    monkeypatch.setattr(app.st, "secrets", {"PROXY_SECRET": "open sesame"})


@pytest.mark.parametrize("secret", [None, b"wrong", b"\xff"])
def test_direct_visitors_are_refused(secret):
    """Pages and live connections are both refused without the secret."""
    assert visit("http", secret=secret)["status"] == 403
    assert visit("websocket", secret=secret)["type"] == "websocket.close"


def test_cloudflare_and_health_checks_get_in():
    """The right secret gets in and the health check never needs one."""
    assert visit("http", secret=b"open sesame")["type"] == "let in"
    assert visit("websocket", secret=b"open sesame")["type"] == "let in"
    assert visit("http", path="/health")["type"] == "let in"


def test_no_secret_set_lets_everyone_in(monkeypatch):
    """Local copies have no secret so they stay open."""
    monkeypatch.setattr(app.st, "secrets", {})
    assert visit("http")["type"] == "let in"


def test_live_site_without_a_secret_lets_nobody_in(monkeypatch):
    """Losing the secret on Google Cloud shuts the door."""
    monkeypatch.setenv("K_SERVICE", "viking-dashboard")
    monkeypatch.setattr(app.st, "secrets", {})
    with pytest.raises(RuntimeError):
        visit("http")
