"""G5-A T1 (keputusan pemilik M1) — titipan pelanggan LAMA → buku titipan per PT (PT pemilik data).

Sejak G5-A titipan pelanggan dicatat per PT (`customers.titipan_per_pt`). Titipan yang lahir sebelumnya hanya ada di
`customers.deposit_balance` dan DIBACA aplikasi sebagai milik PT pemilik data pelanggan (`customers.entity_id`) — aturan
baca, tanpa tulisan apa pun saat pembaruan. Skrip ini:

  --cek (BAWAAN, baca-saja)  laporan per pelanggan: titipan lama, PT pemilik, perkiraan PT asal uangnya (kwitansi yang
                             menyisakan titipan, uang muka pesanan batal/tutup sisa), tanda "asal ≠ pemilik" (uang lama
                             diterima PT lain: buku besar 2-1400 PT asal masih memegangnya — tidak direklas skrip ini;
                             akun/arah antar-PT bukan keputusan yang ada, H4), pelanggan tanpa PT pemilik (titipan lamanya
                             tidak bisa dipakai di kwitansi mana pun sampai PT pemiliknya diisi), titipan lama negatif.
                             Ditutup dengan SIDIK data yang dibaca.
                             G5-A R2 — juga `asal_belum_pasti`: titipan per PT yang (sebagian) berasal dari uang yang
                             MENURUT KEADAAN KWITANSI HARI INI belum pasti (tunai belum disetor, giro belum cair,
                             transfer belum cocok mutasi di PT `terverifikasi`) tetapi tidak tercatat di ember menunggu
                             (titipan lama sebelum dua ember = siap). Perkiraan untuk pemilik; tidak ada `--apply`.
  --apply --sidik <sidik>    memindahkan titipan lama ke buku PT pemilik secara eksplisit (`titipan_per_pt.<PT> +=
                             titipan lama`), `deposit_balance` dan saldo per PT TIDAK berubah. Ditolak bila data sudah
                             berubah sejak `--cek` (sidik beda). Tiap pelanggan dicatat di `titipan_pemetaan` + jejak
                             audit `titipan_dipetakan`. Aman diulang (titipan lama 0 = dilewati).
  --batalkan --apply         (alias `--undo`) mencabut pemetaan terakhir buatan skrip ini tiap pelanggan (buku PT −,
                             saldo per PT tetap sama) — hanya bila PT pemilik masih PT pemetaan itu; pemetaan "ganti
                             PT pemilik" (layar pelanggan) tidak pernah dicabut. Tanpa `--apply` = daftar saja.

Sidik mencakup SEMUA pelanggan bertitipan: kwitansi/titipan apa pun di antara `--cek` dan `--apply` membuat `--apply`
ditolak (sidik beda). Jalankan di jendela sepi (di luar jam kerja kasir/Finance), `--cek` lalu langsung `--apply`.

Menjalankan di data nyata = titik henti H3: hanya atas izin pemilik, sesudah cadangan (`deploy/backup.sh`).

Pakai (di dalam kontainer backend):
  python /app/backend/scripts/titipan_per_pt.py --db kn_test_trial                       # laporan
  python /app/backend/scripts/titipan_per_pt.py --db kn_test_trial --apply --sidik <x>   # terapkan
Produksi: `… --db kainnusantara --production --backup-file <kainnusantara-YYYY-MM-DD_HHMM.archive.gz> [...]`.
"""
import asyncio
import hashlib
import json
import os
import sys
from typing import Any, Dict, List

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

FLAG = "g5a_titipan_per_pt"
EPS = 0.01


def _f(x: Any) -> float:
    try:
        return round(float(x or 0), 2)
    except (TypeError, ValueError):
        return 0.0


async def _asal_per_pt(customer_id: str) -> Dict[str, float]:
    """Perkiraan PT asal titipan pelanggan dari dokumen (bukan angka buku): Σ `deposit_delta` kwitansi tidak-batal per PT
    kwitansi + uang muka pesanan yang pindah ke titipan per PT pesanan. Keterangan untuk pemilik, tidak ditulis."""
    from db import db
    out: Dict[str, float] = {}
    async for r in db.ar_receipts.find({"customer_id": customer_id, "status": {"$ne": "void"}},
                                       {"_id": 0, "entity_id": 1, "deposit_delta": 1}):
        e = r.get("entity_id") or ""
        out[e] = round(out.get(e, 0.0) + _f(r.get("deposit_delta")), 2)
    async for o in db.sales_orders.find({"customer_id": customer_id, "advance_to_deposit.deposit_done": True},
                                        {"_id": 0, "entity_id": 1, "advance_to_deposit.amount": 1}):
        e = o.get("entity_id") or ""
        out[e] = round(out.get(e, 0.0) + _f((o.get("advance_to_deposit") or {}).get("amount")), 2)
    return {e: v for e, v in out.items() if abs(v) > EPS}


async def _belum_pasti_lama(customer_id: str, entity_id: str, kecuali: set) -> List[Dict[str, Any]]:
    """G5-A R2 — kwitansi pelanggan di PT itu yang menyisakan titipan dan asal uangnya MENURUT KEADAAN HARI INI belum pasti,
    di luar kwitansi yang sudah tercatat di ember menunggu (`kecuali`). Aturan sama dengan `sebab_uang_baru`/`_efektif`
    (dinilai sekarang, bukan saat dicatat) — hanya bahan laporan."""
    from db import db
    from services import customer_deposit_service as cds
    from services import dispatch_payment_gate as dpg
    from services.cash_holding_service import TERBUKA, _sisa
    from services.customer_balance_service import GIRO
    from services.payment_method_service import is_cash
    cache: Dict = {}
    basis = await dpg._basis(entity_id, cache)                                       # noqa: SLF001
    tunai_dihitung = basis != "terverifikasi" and await dpg._tunai_dihitung(entity_id, cache)   # noqa: SLF001
    rcs = [rc async for rc in db.ar_receipts.find(
        {"customer_id": customer_id, "entity_id": entity_id, "status": {"$ne": "void"},
         "unapplied_amount": {"$gt": EPS}},
        {"_id": 0, "id": 1, "number": 1, "amount": 1, "applied_total": 1, "method": 1, "payment_method_code": 1,
         "bank_verified": 1, "cash_holding_id": 1, "bank_line_id": 1}) if rc.get("id") not in kecuali]
    hids = sorted({rc["cash_holding_id"] for rc in rcs if rc.get("cash_holding_id")})
    titipan = {h["id"]: h async for h in db.cash_holdings.find(
        {"id": {"$in": hids}}, {"_id": 0, "id": 1, "status": 1, "amount": 1, "deposited_amount": 1})} if hids else {}
    out: List[Dict[str, Any]] = []
    for rc in rcs:
        dari = round(_f(rc.get("amount")) - _f(rc.get("applied_total")), 2)
        cara = str(rc.get("payment_method_code") or rc.get("method") or "").lower()
        if dari <= EPS or rc.get("bank_line_id"):
            continue
        if rc.get("cash_holding_id"):
            h = titipan.get(rc["cash_holding_id"])
            if tunai_dihitung or (h is not None and h.get("status") not in TERBUKA):
                continue
            amt, sebab = round(min(dari, _sisa(h) if h else _f(rc.get("amount"))), 2), cds.SEBAB_TUNAI
        elif rc.get("bank_verified"):
            continue
        elif cara in GIRO:
            amt, sebab = dari, cds.SEBAB_GIRO
        elif basis == "terverifikasi" and not await is_cash(entity_id, cara):
            amt, sebab = dari, cds.SEBAB_TRANSFER
        else:
            continue
        if amt > EPS:
            out.append({"number": rc.get("number") or rc["id"], "sebab": sebab, "amount": amt})
    return out


async def lapor() -> Dict[str, Any]:
    """Baca-saja. → `{pelanggan: [...], ringkas: {...}, sidik}`."""
    from db import db
    from services import customer_deposit_service as cds
    rows: List[Dict[str, Any]] = []
    belum_pasti: List[Dict[str, Any]] = []
    h = hashlib.sha1()
    async for c in db.customers.find(cds.saringan_bertitipan(None), cds.PROYEKSI).sort("id", 1):
        lama = cds.sisa_lama(c)
        h.update(json.dumps([c.get("id"), _f(c.get("deposit_balance")), cds.buku_pt(c), c.get(cds.FIELD_REV),
                             c.get("entity_id") or ""], sort_keys=True).encode())
        # G5-A R2 — titipan siap per PT yang asalnya (menurut keadaan kwitansi hari ini) belum pasti
        for eid, total in sorted(cds.per_pt_dari(c).items()):
            ent = cds.entri_pt(c, eid)
            siap = round(total - sum(_f((e or {}).get("nominal")) for e in ent.values()), 2)
            if siap <= EPS:
                continue
            kw = await _belum_pasti_lama(c["id"], eid, set(ent))
            perkiraan = round(min(siap, sum(x["amount"] for x in kw)), 2)
            if perkiraan > EPS:
                belum_pasti.append({"customer_id": c["id"], "name": c.get("name") or "", "entity_id": eid,
                                    "titipan_siap": siap, "perkiraan": perkiraan, "kwitansi": kw})
        if abs(lama) <= EPS:
            continue
        pemilik = c.get("entity_id") or ""
        asal = await _asal_per_pt(c["id"])
        rows.append({"customer_id": c["id"], "name": c.get("name") or "", "pt_pemilik": pemilik,
                     "titipan_lama": lama, "buku_pt": cds.buku_pt(c), "asal_per_pt": asal,
                     "asal_beda": any(e != pemilik for e in asal), "tanpa_pemilik": not pemilik,
                     "negatif": lama < -EPS})
    ringkas = {"pelanggan": len(rows), "titipan_lama": round(sum(r["titipan_lama"] for r in rows), 2),
               "asal_beda": sum(1 for r in rows if r["asal_beda"]),
               "tanpa_pemilik": sum(1 for r in rows if r["tanpa_pemilik"]),
               "negatif": sum(1 for r in rows if r["negatif"]),
               "asal_belum_pasti": len(belum_pasti),
               "asal_belum_pasti_nominal": round(sum(x["perkiraan"] for x in belum_pasti), 2)}
    return {"pelanggan": rows, "ringkas": ringkas, "asal_belum_pasti": belum_pasti, "sidik": h.hexdigest()[:16]}


async def terapkan(sidik: str, *, oleh: str = "skrip titipan_per_pt") -> Dict[str, Any]:
    """`--apply`: titipan lama → buku PT pemilik (saldo per PT tetap). Sidik harus sama dengan `lapor()` sekarang."""
    from db import db
    from core_utils import now_iso
    from services import customer_deposit_service as cds
    lap = await lapor()
    if not sidik or sidik != lap["sidik"]:
        raise ValueError(f"Sidik tidak cocok (sekarang {lap['sidik']}): data berubah sejak --cek. Jalankan --cek lagi.")
    diubah, dilewati = 0, []
    for r in lap["pelanggan"]:
        if r["tanpa_pemilik"] or r["negatif"]:
            dilewati.append({"customer_id": r["customer_id"], "sebab": "tanpa PT pemilik" if r["tanpa_pemilik"]
                             else "titipan lama negatif"})
            continue
        c = await db.customers.find_one({"id": r["customer_id"]}, cds.PROYEKSI)
        lama = cds.sisa_lama(c)
        if lama <= EPS:
            continue
        pt = c.get("entity_id")
        catat = {"at": now_iso(), "oleh": oleh, "pt": pt, "amount": lama, "sidik": sidik}
        res = await db.customers.update_one(
            {"id": c["id"], cds.FIELD_REV: c.get(cds.FIELD_REV)},
            {"$inc": {f"{cds.FIELD_PT}.{pt}": lama, cds.FIELD_REV: 1}, "$push": {"titipan_pemetaan": catat}})
        if res.modified_count:
            diubah += 1
            from dependencies import audit
            await audit(oleh, "titipan_dipetakan", "customer", c["id"], catat)
        else:
            dilewati.append({"customer_id": c["id"], "sebab": "berubah saat diterapkan — jalankan ulang"})
    return {"diubah": diubah, "dilewati": dilewati}


async def batalkan(*, apply: bool, oleh: str = "skrip titipan_per_pt") -> Dict[str, Any]:
    """`--batalkan` (alias `--undo`): cabut pemetaan terakhir BUATAN SKRIP tiap pelanggan (buku PT −, titipan lama
    kembali; saldo per PT sama). Dilewati (dan disebut): pemetaan terakhir bukan buatan skrip (mis. "ganti PT pemilik"),
    atau PT pemilik sekarang ≠ PT pemetaan (mencabutnya akan memindah titipan ke PT pemilik baru). Hanya pembatalan yang
    benar-benar tertulis (CAS `titipan_rev`) yang dihitung. → `{dicabut: [id], dilewati: [{customer_id, sebab}]}`."""
    from db import db
    from services import customer_deposit_service as cds
    dicabut: List[str] = []
    dilewati: List[Dict[str, Any]] = []
    async for c in db.customers.find({"titipan_pemetaan.0": {"$exists": True}},
                                     {**cds.PROYEKSI, "titipan_pemetaan": 1}):
        last = (c.get("titipan_pemetaan") or [])[-1]
        if last.get("sebab"):
            dilewati.append({"customer_id": c["id"], "sebab": f"pemetaan terakhir bukan buatan skrip ({last['sebab']})"})
            continue
        if (c.get("entity_id") or "") != (last.get("pt") or ""):
            dilewati.append({"customer_id": c["id"], "sebab": "PT pemilik sudah berganti sesudah pemetaan"})
            continue
        if not apply:
            dicabut.append(c["id"])
            continue
        res = await db.customers.update_one(
            {"id": c["id"], cds.FIELD_REV: c.get(cds.FIELD_REV), "entity_id": last["pt"]},
            {"$inc": {f"{cds.FIELD_PT}.{last['pt']}": -_f(last["amount"]), cds.FIELD_REV: 1},
             "$pop": {"titipan_pemetaan": 1}})
        if not res.modified_count:
            dilewati.append({"customer_id": c["id"], "sebab": "berubah saat dibatalkan — jalankan ulang"})
            continue
        dicabut.append(c["id"])
        from dependencies import audit
        await audit(oleh, "titipan_pemetaan_dicabut", "customer", c["id"], last)
    return {"dicabut": dicabut, "dilewati": dilewati}


def _args():
    from services import data_fix_guard as G
    ap = G.build_parser(__doc__.splitlines()[0], db_default=os.environ.get("DB_NAME", ""))
    ap.add_argument("--cek", action="store_true", help="laporan baca-saja (bawaan bila tanpa --apply); jalankan di "
                    "jendela sepi lalu langsung --apply (sidik mencakup semua pelanggan bertitipan)")
    ap.add_argument("--batalkan", dest="undo", action="store_true",
                    help="cabut pemetaan terakhir buatan skrip (sama dengan --undo)")
    ap.add_argument("--sidik", default="", help="sidik dari --cek (wajib bersama --apply)")
    return G.parse_and_guard(ap, FLAG)


async def main(args) -> int:
    from services import data_fix_guard as G
    G.banner(args)
    if args.undo:
        print(await batalkan(apply=args.apply))
        await G.drain_tasks()
        return 0
    if args.apply:
        try:
            print(await terapkan(args.sidik))
        except ValueError as exc:
            print(f"DITOLAK: {exc}")
            await G.drain_tasks()
            return 2
        await G.drain_tasks()
        return 0
    lap = await lapor()
    for r in lap["pelanggan"][: args.show or None]:
        tanda = " · ASAL ≠ PEMILIK" if r["asal_beda"] else ""
        tanda += " · TANPA PT PEMILIK" if r["tanpa_pemilik"] else ""
        tanda += " · NEGATIF" if r["negatif"] else ""
        print(f"  {r['name'] or r['customer_id']}: titipan lama {r['titipan_lama']:,.2f} → PT {r['pt_pemilik'] or '-'}"
              f" · asal {r['asal_per_pt']}{tanda}")
    if lap["asal_belum_pasti"]:
        print("Titipan siap yang asalnya (menurut keadaan kwitansi hari ini) belum pasti — perkiraan, tanpa --apply:")
        for x in lap["asal_belum_pasti"][: args.show or None]:
            rinci = ", ".join(f"{k['number']} {k['sebab']} {k['amount']:,.2f}" for k in x["kwitansi"])
            print(f"  {x['name'] or x['customer_id']} · PT {x['entity_id']}: ±{x['perkiraan']:,.2f} dari titipan "
                  f"{x['titipan_siap']:,.2f} ({rinci})")
    print(lap["ringkas"])
    print(f"SIDIK: {lap['sidik']}  (terapkan: --apply --sidik {lap['sidik']})")
    if args.report:
        with open(args.report, "w", encoding="utf-8") as fh:
            json.dump(lap, fh, ensure_ascii=False, indent=1)
    await G.drain_tasks()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(_args())))
