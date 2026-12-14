import asyncio
import os
import tempfile

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="otz-test-"))
os.environ["TELEGRAM_BOT_TOKEN"] = ""
os.environ["OPENROUTER_API_KEY"] = "test-key"
os.environ["EXAMPLE_BRANCH_ID"] = ""


def run(coro):
    return asyncio.run(coro)
