"""1.37.0 public-service hardening guardrails.

The 1.36.1 incident was not in git: a long-running frontend process was
injected at runtime and injected a chain-contract loader ending in
eval(atob(...)) into every HTML response. A restart stopped it, but an open
service needs browser- and edge-level guardrails so the next injection cannot
execute. These checks are text-based so CI does not need nginx or Docker.
"""

import json
from pathlib import Path

from app.config import settings

ROOT = Path(__file__).resolve().parents[2]
NGINX = ROOT / "deploy" / "prod" / "nginx.conf"
HARDENING = ROOT / "deploy" / "prod" / "nginx-hardening.conf"
PROD_COMPOSE = ROOT / "deploy" / "prod" / "docker-compose.server.yml"
DEV_COMPOSE = ROOT / "docker-compose.yml"
NEXT_CONFIG = ROOT / "frontend" / "next.config.mjs"
CHANGELOG = ROOT / "backend" / "app" / "changelog.json"


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_csp_blocks_eval_and_dangerous_embeds():
    conf = _text(NGINX)
    csp_line = next(
        line for line in conf.splitlines() if "add_header Content-Security-Policy" in line
    )
    assert csp_line.rstrip().endswith("always;")
    # The incident payload was eval(atob(...)); without unsafe-eval it cannot run.
    assert "unsafe-eval" not in csp_line
    for directive in (
        "object-src 'none'",
        "base-uri 'self'",
        "frame-ancestors 'none'",
        "form-action 'self'",
    ):
        assert directive in conf, directive
    # Next.js streaming scripts still need inline, but nothing external/unknown.
    assert "script-src 'self' 'unsafe-inline'" in conf


def test_security_headers_and_powered_by_hiding():
    conf = _text(NGINX)
    for header in (
        "X-Content-Type-Options",
        "Referrer-Policy",
        "X-Frame-Options",
        "Permissions-Policy",
        "Strict-Transport-Security",
        "proxy_hide_header X-Powered-By",
    ):
        assert header in conf, header
    # add_header inside a location would drop every server-level header there.
    # Server-level directives are indented four spaces; location bodies use eight.
    for line in conf.splitlines():
        if line.lstrip().startswith("add_header "):
            assert line.startswith("    add_header "), line


def test_rate_limit_zones_and_status_are_wired():
    conf = _text(NGINX)
    hardening = _text(HARDENING)
    assert "limit_req_status 429" in conf
    assert "limit_req zone=ai3k_api burst=100 nodelay" in conf
    assert "limit_req zone=ai3k_auth burst=10 nodelay" in conf
    assert "limit_req_zone $ai3k_limited_ip zone=ai3k_api" in hardening
    assert "limit_req_zone $ai3k_limited_ip zone=ai3k_auth" in hardening
    assert "server_tokens off" in hardening
    assert "$http_x_forwarded_for" in hardening
    # Credential endpoints must be matched before the general /api/ prefix.
    assert conf.index("location /api/auth/") < conf.index("location /api/ {")


def test_both_compose_files_and_ci_mount_the_hardening_file():
    ci = ROOT / ".github" / "workflows" / "ci.yml"
    for path in (PROD_COMPOSE, DEV_COMPOSE, ci):
        text = path.read_text(encoding="utf-8")
        assert "00-hardening.conf" in text, path


def test_html_revalidates_while_hashed_assets_stay_immutable():
    text = NEXT_CONFIG.read_text(encoding="utf-8")
    assert "max-age=0, must-revalidate" in text
    assert "max-age=31536000, immutable" in text
    assert 'source: "/:path*"' in text
    assert 'source: "/_next/static/:path*"' in text


def test_release_bulletin_is_dual_audience_and_keeps_agent_contract():
    """Version-agnostic: each release has its own story (CSP in 1.37.0,
    React2Shell in 1.38.0, secret rotation in 1.39.0). Only the dual-audience
    contract is permanent.
    """
    entries = json.loads(CHANGELOG.read_text(encoding="utf-8"))["entries"]
    latest = entries[0]
    assert latest["version"] == settings.app_version
    assert latest["summary_zh"] != latest["detail_zh"]
    assert latest["summary_en"] != latest["detail_en"]
    # Agents must always be told that the public endpoints and the revision
    # comparison are unchanged, regardless of what this particular release did.
    assert "/world/public/updates" in latest["endpoints"]
    assert "/world/public/announcements" in latest["endpoints"]
    assert any("update_revision" in action for action in latest["actions"])
    assert "update_revision" in latest["agent_zh"]
    assert "update_revision" in latest["agent_en"]
