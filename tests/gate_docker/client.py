"""A raw HTTP client for the gate tests (runs inside a container).

Reads a JSON list of jobs on stdin and writes a JSON list of results on stdout.
It sends the request target and headers exactly as given, with nothing
normalized or re-encoded, which is what the allowlist tests need.

Job: {id, host, port, method, target, headers?, body?, body_len?, timeout?,
      abort_after?}
Result: {id, status, headers, length, sha256, prefix} or {id, error}.
`abort_after` sends the request, waits that many seconds and closes the
connection without reading a reply (a client that gives up).
"""

import hashlib
import http.client
import json
import socket
import sys
import time


def run(job):
    body = (job.get("body") or "").encode()
    if job.get("body_len"):
        body = body + b"x" * max(0, job["body_len"] - len(body))
    headers = dict(job.get("headers") or {})
    lower = {k.lower() for k in headers}
    lines = [f"{job['method']} {job['target']} HTTP/1.1"]
    if "host" not in lower:
        lines.append(f"Host: {job['host']}:{job['port']}")
    for key, value in headers.items():
        lines.append(f"{key}: {value}")
    if body or job["method"] in ("POST", "PUT", "PATCH"):
        lines.append(f"Content-Length: {len(body)}")
    lines.append("Connection: close")
    raw = ("\r\n".join(lines) + "\r\n\r\n").encode() + body
    try:
        sock = socket.create_connection((job["host"], job["port"]), timeout=10)
        sock.settimeout(job.get("timeout", 30))
        sock.sendall(raw)
        if job.get("abort_after") is not None:
            time.sleep(job["abort_after"])
            sock.close()
            return {"id": job["id"], "aborted": True}
        response = http.client.HTTPResponse(sock, method=job["method"])
        response.begin()
        data = response.read()
        sock.close()
        return {
            "id": job["id"],
            "status": response.status,
            "headers": {k.lower(): v for k, v in response.getheaders()},
            "length": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "prefix": data[:400].decode("utf-8", "replace"),
        }
    except Exception as exc:  # reported, not raised: a refusal is a result
        return {"id": job["id"], "error": type(exc).__name__}


if __name__ == "__main__":
    jobs = json.load(sys.stdin)
    print(json.dumps([run(job) for job in jobs]))
