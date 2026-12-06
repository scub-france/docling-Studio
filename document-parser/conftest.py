import os

pytest_plugins = ["pytest_asyncio"]

# `TestClient` sends `Host: testserver`. The `/api` Host check is on by
# default (`infra/host_guard.py`), so the app under test must list that name
# before `main` builds it from `infra.settings`.
os.environ.setdefault("API_ALLOWED_HOSTS", "testserver")
