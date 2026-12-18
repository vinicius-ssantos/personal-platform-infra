#!/usr/bin/env python3
"""Exercise the Squid CONNECT ACL against a local, isolated proxy listener."""
import argparse
import socket
import sys


CASES = (
    ("canonical GitHub API host", "CONNECT", "api.github.com", 443, 200),
    ("case-insensitive GitHub API host", "CONNECT", "API.GITHUB.COM", 443, 200),
    ("root-qualified GitHub API host", "CONNECT", "api.github.com.", 443, 200),
    ("nested subdomain", "CONNECT", "sub.api.github.com", 443, 403),
    ("hostname suffix lookalike", "CONNECT", "api.github.com.evil.example", 443, 403),
    ("external hostname", "CONNECT", "example.com", 443, 403),
    ("non-TLS port", "CONNECT", "api.github.com", 444, 403),
    ("GitHub API IP literal", "CONNECT", "140.82.112.5", 443, 403),
    ("metadata IP", "CONNECT", "169.254.169.254", 443, 403),
    ("plain HTTP request", "GET", "api.github.com", 80, 403),
)


def proxy_status(host: str, port: int, method: str, target: str) -> int:
    with socket.create_connection((host, port), timeout=10) as conn:
        conn.settimeout(15)
        if method == "CONNECT":
            request = f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\nProxy-Connection: close\r\n\r\n"
        else:
            request = f"GET http://{target}/meta HTTP/1.1\r\nHost: {target}\r\nConnection: close\r\n\r\n"
        conn.sendall(request.encode("ascii"))
        response = bytearray()
        while b"\r\n" not in response and len(response) < 4096:
            chunk = conn.recv(512)
            if not chunk:
                break
            response.extend(chunk)
        first_line = bytes(response).split(b"\r\n", 1)[0].decode("ascii", "replace")
        fields = first_line.split()
        if len(fields) < 2 or not fields[1].isdigit():
            raise ValueError(f"proxy returned an invalid status line: {first_line!r}")
        return int(fields[1])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proxy-host", default="127.0.0.1")
    parser.add_argument("--proxy-port", type=int, default=13128)
    args = parser.parse_args()

    failures = 0
    for name, method, host, port, expected in CASES:
        target = f"{host}:{port}"
        actual = proxy_status(args.proxy_host, args.proxy_port, method, target)
        passed = actual == expected
        print(f"{'PASS' if passed else 'FAIL'} {name}: CONNECT/status {actual}, expected {expected}")
        failures += not passed
    print(f"M8_SQUID_ACL_RUNTIME={'PASS' if not failures else 'FAIL'} cases={len(CASES)}")
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(main())
