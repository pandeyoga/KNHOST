"""Shared database connection for Kain Nusantara."""
from motor.motor_asyncio import AsyncIOMotorClient
from dotenv import load_dotenv
from pathlib import Path
import os

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")

mongo_url = os.environ["MONGO_URL"]
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ["DB_NAME"]]

from services.pegangan import pasang  # noqa: E402 — G7-T: proses yang kehilangan kuncinya berhenti menulis

pasang(type(db["saga"]))
