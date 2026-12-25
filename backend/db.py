"""Shared database connection for Kain Nusantara."""
from motor.motor_asyncio import AsyncIOMotorClient
from dotenv import load_dotenv
from pathlib import Path
import os

import batas_baca
import penjaga_isian

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")

batas_baca.pasang()   # G5-D — bacaan `to_list(n)` yang terpotong selalu bertanda (log + kepala jawaban)

mongo_url = os.environ["MONGO_URL"]
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ["DB_NAME"]]

from services.pegangan import pasang  # noqa: E402 — G7-T: proses yang kehilangan kuncinya berhenti menulis

pasang(type(db["saga"]))   # lebih dulu dari penjaga isian: pegangannya diperiksa tepat sebelum tulisannya, bukan sebelum bacaan penjaga
penjaga_isian.pasang(db["penjaga"])   # G2-D — isian yang tidak tampil bagi penyimpannya tidak berubah diam-diam
