"""Home Assistant Ingress helpers: honor X-Ingress-Path and keep URLs relative."""

from __future__ import annotations

from starlette.requests import Request


def ingress_prefix(request: Request) -> str:
    raw = request.headers.get("x-ingress-path") or request.headers.get("X-Ingress-Path") or ""
    prefix = raw.strip()
    if not prefix:
        return ""
    if not prefix.startswith("/"):
        prefix = "/" + prefix
    return prefix.rstrip("/")


def inject_base_href(html: str, request: Request) -> str:
    prefix = ingress_prefix(request)
    base = f"{prefix}/" if prefix else "./"
    tag = f'<base href="{base}">'
    if "<base " in html:
        return html
    if "<head>" in html:
        return html.replace("<head>", f"<head>\n    {tag}", 1)
    if "<head " in html:
        return html.replace("<head ", f"{tag}<head ", 1)
    return tag + html


def relative_url(path: str) -> str:
    return path.lstrip("/")
