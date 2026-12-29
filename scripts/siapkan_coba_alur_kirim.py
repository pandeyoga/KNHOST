#!/usr/bin/env python3
"""Siapkan data contoh untuk mencoba barang pesanan dari rak sampai toko (`docs/panduan/COBA_ALUR_KIRIM.md`), supaya bisa langsung mulai dari sales.

    docker compose -f docker-compose.dev.yml exec backend python /app/scripts/siapkan_coba_alur_kirim.py               # lihat dulu, tidak menulis
    docker compose -f docker-compose.dev.yml exec backend python /app/scripts/siapkan_coba_alur_kirim.py --jalankan    # siapkan
    docker compose -f docker-compose.dev.yml exec backend python /app/scripts/siapkan_coba_alur_kirim.py --bereskan --jalankan    # kembalikan

Yang disiapkan: tiga staf gudang Rancamalang dan satu sopir, Mode latihan RFID, gerbang Soreang beserta alatnya, satu ekspedisi, dan tag latihan untuk
roll barang yang dipakai panduannya. Semua tulisan lewat alamat yang sama dengan layarnya (`/api/...`, sebagai admin contoh), jadi izin, pemeriksaan, dan
riwayatnya sama. Basis data hanya dibaca. Aman diulang: yang sudah ada dilewati.

Hanya berjalan di data contoh: server bermode data contoh (`KN_DEMO_DATA=true`), akun-akunnya bertanda `demo_batch` data contoh, dan alamatnya di komputer
ini. Keadaan sebelumnya dicatat di folder unggahan, dipakai `--bereskan`.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Mapping, Optional, Tuple
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from scripts.demo_api import BATCH, DEMO_PASSWORD, ApiError, Session  # noqa: E402

DOMAIN = "@kainnusantara.id"
PT = {"KSC": "Sukacita", "KANDA": "Kanda Fabric", "CST": "Cipta Sandang"}      # awalan nomor dokumennya; id PT ketiga berbeda di tiap pemulihan data contoh
KSC, KANDA, CST = PT
AKUN: Tuple[Tuple[str, str, str, str], ...] = (      # (alamat masuk, nama, peran, kode gudang tugasnya)
    ("staf.woven", "Staf Woven Coba", "warehouse", "RCM-WOVEN"),
    ("staf.knitting", "Staf Knitting Coba", "warehouse", "RCM-KNITTING"),
    ("staf.transit", "Staf Transit Coba", "warehouse", "RCM-TRANSIT"),
    ("sopir.coba", "Sopir Coba", "driver", ""))
AKUN_PANDUAN = ("sales.cst", "salesadmin.cst", "sales.kanda", "salesadmin.kanda", "whadmin", "warehouse.soreang", "warehouse.rancamalang", "finance")
BARANG = (("BANGKOK TWILL 13 ", CST, "RCM-WOVEN"), ("CLARYN KNIT 07 ", CST, "RCM-KNITTING"), ("MICROFLEX HITAM ", KANDA, "SRG-01"), ("PFP Woven Katun Poplin", KANDA, "SRG-01"))
SIMULASI = "wms.rfid_simulation"
ALASAN = "Mencoba alur kirim dengan data contoh"
GERBANG = "SRG-01"
NAMA_GERBANG = "Gerbang utama (coba)"
EKSPEDISI = {"nama": "Ekspedisi Contoh", "layanan": [{"nama": "Reguler", "perkiraan_hari": "3 hari"}], "catatan": "Untuk mencoba alur kirim."}

PULIHKAN = "Pulihkan dulu data contohnya: bash scripts/dev_restore_demo.sh"

Langkah = Tuple[str, Optional[Callable[[], Awaitable[Any]]]]      # (kalimat, pekerjaannya); None = sudah begitu, tidak ada yang ditulis


# ── pengaman ─────────────────────────────────────────────────────────────────────
async def sebab_ditolak(db: Any, env: Mapping[str, str], alamat: str) -> List[str]:
    """Sebab skrip ini tidak boleh berjalan di sini ([] = data contoh)."""
    sebab = []
    if str(env.get("KN_DEMO_DATA") or "").strip().lower() not in ("1", "true", "yes"):
        sebab.append("servernya tidak bermode data contoh (KN_DEMO_DATA)")
    if (urlsplit(alamat).hostname or "") not in ("localhost", "127.0.0.1", "::1", "backend"):
        sebab.append(f"alamatnya bukan komputer ini ({urlsplit(alamat).hostname})")
    ada = {u["email"]: u.get("demo_batch") async for u in db.users.find({"email": {"$in": [a + DOMAIN for a in AKUN_PANDUAN]}}, {"_id": 0, "email": 1, "demo_batch": 1})}
    bukan = [a for a in AKUN_PANDUAN if ada.get(a + DOMAIN) != BATCH]
    if bukan:
        sebab.append(f"akun contohnya tidak ada atau tidak bertanda data contoh: {', '.join(bukan)}")
    return sebab


async def basis_data_sama(db: Any, u: Session) -> bool:
    """Server yang menjawab memang memakai basis data yang baru diperiksa: sesi masuknya tertulis di sini."""
    return bool(await db.sessions.find_one({"token": u.token, "user_id": u.user["id"]}, {"_id": 1}))


class Admin(Session):
    """Sesi admin contoh. `entity` disebut dengan awalan dokumennya (KSC, KANDA, CST); `pt` = {awalan: id}."""
    pt: Dict[str, str] = {}

    async def call(self, method: str, path: str, json: Any = None, entity: str = "", params: Optional[Dict[str, Any]] = None) -> Any:
        return await super().call(method, path, json=json, entity=self.pt.get(entity, entity), params=params)


async def muat_pt(db: Any) -> Dict[str, str]:
    ada = {e["doc_prefix"]: e["id"] async for e in db.business_entities.find({"doc_prefix": {"$in": list(PT)}}, {"_id": 0, "id": 1, "doc_prefix": 1})}
    if len(ada) != len(PT):
        raise SystemExit(f"PT {', '.join(PT[k] for k in PT if k not in ada)} tidak ada. {PULIHKAN}")
    return {k: ada[k] for k in PT}


# ── keadaan sebelum disiapkan ────────────────────────────────────────────────
def berkas_catatan() -> Path:
    from services.storage_service import STORAGE_DIR
    return Path(STORAGE_DIR) / "siapkan_coba_alur_kirim.json"


async def baca_catatan(db: Any, berkas: Path) -> Dict[str, Any]:
    """Catatan milik basis data ini. Data contoh yang dipulihkan ulang = basis data baru, jadi catatan lamanya tidak dipakai."""
    admin = await db.users.find_one({"email": "admin" + DOMAIN}, {"_id": 0, "created_at": 1}) or {}
    tanda = f"{getattr(db, 'name', '')}|{admin.get('created_at')}"
    try:
        c = json.loads(berkas.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        c = {}
    return c if c.get("tanda") == tanda else {"tanda": tanda, "sebelum": {}, "tag": []}


def simpan_catatan(berkas: Path, c: Dict[str, Any]) -> None:
    berkas.parent.mkdir(parents=True, exist_ok=True)
    berkas.write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")


# ── menyiapkan ───────────────────────────────────────────────────────────────
async def _gudang(db: Any) -> Dict[str, Dict[str, Any]]:
    g = {w["code"]: w async for w in db.warehouses.find({"code": {"$in": ["RCM-WOVEN", "RCM-KNITTING", "RCM-TRANSIT", GERBANG]}}, {"_id": 0, "id": 1, "code": 1, "name": 1, "site_id": 1, "gate_config": 1})}
    kurang = [k for k in ("RCM-WOVEN", "RCM-KNITTING", "RCM-TRANSIT", GERBANG) if k not in g]
    if kurang:
        raise SystemExit(f"Gudang {', '.join(kurang)} tidak ada. {PULIHKAN}")
    return g


async def _nilai_simulasi(u: Admin, db: Any) -> Dict[str, Any]:
    """{lapisan: nilai tersimpan} untuk semua PT dan tiap PT; lapisan yang tidak menyimpan nilai tidak disebut."""
    from services.config_resolver import value_of
    grup = await db.config_values.find_one({"key": SIMULASI, "scope_type": "global", "effective_to": {"$in": ["", None]}}, {"_id": 0, "value": 1}, sort=[("created_at", -1)])
    return {"grup": None if grup is None else grup.get("value"), "berlaku": {pt: bool(await value_of(SIMULASI, {"entity_id": i})) for pt, i in u.pt.items()}}


async def rencana_akun(u: Admin, db: Any, gudang: Dict[str, Dict[str, Any]]) -> List[Langkah]:
    out: List[Langkah] = []
    for nama_masuk, nama, peran, kode in AKUN:
        email, g = nama_masuk + DOMAIN, gudang.get(kode) or {}
        tugas = {"location_site_ids": [g["site_id"]] if g else [], "location_warehouse_ids": [g["id"]] if g else []}
        mau = {"role": peran, "allowed_entity_ids": list(u.pt.values()), "home_entity_id": u.pt[CST], **tugas}
        ada = await db.users.find_one({"email": email}, {"_id": 0, "password_hash": 0})
        sebut = f"Akun {email}: {'Sopir' if peran == 'driver' else 'staf gudang'}{', ' + g['name'] if g else ''}, tiga PT"
        if not ada:
            isi = {"name": nama, "email": email, "password": DEMO_PASSWORD, **mau}
            out.append((sebut, lambda isi=isi: u.post("/users", isi, CST)))
            continue
        beda = {k: v for k, v in mau.items() if (sorted(ada.get(k) or []) if isinstance(v, list) else ada.get(k)) != (sorted(v) if isinstance(v, list) else v)}
        if ada.get("status") != "active":
            out.append((sebut + ", diaktifkan lagi", lambda i=ada["id"]: u.post(f"/users/{i}/reactivate", {}, CST)))
        if beda:
            out.append((sebut + ", tugasnya dibetulkan", lambda i=ada["id"], b=beda: u.patch(f"/users/{i}", {"data": b}, CST)))
        if ada.get("status") == "active" and not beda:
            out.append((sebut, None))
    return out


async def rencana_simulasi(u: Admin, db: Any, c: Dict[str, Any]) -> List[Langkah]:
    kini = await _nilai_simulasi(u, db)
    c["sebelum"].setdefault("simulasi", kini["grup"])
    sebut = "Mode latihan RFID menyala untuk semua PT"
    if all(kini["berlaku"].values()):
        return [(sebut, None)]
    return [(sebut, lambda: u.put("/config/values", {"items": [{"key": SIMULASI, "value": True, "scope_type": "global", "reason": ALASAN}]}, CST))]


async def rencana_gerbang(u: Admin, db: Any, gudang: Dict[str, Dict[str, Any]], c: Dict[str, Any]) -> List[Langkah]:
    g, out, alat = gudang[GERBANG], [], {}
    for arah, sebut in (("in", "masuk"), ("out", "keluar")):
        alat[arah] = await db.rfid_devices.find_one({"warehouse_id": g["id"], "type": "gate", "direction": arah}, {"_id": 0, "id": 1, "code": 1, "test_device": 1, "status": 1}, sort=[("created_at", 1)])
        if not alat[arah]:
            isi = {"code": f"GATE-{GERBANG}-{arah.upper()}", "name": f"Gate {sebut.capitalize()} {g['name']}", "type": "gate", "direction": arah, "warehouse_id": g["id"], "location": "Pintu utama"}

            async def buat(isi: Dict[str, Any] = isi, arah: str = arah) -> None:
                alat[arah] = await u.post("/rfid/devices", isi, KANDA)
            out.append((f"Alat pintu {sebut} {g['name']}", buat))
    keluar = alat["out"] or {}
    c["sebelum"].setdefault("alat", {"test_device": bool(keluar.get("test_device")), "status": keluar.get("status") or "offline"})
    sebut = f"Alat pintu keluar {g['name']} bisa dipakai Coba baca"
    if keluar.get("test_device") and keluar.get("status") == "online":
        out.append((sebut, None))
    else:
        async def nyalakan() -> None:
            await u.patch(f"/rfid/devices/{alat['out']['id']}", {"test_device": True}, KANDA)
            await u.patch(f"/rfid/devices/{alat['out']['id']}", {"status": "online"}, KANDA)
        out.append((sebut, nyalakan))
    gate = g.get("gate_config") or {}
    sebut = f"Gerbang {g['name']}: surat jalannya terbit dulu, baru barangnya lewat pintu"
    if gate.get("has_gate") and gate.get("confirm_mode") == "gate" and any(p.get("out_device_id") for p in gate.get("pairs") or []):
        out.append((sebut, None))
    else:
        c["sebelum"].setdefault("gerbang", gate)

        async def pasang() -> None:
            pasangan = {"name": NAMA_GERBANG, "in_device_id": alat["in"]["id"], "out_device_id": alat["out"]["id"], "layout": "terpisah"}
            await u.patch(f"/warehouses/{g['id']}", {"data": {"gate_config": {**gate, "has_gate": True, "confirm_mode": "gate", "pairs": [*(gate.get("pairs") or []), pasangan]}}}, KANDA)
        out.append((sebut, pasang))
    return out


async def rencana_ekspedisi(u: Admin, db: Any) -> List[Langkah]:
    if await db.ekspedisi.find_one({"aktif": True}, {"_id": 1}):
        return [("Ada ekspedisi yang bisa dipilih", None)]
    lama = await db.ekspedisi.find_one({"nama_kunci": EKSPEDISI["nama"].lower()}, {"_id": 0, "id": 1})
    if lama:
        return [(f"{EKSPEDISI['nama']}, diaktifkan lagi", lambda: u.patch(f"/logistics/ekspedisi/{lama['id']}", {**EKSPEDISI, "aktif": True}, CST))]
    return [(f"{EKSPEDISI['nama']}, layanan Reguler", lambda: u.post("/logistics/ekspedisi", EKSPEDISI, CST))]


async def rencana_tag(u: Admin, db: Any, c: Dict[str, Any]) -> List[Langkah]:
    import re
    out: List[Langkah] = []
    gudang = {w["code"]: w async for w in db.warehouses.find({}, {"_id": 0, "id": 1, "code": 1, "name": 1})}
    for nama, pt, kode in BARANG:
        barang = [p["id"] async for p in db.products.find({"name": {"$regex": f"^{re.escape(nama)}"}}, {"_id": 0, "id": 1})]
        rolls = await db.inventory_rolls.find({"product_id": {"$in": barang}, "warehouse_id": gudang[kode]["id"], "owner_entity_id": u.pt[pt], "status": "available", "length_remaining": {"$gt": 0}},
                                              {"_id": 0, "id": 1, "roll_no": 1, "rfid_tag_id": 1}).sort("roll_no", 1).to_list(None)
        if not rolls:
            raise SystemExit(f"{nama.strip()} milik {PT[pt]} tidak ada di {gudang[kode]['name']}. {PULIHKAN}")
        belum = [r for r in rolls if not r.get("rfid_tag_id")]
        sebut = f"Tag latihan {nama.strip()} ({PT[pt]}, {gudang[kode]['name']})"
        if not belum:
            out.append((f"{sebut}: {len(rolls)} roll", None))
            continue

        async def pasang(belum: List[Dict[str, Any]] = belum, pt: str = pt) -> None:
            for r in belum:
                t = await u.post("/rfid/tags/encode", {"roll_id": r["id"]}, pt)
                c["tag"].append(t["id"])
        out.append((f"{sebut}: {len(belum)} roll", pasang))
    return out


async def rencana_siap(u: Admin, db: Any, c: Dict[str, Any]) -> List[Tuple[str, List[Langkah]]]:
    g = await _gudang(db)
    return [("Akun", await rencana_akun(u, db, g)), ("Mode latihan", await rencana_simulasi(u, db, c)), ("Gerbang Soreang", await rencana_gerbang(u, db, g, c)),
            ("Ekspedisi", await rencana_ekspedisi(u, db)), ("Tag latihan", await rencana_tag(u, db, c))]


# ── mengembalikan ────────────────────────────────────────────────────────────
async def rencana_beres(u: Admin, db: Any, c: Dict[str, Any]) -> List[Tuple[str, List[Langkah]]]:
    g, lama = (await _gudang(db))[GERBANG], c["sebelum"]
    akun: List[Langkah] = []
    async for x in db.users.find({"email": {"$in": [a[0] + DOMAIN for a in AKUN]}}, {"_id": 0, "id": 1, "email": 1, "status": 1}):
        akun.append((f"Akun {x['email']} dinonaktifkan", None if x.get("status") != "active" else (lambda i=x["id"]: u.call("DELETE", f"/users/{i}", entity=CST))))
    kini = await _nilai_simulasi(u, db)
    simulasi: Langkah = ("Mode latihan RFID seperti semula", None)
    if bool(kini["grup"]) and not lama.get("simulasi"):
        simulasi = ("Mode latihan RFID dimatikan lagi", lambda: u.post("/config/values/reset", {"key": SIMULASI, "scope_type": "global", "reason": ALASAN + ", selesai"}, CST))
    gate, gerbang = g.get("gate_config") or {}, []
    if any(p.get("name") == NAMA_GERBANG for p in gate.get("pairs") or []):
        balik = {**(lama.get("gerbang") or gate), "pairs": [p for p in gate["pairs"] if p.get("name") != NAMA_GERBANG]}
        gerbang.append((f"Gerbang {g['name']} dilepas", lambda: u.patch(f"/warehouses/{g['id']}", {"data": {"gate_config": balik}}, KANDA)))
    alat = await db.rfid_devices.find_one({"warehouse_id": g["id"], "type": "gate", "direction": "out"}, {"_id": 0, "id": 1, "test_device": 1, "status": 1}, sort=[("created_at", 1)])
    sebelum = lama.get("alat") or {"test_device": False, "status": "offline"}
    if alat and (bool(alat.get("test_device")), alat.get("status")) != (sebelum["test_device"], sebelum["status"]):
        async def matikan() -> None:
            await u.patch(f"/rfid/devices/{alat['id']}", {"status": sebelum["status"]}, KANDA)
            await u.patch(f"/rfid/devices/{alat['id']}", {"test_device": sebelum["test_device"]}, KANDA)
        gerbang.append((f"Alat pintu keluar {g['name']} seperti semula", matikan))
    eks = await db.ekspedisi.find_one({"nama_kunci": EKSPEDISI["nama"].lower(), "aktif": True}, {"_id": 0, "id": 1})
    tag = await db.rfid_tags.find({"id": {"$in": c["tag"]}, "status": "active"}, {"_id": 0, "id": 1, "roll_id": 1, "owner_entity_id": 1}).to_list(None)
    bebas = {r["id"] async for r in db.inventory_rolls.find({"id": {"$in": [t["roll_id"] for t in tag]}, "status": "available"}, {"_id": 0, "id": 1})}
    copot = [t for t in tag if t["roll_id"] in bebas]

    async def lepas_tag() -> None:
        for t in copot:
            await u.call("DELETE", f"/rfid/tags/{t['id']}", entity=t["owner_entity_id"])
    return [("Akun", akun), ("Gerbang Soreang", gerbang), ("Mode latihan", [simulasi]),
            ("Ekspedisi", [(f"{EKSPEDISI['nama']} dinonaktifkan", lambda: u.patch(f"/logistics/ekspedisi/{eks['id']}", {**EKSPEDISI, "aktif": False}, CST))] if eks else []),
            ("Tag latihan", [(f"Tag latihan dicabut dari {len(copot)} roll yang belum dipakai", lepas_tag)] if copot else [])]


# ── menjalankan ──────────────────────────────────────────────────────────────
async def kerjakan(bagian: List[Tuple[str, List[Langkah]]], tulis: bool, cetak: Callable[[str], None] = print) -> Tuple[int, List[str]]:
    """Menampilkan semua langkah; dengan `tulis` sekaligus mengerjakannya. → (banyaknya perubahan, yang gagal). Yang gagal tidak menghentikan sisanya."""
    n, gagal = 0, []
    for judul, langkah in bagian:
        cetak(f"\n{judul}")
        for kalimat, kerja in langkah or [("Tidak ada yang perlu dikerjakan", None)]:
            if kerja is None:
                cetak(f"  sudah   {kalimat}")
                continue
            n += 1
            if not tulis:
                cetak(f"  akan    {kalimat}")
                continue
            try:
                await kerja()
                cetak(f"  selesai {kalimat}")
            except ApiError as e:
                gagal.append(kalimat)
                cetak(f"  GAGAL   {kalimat}: {e.detail.get('message') if isinstance(e.detail, dict) else e.detail}")
    return n, gagal


async def pastikan_bisa_masuk(client: Any, u: Session, db: Any) -> List[str]:
    """Keempat akun memang bisa masuk dengan sandi contoh; yang sandinya pernah diganti disetel lagi. → yang tetap tidak bisa."""
    async def masuk(email: str) -> bool:
        client.cookies.clear()
        r = await client.post("/api/auth/login", json={"email": email, "password": DEMO_PASSWORD})
        client.cookies.clear()
        return r.status_code == 200
    tidak = []
    for a in AKUN:
        email = a[0] + DOMAIN
        if await masuk(email):
            continue
        x = await db.users.find_one({"email": email}, {"_id": 0, "id": 1})
        if x:
            await u.post(f"/users/{x['id']}/reset-password", {"new_password": DEMO_PASSWORD}, CST)
        if not x or not await masuk(email):
            tidak.append(email)
    return tidak


async def main() -> int:
    a = argparse.ArgumentParser(description="Siapkan data contoh untuk mencoba alur kirim (docs/panduan/COBA_ALUR_KIRIM.md).")
    a.add_argument("--jalankan", action="store_true", help="benar-benar menulis; tanpa ini hanya menampilkan rencananya")
    a.add_argument("--bereskan", action="store_true", help="kembalikan pengaturannya dan nonaktifkan akunnya")
    a.add_argument("--alamat", default=os.environ.get("KN_ALAMAT", "http://localhost:8001"), help="alamat server di komputer ini (bawaan http://localhost:8001)")
    p = a.parse_args()
    import httpx
    from db import db
    sebab = await sebab_ditolak(db, os.environ, p.alamat)
    if sebab:
        print("Tidak dijalankan, ini bukan data contoh:")
        print("\n".join(f"  - {s}" for s in sebab))
        return 2
    berkas = berkas_catatan()
    async with httpx.AsyncClient(base_url=p.alamat.rstrip("/"), timeout=120, trust_env=False) as client:
        try:
            r = await client.post("/api/auth/login", json={"email": "admin" + DOMAIN, "password": DEMO_PASSWORD})
        except httpx.HTTPError:
            print(f"Server di {p.alamat} tidak menjawab. Nyalakan dulu: docker compose -f docker-compose.dev.yml up -d")
            return 2
        if r.status_code != 200:
            print("Tidak dijalankan: admin contoh tidak bisa masuk dengan sandi contoh, jadi ini bukan data contoh yang utuh.")
            return 2
        u = Admin(client, r.json()["token"], r.json()["user"])
        if not await basis_data_sama(db, u):
            print("Tidak dijalankan: server itu memakai basis data lain dari yang diperiksa skrip ini.")
            return 2
        u.pt = await muat_pt(db)
        c = await baca_catatan(db, berkas)
        bagian = await (rencana_beres if p.bereskan else rencana_siap)(u, db, c)
        if p.jalankan and not p.bereskan:
            simpan_catatan(berkas, c)      # sebelum menulis apa pun, supaya selalu bisa dikembalikan
        n, gagal = await kerjakan(bagian, p.jalankan)
        if p.jalankan and not p.bereskan:
            simpan_catatan(berkas, c)
            gagal += [f"{e} belum bisa masuk" for e in await pastikan_bisa_masuk(client, u, db)]
        elif p.jalankan and not gagal:
            berkas.unlink(missing_ok=True)
    if not p.jalankan:
        print(f"\n{n} perubahan. Belum ada yang ditulis; tambahkan --jalankan untuk mengerjakannya." if n else "\nTidak ada yang perlu diubah.")
        return 0
    if gagal:
        print(f"\n{len(gagal)} belum berhasil: {'; '.join(gagal)}. Jalankan sekali lagi.")
        return 1
    print("\nSudah dikembalikan." if p.bereskan else "\nSiap dicoba. Sandinya sama dengan akun contoh lain. Mulai dari docs/panduan/COBA_ALUR_KIRIM.md, bagian A.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
