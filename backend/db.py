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
penjaga_isian.pasang(db["penjaga"])   # G2-D — isian yang tidak tampil bagi penyimpannya tidak berubah diam-diam
