"""QA only (on PYTHONPATH with the fake reader): KL_QA_GSI_PORT moves the live-stats port, so a test engine does not
fight other engines on the same machine for 47816-47821."""
import os

if os.environ.get("KL_QA_GSI_PORT"):
    try:
        from kuroladder.dota import ladder as _L
        _L.GSI_PORT = int(os.environ["KL_QA_GSI_PORT"])
    except Exception:
        pass
