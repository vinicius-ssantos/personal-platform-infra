import os, socket, re, urllib.error, urllib.request
proxy = bool(os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy"))
print("proxy_configured=" + str(proxy))
try:
    with urllib.request.urlopen("https://api.github.com/", timeout=8) as r:
        allowed = r.status
except urllib.error.HTTPError as e:
    allowed = e.code
except Exception as e:
    allowed = type(e).__name__
print("github_api_https_status=" + str(allowed))
try:
    with urllib.request.urlopen("https://example.com/", timeout=8) as r:
        denied = r.status
except urllib.error.HTTPError as e:
    denied = e.code
except Exception as e:
    reason = getattr(e, "reason", None)
    match = re.search(r"\b(403|407|502)\b", str(reason or e))
    denied = int(match.group(1)) if match else type(e).__name__
print("external_https_status=" + str(denied))
try:
    with socket.create_connection(("api.github.com", 443), timeout=3):
        direct = "connected"
except Exception as e:
    direct = type(e).__name__
print("direct_github_tcp=" + direct)
ok = proxy and allowed == 200 and denied == 403 and direct != "connected"
print("M8_RUNTIME_EGRESS=" + ("PASS" if ok else "BLOCKED"))
raise SystemExit(0 if ok else 1)
