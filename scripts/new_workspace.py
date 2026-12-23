"""Create a workspace with a throwaway owner and print an API key for it.

    python scripts/new_workspace.py http://localhost:3000

For tests and demonstrations. Real accounts are created in the browser.
"""

from __future__ import annotations

import http.cookiejar
import json
import secrets
import sys
import urllib.request


def main(url: str) -> None:
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def post(path: str, body: dict[str, str]) -> dict[str, str]:
        request = urllib.request.Request(
            f"{url.rstrip('/')}/api/v1{path}",
            json.dumps(body).encode(),
            {"Content-Type": "application/json", "X-DataSentinel-Client": "script"},
        )
        with opener.open(request, timeout=30) as response:
            return json.load(response)

    tag = secrets.token_hex(6)
    post("/auth/register", {"name": "Automation", "email": f"automation-{tag}@example.com",
                            "password": secrets.token_urlsafe(24), "workspace": f"automation-{tag}"})  # fmt: skip
    print(post("/api-keys", {"name": "automation", "role": "editor"})["key"])


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3000")
