"""G2-D (c7-6; keputusan pemilik M9 b) — isian TERSIMPAN `kas.pd_terbuka_maks` di lapisan PT yang kini tidak dibaca.

    python scripts/blueprint/lapor_pd_terbuka_grup.py      # lapor saja; skrip ini tidak pernah menulis apa pun

Sejak G2-D batas PD terbuka per orang adalah satu angka GRUP (dihitung gabungan semua PT): kunci hanya berlapis grup
dan pembacanya (`cash_advance_service.batas_pd_terbuka`) membaca nilai grup. Isian lapisan PT yang mungkin tersimpan di
VPS (baris `config_values` scope `entity`, atau dokumen lama `system_settings{scope: <PT>}.kas.pd_terbuka_maks`) tidak
lagi berefek. Laporan ini menyebut isian itu beserta nilai grup yang berlaku, supaya pemilik bisa memutuskan angka grup
(H3: mengubah data nyata = keputusan pemilik; ubah lewat Pusat Pengaturan, bukan skrip). Dijalankan di dalam container
backend (butuh `backend/.env`).
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

KUNCI = "kas.pd_terbuka_maks"


async def lapor() -> Dict[str, Any]:
    """→ `{"nilai_grup", "isian_pt": [{entity_id, sumber, nilai}]}`. Hanya membaca."""
    from db import db
    from services import config_resolver as resolver
    grup = await resolver.value_of(KUNCI, {})
    isian: List[Dict[str, Any]] = []
    terakhir: Dict[str, Dict[str, Any]] = {}
    async for row in db[resolver.COLL].find({"key": KUNCI, "scope_type": "entity"}, {"_id": 0}):
        if row.get("cancelled_at"):
            continue
        sid = str(row.get("scope_id") or "")
        if sid not in terakhir or resolver.urutan_baris(row) >= resolver.urutan_baris(terakhir[sid]):
            terakhir[sid] = row
    for sid, row in sorted(terakhir.items()):
        if not row.get("cleared"):
            isian.append({"entity_id": sid, "sumber": "config_values", "nilai": row.get("value")})
    async for doc in db.system_settings.find({"kas.pd_terbuka_maks": {"$exists": True},
                                              "scope": {"$nin": ["global", "hr", "uom", "lot", "makloon",
                                                                 "receiving", "integrations", "__migrations__"]}},
                                             {"_id": 0, "scope": 1, "kas": 1}):
        isian.append({"entity_id": doc.get("scope"), "sumber": "system_settings (lama)",
                      "nilai": (doc.get("kas") or {}).get("pd_terbuka_maks")})
    return {"nilai_grup": grup, "isian_pt": isian}


def main() -> int:
    hasil = asyncio.run(lapor())
    print(json.dumps(hasil, ensure_ascii=False, indent=2, default=str))
    if hasil["isian_pt"]:
        print(f"\n{len(hasil['isian_pt'])} isian PT tidak lagi dibaca; nilai grup yang berlaku = {hasil['nilai_grup']}.")
    else:
        print("\nTidak ada isian PT tersimpan: tidak ada yang berubah bagi PT mana pun.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
