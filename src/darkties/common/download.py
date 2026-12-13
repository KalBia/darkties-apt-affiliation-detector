"""HTTP download with retries, shared by the acquisition modules."""

import time
import urllib.request

USER_AGENT = {"User-Agent": "research-client"}


def fetch(url, timeout=300, attempts=4, backoff=10):
    """Bytes of `url`; on an error waits backoff·k seconds before attempt k+1, raises RuntimeError after `attempts`."""
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=USER_AGENT), timeout=timeout) as r:
                return r.read()
        except Exception as e:
            print(f"   error ({attempt + 1}/{attempts}): {e}", flush=True)
            time.sleep(backoff * (attempt + 1))
    raise RuntimeError(f"could not download {url}")
