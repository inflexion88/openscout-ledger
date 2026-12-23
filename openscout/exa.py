"""Small, bounded Exa REST client. Keys never enter the ledger."""
import json
import os
import urllib.error
import urllib.request


class ExaClient:
    def __init__(self, key=None):
        self.key = key or os.getenv("EXA_API_KEY")
        if not self.key:
            raise ValueError("Set EXA_API_KEY in your environment to use live discovery.")

    def _post(self, endpoint, payload):
        req = urllib.request.Request(
            "https://api.exa.ai/" + endpoint,
            data=json.dumps(payload).encode(),
            headers={"x-api-key": self.key, "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as response:
                data = json.load(response)
        except urllib.error.HTTPError as exc:
            # Don't print raw provider errors, headers, or credentials.
            raise RuntimeError(f"Exa returned HTTP {exc.code}; no automatic paid retry.") from None
        except (urllib.error.URLError, TimeoutError) as exc:
            raise RuntimeError("Exa request failed or timed out; try again explicitly.") from None
        if not isinstance(data.get("results"), list):
            raise RuntimeError("Exa response did not contain a results list.")
        return data

    def search(self, query, limit):
        return self._post("search", {
            "query": query, "type": "auto", "numResults": limit,
            "contents": {"text": {"maxCharacters": 12000}, "highlights": True},
        })

    def contents(self, urls):
        return self._post("contents", {
            "urls": urls, "text": {"maxCharacters": 12000},
            "maxAgeHours": 0,
        })
