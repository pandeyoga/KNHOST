"""G6-D T9 (kartu pihak Bagian 4, E8) — ID pihak untuk jurnal LAMA (sebelum pintu posting mencap pihak per baris).

Sejak G6-D setiap jurnal baru di akun piutang/hutang/uang muka/titipan membawa `party_type`/`party_id` per baris
(`gl_service._insert_entry`). Jurnal yang lahir SEBELUMNYA tidak disentuh saat pembaruan; rekening koran dan cek harian
membacanya lewat pemeta yang sama (`services/party_resolver.py`). Skrip ini mengisi bidang pihak jurnal lama dengan hasil
pemeta itu — nominal, akun, nomor, tanggal, dan status jurnal TIDAK berubah (rancangan §9 bagian 4; satu-satunya
pengecualian prinsip "baris jurnal tidak diubah aplikasi", audit keuangan §8).

  --cek (BAWAAN, baca-saja)  laporan per PT per akun pihak: baris, terpetakan, tak terpetakan per jenis jurnal (+ contoh
                             nomor), campuran (reklas pindah saldo), di periode tertutup, nilai; jumlah jurnal yang akan
                             diisi; SIDIK data yang dibaca.
  --apply --sidik <x>        isi bidang pihak (`party_src = "isi_lama"`, `party_status = "ada"`) pada baris akun pihak yang
                             pihaknya ditemukan pemeta; penanda jurnal `party_backfill_run`. Tulis BERSYARAT per jurnal
                             (baris tidak berubah sejak dibaca) dan hanya bila akun/debit/kredit identik. Catatan per jurnal
                             di `journal_party_backfills` (sumber `--batalkan`) + satu jejak audit per putaran. Ditolak bila
                             sidik beda (data berubah sejak --cek). Aman diulang (jurnal yang sudah berpihak dilewati).
                             Baris yang pihaknya tidak ditemukan dibiarkan apa adanya (tetap terbaca "tanpa pihak" di cek).
  --batalkan [--apply]       (alias `--undo`) cabut putaran terakhir yang belum dibatalkan (atau `--run-id`): baris kembali
                             persis seperti sebelum skrip, bila belum diubah sesudahnya. Tanpa --apply = daftar saja.

Keputusan pemilik M11: periode yang sudah ditutup IKUT diisi (nominal tidak berubah) — dijalankan saat pemilik memberi izin
`--apply`, sesudah melihat hasil --cek dan sesudah ada cadangan (M46/K2). Menjalankan di data nyata = titik henti H3.
Kueri pendamping (hitungan saja): `scripts/kartu_pihak/cek_pihak_jurnal_vps.js`.

Pakai (di dalam kontainer backend):
  python /app/backend/scripts/isi_pihak_jurnal.py --db kn_test_trial                       # laporan (baca-saja)
  python /app/backend/scripts/isi_pihak_jurnal.py --db kn_test_trial --apply --sidik <x>   # terapkan
  python /app/backend/scripts/isi_pihak_jurnal.py --db kn_test_trial --batalkan --apply    # cabut putaran terakhir
Produksi: `… --db kainnusantara --production --backup-file <kainnusantara-YYYY-MM-DD_HHMM.archive.gz> [...]`.
"""
import asyncio
import hashlib
import json
import os
import sys
import uuid
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

FLAG = "g6d_isi_pihak_jurnal"
COLL = "journal_party_backfills"
SRC = "isi_lama"
CONTOH = 3


def _sen(x: Any) -> int:
    try:
        return int(round(float(x or 0) * 100))
    except (TypeError, ValueError):
        return 0


def _inti(lines: List[Dict[str, Any]]) -> List[Tuple[str, int, int]]:
    return [(str(ln.get("account_code") or ""), _sen(ln.get("debit")), _sen(ln.get("credit"))) for ln in lines or []]


async def _akun_pt(cache: Dict[str, Dict[str, Dict[str, Any]]], eid: str) -> Dict[str, Dict[str, Any]]:
    from services.gl_mapping_service import party_accounts
    if eid not in cache:
        cache[eid] = await party_accounts(eid or None)
    return cache[eid]


async def _tutup(cache: Dict[Tuple[str, str], bool], eid: str, tanggal: str) -> bool:
    from services import closing_service
    key = (eid, (tanggal or "")[:7])
    if key not in cache:
        try:
            cache[key] = bool((await closing_service.status_for_date((tanggal or "")[:10], eid)).get("closed"))
        except Exception:  # noqa: BLE001 — laporan saja
            cache[key] = False
    return cache[key]


async def _rencana(je: Dict[str, Any], akun: Dict[str, Dict[str, Any]],
                   cache: Dict[Tuple[str, str], Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(baris baru, hasil cap per baris) untuk satu jurnal LAMA. Baris baru = baris lama + bidang pihak HANYA pada baris
    akun pihak tanpa `party_status` yang pihaknya ditemukan (`ada`); baris lain persis sama."""
    from services import party_resolver as pr
    cap = await pr.cap_baris(je, akun, cache)
    baru = []
    for lama, c in zip(je.get("lines") or [], cap):
        if lama.get("party_status") or c.get("party_status") != "ada" or not c.get("party_id"):
            baru.append(dict(lama))
            continue
        baru.append({**lama, "party_type": c["party_type"], "party_id": c["party_id"], "party_src": SRC,
                     "party_status": "ada"})
    return baru, cap


async def _jurnal_lama(entity_id: str = ""):
    """Jurnal tidak-void (bukan penutup periode) yang punya baris tanpa `party_status` — kandidat (urut id)."""
    from db import db
    q: Dict[str, Any] = {"status": {"$ne": "void"}, "source_type": {"$ne": "closing"},
                         "lines": {"$elemMatch": {"party_status": {"$exists": False}}}}
    if entity_id:
        q["entity_id"] = entity_id
    async for je in db.journal_entries.find(q, {"_id": 0}).sort("id", 1):
        yield je


async def lapor(entity_id: str = "") -> Dict[str, Any]:
    """Baca-saja. → `{per_pt: [{entity_id, akun: [{kode, baris, terpetakan, tak_terpetakan: {jenis: {jumlah, contoh}},
    campuran, periode_tutup, nilai}]}], rencana, sidik, ringkas}`."""
    from services import party_resolver as pr
    akun_cache: Dict[str, Dict[str, Dict[str, Any]]] = {}
    tutup_cache: Dict[Tuple[str, str], bool] = {}
    cache: Dict[Tuple[str, str], Any] = {}
    per: Dict[str, Dict[str, Dict[str, Any]]] = {}
    rencana = 0
    h = hashlib.sha256()
    async for je in _jurnal_lama(entity_id):
        eid = je.get("entity_id") or ""
        akun = await _akun_pt(akun_cache, eid)
        if not any((ln.get("account_code") or "") in akun and not ln.get("party_status") for ln in je.get("lines") or []):
            continue
        baru, cap = await _rencana(je, akun, cache)
        h.update(json.dumps([je["id"], je.get("lines")], sort_keys=True, default=str).encode())
        if baru != je.get("lines"):
            rencana += 1
        tutup = await _tutup(tutup_cache, eid, je.get("date") or "")
        st = str(je.get("source_type") or "")
        for lama, c in zip(je.get("lines") or [], cap):
            kode = lama.get("account_code") or ""
            if kode not in akun or lama.get("party_status"):
                continue
            a = per.setdefault(eid, {}).setdefault(kode, {"kode": kode, "baris": 0, "terpetakan": 0,
                                                          "tak_terpetakan": {}, "campuran": 0, "periode_tutup": 0,
                                                          "_sen": 0})
            a["baris"] += 1
            a["_sen"] += abs(_sen(lama.get("debit")) - _sen(lama.get("credit")))
            a["periode_tutup"] += 1 if tutup else 0
            if c.get("party_status") == "ada":
                a["terpetakan"] += 1
            elif c.get("party_status") == "campuran" or st in pr.CAMPURAN_PEMASOK:
                a["campuran"] += 1
            elif akun[kode].get("wajib") or c.get("party_status"):
                t = a["tak_terpetakan"].setdefault(st or "tanpa sumber", {"jumlah": 0, "contoh": []})
                t["jumlah"] += 1
                no = je.get("number") or je["id"]
                if no not in t["contoh"] and len(t["contoh"]) < CONTOH:
                    t["contoh"].append(no)
    per_pt = []
    for eid in sorted(per):
        rows = []
        for kode in sorted(per[eid]):
            a = dict(per[eid][kode])
            a["nilai"] = round(a.pop("_sen") / 100, 2)
            rows.append(a)
        per_pt.append({"entity_id": eid, "akun": rows})
    sidik = h.hexdigest()[:16]
    baris = sum(a["baris"] for p in per_pt for a in p["akun"])
    terpetakan = sum(a["terpetakan"] for p in per_pt for a in p["akun"])
    return {"per_pt": per_pt, "rencana": rencana, "sidik": sidik,
            "ringkas": (f"{len(per_pt)} PT · {baris} baris akun pihak tanpa ID pihak · {terpetakan} bisa diisi dari "
                        f"dokumen sumber · {rencana} jurnal akan diubah")}


async def terapkan(sidik: str, *, oleh: str = "skrip isi_pihak_jurnal", entity_id: str = "") -> Dict[str, Any]:
    """`--apply`: isi bidang pihak jurnal lama (lihat kepala modul). Sidik harus sama dengan `lapor()` sekarang."""
    from core_utils import now_iso
    from db import db
    lap = await lapor(entity_id)
    if not sidik or sidik != lap["sidik"]:
        raise ValueError(f"Sidik tidak cocok (sekarang {lap['sidik']}): data berubah sejak --cek. Jalankan --cek lagi.")
    run_id = f"{now_iso()[:19].replace(':', '').replace('-', '')}-{uuid.uuid4().hex[:6]}"
    akun_cache: Dict[str, Dict[str, Dict[str, Any]]] = {}
    cache: Dict[Tuple[str, str], Any] = {}
    diubah, dilewati = 0, []
    async for je in _jurnal_lama(entity_id):
        akun = await _akun_pt(akun_cache, je.get("entity_id") or "")
        baru, _cap = await _rencana(je, akun, cache)
        if baru == je.get("lines"):
            continue
        if _inti(baru) != _inti(je.get("lines")):   # sabuk pengaman: nominal & akun tidak boleh berubah
            dilewati.append({"je": je.get("number") or je["id"], "sebab": "akun/debit/kredit berubah — tidak ditulis"})
            continue
        res = await db.journal_entries.update_one({"id": je["id"], "lines": je.get("lines")},
                                                  {"$set": {"lines": baru, "party_backfill_run": run_id}})
        if not res.modified_count:
            dilewati.append({"je": je.get("number") or je["id"], "sebab": "berubah saat diterapkan — jalankan ulang"})
            continue
        diubah += 1
        await db[COLL].insert_one({"id": f"jpb:{run_id}:{je['id']}", "run_id": run_id, "je_id": je["id"],
                                   "je_number": je.get("number") or "", "entity_id": je.get("entity_id") or "",
                                   "lines_lama": je.get("lines"), "lines_baru": baru, "sidik": sidik, "oleh": oleh,
                                   "at": now_iso(), "dibatalkan_pada": ""})
    if diubah:
        from dependencies import audit
        await audit(oleh, "pihak_jurnal_lama_diisi", "journal_entries", run_id,
                    {"run_id": run_id, "jurnal": diubah, "sidik": sidik, "pt": entity_id or "semua"})
    return {"run_id": run_id if diubah else "", "diubah": diubah, "dilewati": dilewati}


async def batalkan(*, apply: bool, oleh: str = "skrip isi_pihak_jurnal", run_id: str = "") -> Dict[str, Any]:
    """`--batalkan`: cabut putaran `run_id` (bawaan: putaran terakhir yang belum dibatalkan). Per jurnal: hanya bila
    barisnya masih persis hasil skrip (`lines_baru`) → kembali ke `lines_lama`, penanda putaran dicabut."""
    from core_utils import now_iso
    from db import db
    if not run_id:
        last = await db[COLL].find_one({"dibatalkan_pada": ""}, {"_id": 0, "run_id": 1}, sort=[("at", -1)])
        run_id = (last or {}).get("run_id") or ""
    if not run_id:
        return {"run_id": "", "dipulihkan": 0, "akan_dipulihkan": 0, "dilewati": []}
    rows = [r async for r in db[COLL].find({"run_id": run_id, "dibatalkan_pada": ""}, {"_id": 0})]
    if not apply:
        return {"run_id": run_id, "dipulihkan": 0, "akan_dipulihkan": len(rows), "dilewati": []}
    dipulihkan, dilewati = 0, []
    for r in rows:
        res = await db.journal_entries.update_one(
            {"id": r["je_id"], "lines": r["lines_baru"], "party_backfill_run": run_id},
            {"$set": {"lines": r["lines_lama"]}, "$unset": {"party_backfill_run": ""}})
        if res.modified_count:
            dipulihkan += 1
            await db[COLL].update_one({"id": r["id"]}, {"$set": {"dibatalkan_pada": now_iso(), "dibatalkan_oleh": oleh}})
        else:
            dilewati.append({"je": r.get("je_number") or r["je_id"], "sebab": "baris sudah berubah sesudah skrip"})
    if dipulihkan:
        from dependencies import audit
        await audit(oleh, "pihak_jurnal_lama_dibatalkan", "journal_entries", run_id,
                    {"run_id": run_id, "jurnal": dipulihkan})
    return {"run_id": run_id, "dipulihkan": dipulihkan, "akan_dipulihkan": len(rows), "dilewati": dilewati}


def _args():
    from services import data_fix_guard as G
    ap = G.build_parser(__doc__.splitlines()[0], db_default=os.environ.get("DB_NAME", ""))
    ap.add_argument("--cek", action="store_true", help="laporan baca-saja (bawaan bila tanpa --apply)")
    ap.add_argument("--batalkan", dest="undo_alias", action="store_true",
                    help="cabut putaran --apply terakhir (sama dengan --undo; tanpa --apply = daftar saja)")
    ap.add_argument("--sidik", default="", help="sidik dari --cek (wajib bersama --apply)")
    ap.add_argument("--pt", default="", help="batasi ke satu PT (entity_id); bawaan semua PT")
    args = G.parse_and_guard(ap, FLAG)
    args.undo = bool(getattr(args, "undo", False) or args.undo_alias)
    return args


async def main(args) -> int:
    from services import data_fix_guard as G
    G.banner(args)
    if args.undo:
        print(await batalkan(apply=args.apply, run_id=args.run_id))
        await G.drain_tasks()
        return 0
    if args.apply:
        try:
            print(await terapkan(args.sidik, entity_id=args.pt))
        except ValueError as exc:
            print(f"DITOLAK: {exc}")
            await G.drain_tasks()
            return 2
        await G.drain_tasks()
        return 0
    lap = await lapor(args.pt)
    for p in lap["per_pt"]:
        print(f"PT {p['entity_id']}:")
        for a in p["akun"][: args.show or None]:
            tak = ", ".join(f"{k} {v['jumlah']} ({', '.join(v['contoh'])})" for k, v in a["tak_terpetakan"].items())
            print(f"  {a['kode']}: {a['baris']} baris · terpetakan {a['terpetakan']} · campuran {a['campuran']} · "
                  f"periode tertutup {a['periode_tutup']} · nilai {a['nilai']:,.2f}" + (f" · tak terpetakan: {tak}"
                                                                                       if tak else ""))
    print(lap["ringkas"])
    print(f"SIDIK: {lap['sidik']}  (terapkan: --apply --sidik {lap['sidik']})")
    if args.report:
        with open(args.report, "w", encoding="utf-8") as fh:
            json.dump(lap, fh, ensure_ascii=False, indent=1)
    await G.drain_tasks()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(_args())))
