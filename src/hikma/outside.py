"""Every request that leaves this machine for the internet, except webhooks (webhooks.py), which go where the owner says.

Only the hosts below are ever asked, also after a redirect, always over https, and a login (the Hugging Face token) goes
to the host it is for and to no other: a download is passed on to a file server, which has no business with it."""

import urllib.error
import urllib.parse
import urllib.request
from typing import Any

# the host that is asked: where it may pass the request on to (a name that starts with a dot: any host under it)
HOSTS: dict[str, tuple[str, ...]] = {
    "huggingface.co": ("huggingface.co", ".huggingface.co", ".hf.co"),
    "api.github.com": ("api.github.com",),
}


def may_ask(url: str, hosts: tuple[str, ...]) -> bool:
    try:
        u = urllib.parse.urlsplit(url)
        host, port = (u.hostname or "").rstrip("."), u.port
    except ValueError:
        return False
    named = any(host == h or (h.startswith(".") and host.endswith(h)) for h in hosts)
    return u.scheme == "https" and named and port in (None, 443) and u.username is None


class _Checked(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: urllib.request.Request, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        first = req.origin_req_host  # stays the same over several redirects
        if not may_ask(newurl, HOSTS.get(first, ())):
            raise urllib.error.URLError(f"{first} passed the request on to a place that is not on the list")
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new and urllib.parse.urlsplit(newurl).hostname != urllib.parse.urlsplit(req.full_url).hostname:
            new.remove_header("Authorization")
        return new


def ask(url: str, headers: dict[str, Any], timeout: float) -> Any:
    """The open answer of an address on the list; the errors are those of urllib."""
    host = urllib.parse.urlsplit(url).hostname or ""
    if not may_ask(url, (host,) if host in HOSTS else ()):
        raise urllib.error.URLError(f"{host or 'this address'} is not on the list of places Hikma asks")
    return urllib.request.build_opener(_Checked).open(urllib.request.Request(url, headers=headers), timeout=timeout)
