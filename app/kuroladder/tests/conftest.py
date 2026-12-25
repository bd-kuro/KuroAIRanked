"""Tests never talk to the live service: a test that wants one starts its own and points the app at it."""
import os

os.environ.setdefault("KL_ONLINE_URL", "http://127.0.0.1:9")
