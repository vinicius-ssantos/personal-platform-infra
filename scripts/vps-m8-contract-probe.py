"""Read-only M8 loopback contract probe; no OAuth token issuance or tools/call."""
import argparse
import hashlib
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid

MAX_BODY = 2 * 1024 * 1024
VERSION = "2024-11-05"


class ContractError(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise ContractError(reason)


def origin(url):
    u = urllib.parse.urlsplit(url)
    require(u.scheme == "https" and u.hostname and not u.username
            and not u.password and not u.query and not u.fragment,
            "invalid HTTPS OAuth URL")
    return u.scheme, u.hostname, u.port or 443


def discovery(doc, issuer):
    require(isinstance(doc, dict) and doc.get("issuer") == issuer,
            "issuer mismatch")
    expected = origin(issuer)
    for key in ("authorization_endpoint", "token_endpoint"):
        require(isinstance(doc.get(key), str) and origin(doc[key]) == expected,
                "OAuth endpoint origin mismatch")
    require("S256" in doc.get("code_challenge_methods_supported", []),
            "PKCE S256 missing")
    require("code" in doc.get("response_types_supported", []),
            "authorization code response missing")
    require("authorization_code" in doc.get("grant_types_supported", []),
            "authorization code grant missing")
    require("refresh_token" in doc.get("grant_types_supported", []),
            "refresh token grant missing")
    require("offline_access" in doc.get("scopes_supported", []),
            "offline_access scope missing")
    require("none" in doc.get("token_endpoint_auth_methods_supported", []),
            "public OAuth client unsupported")


def decode_rpc(body, media_type, expected_id):
    media_type = media_type.split(";", 1)[0].strip().lower()
    if media_type == "application/json":
        messages = [json.loads(body)]
    elif media_type == "text/event-stream":
        messages = []
        for event in body.replace(b"\r\n", b"\n").split(b"\n\n"):
            data = [line[5:].lstrip(b" ") for line in event.split(b"\n")
                    if line.startswith(b"data:")]
            if data:
                messages.append(json.loads(b"\n".join(data)))
    else:
        raise ContractError("unexpected response media type")
    require(all(isinstance(m, dict) and m.get("jsonrpc") == "2.0"
                for m in messages), "invalid JSON-RPC message")
    replies = [m for m in messages if "id" in m]
    require(len(replies) == 1 and type(replies[0]["id"]) is type(expected_id)
            and replies[0]["id"] == expected_id, "response ID mismatch")
    require("error" not in replies[0] and isinstance(replies[0].get("result"), dict),
            "JSON-RPC call failed")
    return replies[0]["result"]


def catalog_fingerprint(result, expected_names):
    tools = result.get("tools")
    require(isinstance(tools, list) and not result.get("nextCursor"),
            "catalog incomplete or paginated")
    names = set()
    for tool in tools:
        require(isinstance(tool, dict) and isinstance(tool.get("name"), str)
                and bool(tool["name"]) and isinstance(tool.get("inputSchema"), dict)
                and tool["inputSchema"].get("type") == "object",
                "malformed tool schema")
        require(tool["name"] not in names, "duplicate tool")
        names.add(tool["name"])
    require(names == set(expected_names), "unexpected catalog names")
    canonical = json.dumps(sorted(tools, key=lambda t: t["name"]),
                           sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Probe:
    def __init__(self, base):
        u = urllib.parse.urlsplit(base)
        require(u.scheme == "http" and u.hostname in {"127.0.0.1", "::1"}
                and u.port and not u.username and not u.password
                and u.path in ("", "/") and not u.query and not u.fragment,
                "only explicit HTTP loopback origin allowed")
        self.base = base.rstrip("/")
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), NoRedirect())

    def request(self, path, payload=None, token=None, session=None):
        headers = {"Accept": "application/json, text/event-stream"}
        if token is not None:
            require(isinstance(token, str) and 0 < len(token) <= 8192
                    and all(33 <= ord(ch) <= 126 for ch in token), "invalid test token")
            headers["Authorization"] = "Bearer " + token
        if session is not None:
            require(isinstance(session, str) and 0 < len(session) <= 256
                    and all(33 <= ord(ch) <= 126 for ch in session), "invalid session ID")
            headers["Mcp-Session-Id"] = session
        data = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            headers["MCP-Protocol-Version"] = VERSION
            data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(self.base + path, data=data, headers=headers)
        try:
            response = self.opener.open(request, timeout=5)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            body = response.read(MAX_BODY + 1)
            require(len(body) <= MAX_BODY, "response too large")
            return response.status, response.headers, body

    def rpc(self, method, request_id=None, params=None, token=None, session=None):
        payload = {"jsonrpc": "2.0", "method": method}
        if request_id is not None:
            payload["id"] = request_id
        if params is not None:
            payload["params"] = params
        return self.request("/mcp", payload, token, session)


def run(base, issuer, token, expected_names):
    require(token and expected_names and len(set(expected_names)) == len(expected_names),
            "explicit synthetic credential and expected tool names required")
    probe = Probe(base)
    status, headers, body = probe.request("/.well-known/oauth-authorization-server")
    require(status == 200 and headers.get_content_type() == "application/json",
            "OAuth discovery failed")
    discovery(json.loads(body), issuer)
    for invalid in (None, "m8-invalid-" + uuid.uuid4().hex):
        status, _, _ = probe.rpc("tools/list", 1, token=invalid)
        require(status in (401, 403), "unauthorized request not rejected")
    status, headers, body = probe.rpc(
        "initialize", 2, {"protocolVersion": VERSION, "capabilities": {},
                          "clientInfo": {"name": "m8-probe", "version": "1"}},
        token=token)
    require(status == 200, "initialize HTTP failure")
    init = decode_rpc(body, headers.get_content_type(), 2)
    require(init.get("protocolVersion") == VERSION
            and isinstance(init.get("serverInfo"), dict)
            and isinstance(init.get("capabilities"), dict)
            and "tools" in init["capabilities"], "initialize contract mismatch")
    session = headers.get("Mcp-Session-Id")
    status, _, body = probe.rpc("notifications/initialized", token=token, session=session)
    require(status == 202 and not body, "initialized notification mismatch")
    status, headers, body = probe.rpc("tools/list", 3, token=token, session=session)
    require(status == 200, "tools/list HTTP failure")
    result = decode_rpc(body, headers.get_content_type(), 3)
    return catalog_fingerprint(result, expected_names)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True)
    parser.add_argument("--issuer", required=True)
    parser.add_argument("--tool", action="append", required=True)
    args = parser.parse_args()
    try:
        digest = run(args.base, args.issuer, os.environ.get("M8_SYNTHETIC_TOKEN"), args.tool)
    except (ValueError, TypeError, KeyError, OSError, urllib.error.URLError):
        print("M8_CONTRACT=BLOCKED", file=sys.stderr)
        return 1
    print("M8_CONTRACT=PASS_READ_ONLY catalog_sha256=" + digest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
