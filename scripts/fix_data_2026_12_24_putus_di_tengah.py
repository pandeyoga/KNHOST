#!/usr/bin/env python3
"""G7-T — data yang terlanjur salah karena proses mati di tengah transaksi. LIHAT DULU: tanpa `--apply` tidak menulis.

Langkah:
  1. `uang_muka_macet`     (GJ-06) uang muka masih `disbursed` padahal pertanggungjawabannya sudah dijurnal → ditutup.
  2. `saldo_kredit_minus`  (UANG-01) saldo kredit toko di bawah nol. Dilaporkan saja; hanya ditutup dengan
                           `--tutup-saldo-minus` (lewat penyesuaian saldo kredit biasa, berjurnal), karena siapa yang
                           menanggung selisihnya keputusan Finance.
  3. `kategori_putus`      (SSOT-09) tarif komisi, kebijakan retur, aturan simpan gudang yang memakai nama kategori lama.
                           Dibetulkan bila namanya pernah dipakai tepat satu kategori (`nama_lama`), atau dipetakan
                           dengan `--petakan-kategori "Nama lama=Nama sekarang"`. Sisanya dilaporkan.
  4. `termin_putus`        (SSOT-10) kode termin yang tidak ada lagi di Syarat Bayar. Dibetulkan hanya dengan
                           `--petakan-termin KODE_LAMA=KODE_SEKARANG`; pesanan yang belum menyimpan hari terminnya ikut diisi.
  5. `antar_pt_satu_sisi`  (KB-09) transaksi antar-PT batal yang jurnalnya dibalik di satu PT saja. LAPORAN SAJA, tidak
                           pernah diubah skrip ini: pembaliknya diterbitkan dari Keuangan › Posting Gagal.

Pagar DB, bukti backup, jejak, dan `--undo` = `services/data_fix_guard.py`. Yang ditutup `--tutup-saldo-minus` tidak ikut
`--undo` (berjurnal): batalkan penyesuaiannya dari buku Saldo Kredit. Tidak dijalankan otomatis oleh apa pun.

Pakai (di dalam kontainer backend, repo = /app):
    python /app/scripts/fix_data_2026_12_24_putus_di_tengah.py --db kn_test_trial                  # lihat saja
    python /app/scripts/fix_data_2026_12_24_putus_di_tengah.py --db kn_test_trial --apply
    python /app/scripts/fix_data_2026_12_24_putus_di_tengah.py --db kn_test_trial --undo --apply
"""
from __future__ import annotations

import asyncio
import copy
import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from services import data_fix_guard as G  # noqa: E402

FLAG = "fix_data_2026_12_24_putus_di_tengah"
ACTOR = "Sistem (perbaikan data putus di tengah)"


def _parser():
    ap = G.build_parser(__doc__.splitlines()[0])
    ap.add_argument("--petakan-kategori", action="append", default=[], metavar='"LAMA=SEKARANG"')
    ap.add_argument("--petakan-termin", action="append", default=[], metavar="LAMA=SEKARANG")
    ap.add_argument("--tutup-saldo-minus", action="store_true", help="tutup saldo kredit minus dengan penyesuaian berjurnal")
    return ap


def _peta(isi: List[str]) -> Dict[str, str]:
    out = {}
    for x in isi:
        lama, _, baru = x.partition("=")
        if not lama.strip() or not baru.strip():
            G.print_refusal_and_exit(G.Refused(f"peta `{x}` wajib berbentuk LAMA=SEKARANG"))
        out[lama.strip()] = baru.strip()
    return out


async def _ubah(db, P: G.Plan, langkah: str, coll: str, doc: Dict[str, Any], isi: Dict[str, Any], label: str) -> None:
    """Satu perubahan bersyarat nilai lama; dicatat hanya bila benar-benar terjadi (atau sebagai rencana)."""
    before, missing = G.snapshot(doc, isi)
    if P.args.apply:
        res = await db[coll].update_one({"id": doc["id"], **before, **{f: {"$exists": False} for f in missing}}, {"$set": isi})
        if not res.modified_count:
            return
    P.change(langkah, coll, doc["id"], label=label, before=before, missing=missing, after=isi)


async def uang_muka(db, P: G.Plan) -> None:
    P.step("uang_muka_macet", "uang muka yang pertanggungjawabannya sudah dijurnal → ditutup")
    async for lpj in db.cash_advance_settlements.find({"status": "posted_to_gl"}, {"_id": 0, "id": 1, "number": 1, "cash_advance_id": 1}):
        pd = await db.cash_advances.find_one({"id": lpj.get("cash_advance_id"), "status": "disbursed"}, {"_id": 0})
        if pd:
            await _ubah(db, P, "uang_muka_macet", "cash_advances", pd,
                        {"status": "settled", "settling_stl_id": lpj["id"], "settled_by_stl_id": lpj["id"]},
                        f"{pd.get('number', '')} · LPJ {lpj.get('number', '')}")


async def saldo_minus(db, P: G.Plan) -> None:
    from integrity_terhenti import EPS, saldo_kredit
    baris = []
    for (ent, cust), s in sorted((await saldo_kredit(db)).items()):
        if s >= -EPS:
            continue
        c = await db.customers.find_one({"id": cust}, {"_id": 0, "name": 1}) or {}
        teks = f"{c.get('name') or cust} di {ent}: {s:,.0f}"
        if P.args.apply and P.args.tutup_saldo_minus:
            from services import store_credit_service
            await store_credit_service.adjust(customer_id=cust, entity_id=ent, amount_signed=-s, kunci=f"{FLAG}|{ent}|{cust}|{s}",
                                              note="Menutup saldo kredit minus (perbaikan data)", actor={"name": ACTOR})
            teks += " → ditutup dengan penyesuaian berjurnal"
        baris.append(teks)
    P.report_only("saldo_kredit_minus", {"count": len(baris), "rows": baris}, "saldo kredit toko di bawah nol")


async def kategori(db, P: G.Plan, peta: Dict[str, str]) -> None:
    from services import kategori_rujukan as kr
    P.step("kategori_putus", "nama kategori lama di tarif, kebijakan retur, aturan gudang → nama sekarang")
    sah = set(await db.product_categories.distinct("name"))
    for baru in peta.values():
        if baru not in sah:
            G.print_refusal_and_exit(G.Refused(f"kategori “{baru}” tidak ada"))
    kini = {**await kr.peta_nama_kini(), **{k: v for k, v in peta.items() if k not in sah}}
    sisa: List[str] = []

    async def satu(coll: str, doc: Dict[str, Any], nama: str, isi: Dict[str, Any], label: str) -> None:
        if nama in kini:
            await _ubah(db, P, "kategori_putus", coll, doc, isi, label)
        elif nama and nama not in sah:
            sisa.append(f"{label}: kategori “{nama}” tidak dikenal")

    async for r in db.incentive_rates.find({"rate_key": {"$regex": "^kategori:"}}, {"_id": 0}):
        nama = r["rate_key"].split(":", 1)[1]
        baru = kini.get(nama, "")
        if baru and await db.incentive_rates.find_one({"entity_id": r.get("entity_id"), "rate_key": f"kategori:{baru}"}, {"_id": 1}):
            sisa.append(f"tarif “{nama}” di {r.get('entity_id')}: tarif “{baru}” juga ada, hapus salah satunya di Tarif Insentif")
            continue
        await satu("incentive_rates", r, nama, {"category": baru, "rate_key": f"kategori:{baru}"}, f"tarif {nama}")
    async for r in db.sales_return_policies.find({"scope": "category"}, {"_id": 0}):
        nama = str(r.get("scope_ref") or "")
        await satu("sales_return_policies", r, nama, {"scope_ref": kini.get(nama, "")}, f"kebijakan retur {nama}")
    async for wh in db.warehouses.find({}, {"_id": 0, "id": 1, "name": 1, "storage_rules": 1, "zones": 1}):
        isi, zona = {}, copy.deepcopy(wh.get("zones") or [])
        kategori_ini = set((wh.get("storage_rules") or {}).get("categories") or []) | _kategori_zona(zona)
        for nama in sorted(kategori_ini - sah):
            if nama not in kini:
                sisa.append(f"aturan simpan gudang {wh.get('name')}: kategori “{nama}” tidak dikenal")
                continue
            daftar, kena = kr._ganti(isi.get("storage_rules.categories", (wh.get("storage_rules") or {}).get("categories")), {nama}, kini[nama])
            if kena:
                isi["storage_rules.categories"] = daftar
            if any([kr._ganti_aturan_node(z, {nama}, kini[nama]) for z in zona if isinstance(z, dict)]):
                isi["zones"] = zona
        if isi:
            await _ubah(db, P, "kategori_putus", "warehouses", wh, isi, f"aturan simpan {wh.get('name')}")
    P.report_only("kategori_tak_dikenal", {"count": len(sisa), "rows": sisa}, "perlu --petakan-kategori atau dibetulkan di layar")


def _kategori_zona(simpul: List[Any]) -> set:
    out: set = set()
    for n in simpul:
        if isinstance(n, dict):
            out |= {str(c).strip() for c in (n.get("rules") or {}).get("categories") or []}
            for anak in ("racks", "levels", "bins"):
                out |= _kategori_zona(n.get(anak) or [])
    return out


async def termin(db, P: G.Plan, peta: Dict[str, str]) -> None:
    from services import entity_master_service as ems
    P.step("termin_putus", "kode termin yang tidak ada di Syarat Bayar → kode sekarang")
    sisa: Dict[str, int] = {}

    async def baris_termin(kode: str, ent: str):
        return await ems.resolve_row("payment-terms", kode, ent, include_inactive=True)

    for kode in peta.values():
        if not await baris_termin(kode, ""):
            G.print_refusal_and_exit(G.Refused(f"termin “{kode}” tidak ada di Syarat Bayar"))
    for coll, field, saring, sebutan in ems.PEMAKAI_TERMIN:
        async for d in db[coll].find({field: {"$nin": [None, "", []]}, **saring}, {"_id": 0}):
            ent = d.get("entity_id") or ""
            nilai = G.get_path(d, field)
            if isinstance(d.get(field.split(".")[0]), list) and field.split(".")[0] != field:   # larik `changes[].to`: laporan saja
                nilai = [x.get("to") for x in d[field.split(".")[0]] if isinstance(x, dict) and x.get("field") in ("default_term_code",)]
                peta_ini: Dict[str, str] = {}
            else:
                peta_ini = peta
            kode_ini = nilai if isinstance(nilai, list) else [nilai]
            putus = [k for k in kode_ini if isinstance(k, str) and k and not await baris_termin(k, ent)]
            if not putus:
                continue
            for k in putus:
                if k not in peta_ini:
                    sisa[f"{k} · {sebutan}"] = sisa.get(f"{k} · {sebutan}", 0) + 1
            if not any(k in peta_ini for k in putus):
                continue
            baru = [peta_ini.get(k, k) if k in putus else k for k in kode_ini]
            isi = {field: list(dict.fromkeys(baru)) if isinstance(nilai, list) else baru[0]}
            if coll == "sales_orders" and d.get("payment_term_days") in (None, ""):
                isi["payment_term_days"] = ems.hari_termin_dari(await baris_termin(baru[0], ent))
            await _ubah(db, P, "termin_putus", coll, d, isi, f"{sebutan} {d.get('number') or d.get('name') or d['id']}")
    P.report_only("termin_tak_dikenal", {"count": sum(sisa.values()), "rows": [f"{k}: {n} dokumen" for k, n in sorted(sisa.items())]},
                  "perlu --petakan-termin")


async def antar_pt(db, P: G.Plan) -> None:
    from integrity_terhenti import antar_pt_satu_sisi
    baris = [f"{d.get('number')} batal {str(d.get('cancelled_at') or '')[:10]}: belum dibalik di "
             + ", ".join(f"{k['entity_id']} (Rp{float(k['nilai'] or 0):,.0f})" for k in d["kurang"]) for d in await antar_pt_satu_sisi(db)]
    P.report_only("antar_pt_satu_sisi", {"count": len(baris), "rows": baris}, "terbitkan pembaliknya dari Keuangan › Posting Gagal")


async def balik(db, P: G.Plan) -> str:
    rid, changes = await G.load_run(db, FLAG, P.args.run_id)
    P.step("balik", f"perubahan putaran {rid or '-'} dikembalikan")
    for c in reversed(changes):
        if not P.args.apply or await G.apply_restore(db, c):
            P.change("balik", c["collection"], c["doc_id"], label=c.get("label", ""), before=c["after"], after=c["before"])
    return rid


async def jalankan(db, args) -> G.Plan:
    P = G.Plan(args)
    if args.undo:
        rid = await balik(db, P)
    else:
        rid = ""
        await uang_muka(db, P)
        await saldo_minus(db, P)
        await kategori(db, P, _peta(args.petakan_kategori))
        await termin(db, P, _peta(args.petakan_termin))
        await antar_pt(db, P)
    P.print()
    P.write_report()
    if args.apply:
        await P.save(db, ACTOR, kind="undo" if args.undo else "apply", undone_run=rid)
        await G.drain_tasks()
    return P


if __name__ == "__main__":
    ARGS = G.parse_and_guard(_parser(), FLAG)
    from db import db as _db  # noqa: E402  (sesudah DB_NAME ditetapkan)
    G.banner(ARGS)
    try:
        asyncio.run(jalankan(_db, ARGS))
    except G.Refused as exc:
        G.print_refusal_and_exit(exc)
