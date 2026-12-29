"""G6-B (MK-2; laporan 15 N9-06, usulan §2.5-6; keputusan pemilik O9-4) — kiriman hasil makloon SEBAGIAN.

Pengaturan per PT `makloon.posting_kiriman_sebagian`:
  * `ditahan` (bawaan = perilaku hari ini): kiriman sebagian dicatat di langkah tanpa roll, nilai, maupun tagihan; semua
    diposting bersama kiriman terakhir (`makloon_order_service.receive_step`).
  * `per_kiriman`: kiriman langsung menjadi stok bernilai dan tagihan jasa per kiriman (`terima_per_kiriman`); kiriman
    terakhir (`receive_step`) menyelesaikan sisanya.
Mode dipotret di tiap kiriman (`partial_receipts[].mode`), jadi mengubah pengaturan tidak menggeser kiriman yang sudah ada.

Rumus kiriman n (qty q):
  * bagian bahan f = min(q ÷ (perkiraan hasil langkah − Σ kiriman per kiriman sebelumnya), 1); perkiraan ≤ 0 → kiriman
    DITAHAN seperti dulu (tidak bisa dibagi). Tiap roll bahan di mitra (`subcon`, rujukan langkah) berkurang f × sisanya;
    nilai bahan kiriman = Σ (nilai lama − nilai baru) per roll dalam sen (= penurunan buku pembantu WIP); f = 1 → bahan
    habis (`consume_subcon_by_ref`).
  * jasa = tarif kontrak atas qty kumulatif − Σ jasa kiriman sebelumnya (tarif per satuan); tarif `lot`/`lumpsum`/`custom`
    atau borongan → 0 (ditagih di kiriman terakhir). Tagihan jasa per kiriman (mode hutang PT, `receive_op_id =
    kiriman:<GRN>`).
  * nilai kain kiriman = bahan + jasa; biaya roll = nilai ÷ panjang, sisa pembulatan di roll terakhir.
    BSK (spec §7.1): `inventory.bs_makloon_nilai_nol` aktif (dipotret di `kiriman_progress.hit`) dan kiriman berisi
    roll non-BS → roll BS lahir bernilai 0 bertanda `bs_nilai`, nilai kiriman hanya ke roll non-BS
    (`bs_nilai.bagi_nilai_hasil`; entri kiriman mencatat `bs_nilai_nol`).
  * jurnal (resep `posting_registry.post_makloon_step`): jasa per tagihan (Dr 1-1350 / Cr GR/IR) + terima kiriman
    Dr 1-1300 / Cr 1-1350 (`subcon_receipt`, sumber `<SPK>:<langkah>:k<n>`).
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import from_cents, new_id, now_iso, parse_decimal, rupiah, to_cents
from db import db

logger = logging.getLogger(__name__)

K_KIRIMAN = "makloon.posting_kiriman_sebagian"
DITAHAN, PER_KIRIMAN = "ditahan", "per_kiriman"
BASIS_DI_AKHIR = frozenset({"lot", "lumpsum", "custom"})


async def mode_kiriman(entity_id: str) -> str:
    """Mode kiriman sebagian PT (tidak bertanggal: dipotret saat kiriman diterima)."""
    from services.nilai_pengaturan import nilai
    v = await nilai(K_KIRIMAN, entity_id or "")
    return v if v in (DITAHAN, PER_KIRIMAN) else DITAHAN


def kiriman_per_kiriman(step: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Kiriman yang SUDAH menjadi stok & tagihan (mode per kiriman) di langkah ini."""
    return [k for k in step.get("partial_receipts") or [] if k.get("mode") == PER_KIRIMAN and k.get("posted")]


async def kiriman_tertunda(step: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Kiriman per kiriman langkah ini yang belum tuntas: `kiriman_progress` hanya hidup selama kiriman berjalan dan
    dicabut di tulisan akhirnya; yang tertinggal = proses gagal/mati di tengah (bahan bisa sudah dipotong, tagihan/roll
    bisa sudah lahir). → `{seq, grn_id, grn_number}` atau None."""
    prog = step.get("kiriman_progress") or {}
    if not prog:
        return None
    gid = prog.get("grn_id") or ""
    nomor = prog.get("grn_number") or ""
    if not nomor and gid:
        nomor = ((await db.goods_receipts.find_one({"id": gid}, {"_id": 0, "number": 1})) or {}).get("number") or ""
    return {"seq": int(step.get("seq") or 0), "grn_id": gid, "grn_number": nomor or gid or "?"}


async def tolak_bila_kiriman_tertunda(step: Dict[str, Any], *, kecuali_grn: str = "") -> None:
    """Tinjauan akhir G6 I-2 — kiriman lain, penerimaan akhir, tutup langkah, dan batal SPK DITOLAK (409, tanpa tulisan)
    selama langkah membawa kiriman setengah jalan milik GRN lain: dulu GRN lain menimpa kemajuannya (bahan dipotong dua
    kali) dan penerimaan akhir mengabaikannya (kiriman yatim). GRN yang gagal ditutup ulang lalu melanjutkan dari
    potretnya."""
    t = await kiriman_tertunda(step)
    if not t or (kecuali_grn and t["grn_id"] == kecuali_grn):
        return
    raise HTTPException(status_code=409, detail=(
        f"Kiriman {t['grn_number']} di langkah {t['seq']} gagal di tengah dan belum tuntas (bahan mitra mungkin sudah "
        f"terpotong). Tutup ulang penerimaan {t['grn_number']} dulu — prosesnya melanjutkan catatan yang ada — baru "
        "kiriman, penerimaan, atau pembatalan lain untuk langkah ini bisa diproses."))


def tarif_jasa_langkah(step: Dict[str, Any]) -> float:
    """Tinjauan akhir G6 M-2 — ongkos jasa (tarif, tanpa biaya tambahan) langkah TERMASUK jasa kiriman per kiriman.
    Langkah yang sudah diterima menyimpan `tariff` = jasa bagian akhir saja (tarif kumulatif − jasa kiriman); langkah
    yang belum diterima = tarif rencana (sudah mencakup seluruh hasil). Dibaca kartu "Ongkos jasa", lencana "Ongkos"
    langkah, dan skor mitra."""
    t = float(step.get("tariff") or 0)
    if step.get("status") == "received":
        t += sum(float(k.get("service_value") or 0) for k in kiriman_per_kiriman(step))
    return round(t, 2)


def jumlah_roll(kir: Dict[str, Any]) -> int:
    """Jumlah roll hasil satu kiriman (dasar tarif basis per roll kumulatif)."""
    return len(kir.get("lots") or kir.get("rolls") or [])


def _rencana_konsumsi(rolls: List[Dict[str, Any]], f: float) -> List[Dict[str, Any]]:
    """Pemakaian bahan per roll di mitra untuk bagian f (tanpa tulisan), bentuk ringkas yang bisa disimpan di kemajuan
    saga: `{roll_id, lama, lama_asli, baru, pakai, nilai_sen, product_id, warehouse_id, owner_entity_id, unit, lot,
    lot_id}`. R3 (B-1) — `lama_asli` = panjang PERSIS seperti tersimpan (bisa berekor float, mis. `999.6999999999999`
    dari penulis `$inc` tanpa pembulatan) untuk syarat CAS; `lama` dibulatkan hanya untuk hitungan, `baru` dibulatkan
    karena itulah yang ditulis."""
    out = []
    for r in sorted(rolls, key=lambda x: x["id"]):
        asli = r.get("length_remaining")
        lama = round(float(asli or 0), 4)
        biaya = float(r.get("unit_cost") or r.get("base_unit_cost") or 0)
        baru = 0.0 if f >= 1 else round(lama - round(lama * f, 2), 4)
        out.append({"roll_id": r["id"], "lama": lama, "lama_asli": asli, "pakai": round(lama - baru, 4), "baru": baru,
                    "nilai_sen": to_cents(float(asli or 0) * biaya) - to_cents(baru * biaya),
                    **{k: r.get(k) or "" for k in ("product_id", "warehouse_id", "owner_entity_id", "lot", "lot_id")},
                    "unit": r.get("unit") or "meter"})
    return out


async def lanjutkan_kiriman(doc: Dict[str, Any], actor: Dict[str, Any]) -> Any:
    """G7-T (KB-06) — kiriman sebagian yang prosesnya mati diteruskan dengan menutup lagi kedatangannya."""
    from services.goods_receipt_close_service import lanjutkan_tutup
    grn = await db.goods_receipts.find_one({"id": doc["saga_lock"]["niat"].get("grn_id")}, {"_id": 0})
    if not grn:
        raise HTTPException(status_code=409, detail="Kedatangan kiriman ini tidak ditemukan. Periksa efeknya, lalu lepas kuncinya.")
    return await lanjutkan_tutup(grn, actor)


async def _konsumsi(ref: str, rencana: List[Dict[str, Any]], f: float, op_id: str, gl_ref: str) -> Dict[str, Any]:
    """Kurangi bahan di mitra sesuai RENCANA yang sudah dipotret di kemajuan saga. f = 1 → tiap roll rencana di-retire
    (status `consumed`, panjang 0, `consumed_ref`) lewat penulis status roll bersyarat status + panjang lama. Selain itu
    panjang tiap roll `subcon` diturunkan bersyarat panjang lama (CAS). Keduanya: satu mutasi `subcon_consume` ber-id
    tetap per (operasi, roll); saldo segmen dibangun ulang. Lanjutan sesudah proses mati di tengah: roll yang SUDAH
    dalam keadaan akhir rencana (f < 1: panjang `baru`; f = 1: `consumed` oleh ref ini) dihitung selesai — tanpa dipotong
    dua kali dan TANPA terbaca 0 (R2 M4: dulu f = 1 memakai `consume_subcon_by_ref` yang pada lanjutan tidak menemukan
    roll lagi), mutasinya tidak kembar.
    → `{consumed_qty, consumed_value, lot_ids, roll_ids}`."""
    from services import roll_state as _rs
    from services.roll_service import rebuild_balance
    habis = f >= 1
    qty = 0.0
    sen = 0
    segmen = set()
    lots, ids = set(), []
    for p in rencana:
        # R3 (B-1) — syarat CAS = panjang mentah yang dibaca (rencana lama tanpa `lama_asli`: nilai bulatnya).
        semula = p.get("lama_asli", p["lama"])
        if habis:
            ok = await _rs.transition(p["roll_id"], "consumed", from_="subcon",
                                      reason="bahan makloon terpakai (subcon_consume)", action="subcon_consume",
                                      ref={"type": "makloon", "id": ref},
                                      extra_filter={"bucket_ref.id": ref, "length_remaining": semula},
                                      extra_set={"length_remaining": 0.0, "consumed_ref": ref}, rebuild=False)
        else:
            ok = (await db.inventory_rolls.update_one(
                {"id": p["roll_id"], "status": "subcon", "bucket_ref.id": ref, "length_remaining": semula},
                {"$set": {"length_remaining": p["baru"], "updated_at": now_iso()}})).modified_count
        if not ok:
            kini = await db.inventory_rolls.find_one({"id": p["roll_id"]}, {"_id": 0, "status": 1, "consumed_ref": 1,
                                                                            "length_remaining": 1}) or {}
            sudah = (kini.get("status") == "consumed" and kini.get("consumed_ref") == ref) if habis else \
                (kini.get("status") == "subcon" and abs(float(kini.get("length_remaining") or 0) - p["baru"]) < 1e-6)
            if not sudah:
                raise HTTPException(status_code=409, detail="Bahan di mitra berubah bersamaan — tutup ulang penerimaan ini.")
        qty += p["pakai"]
        sen += p["nilai_sen"]
        segmen.add((p["product_id"], p["warehouse_id"], p["owner_entity_id"]))
        if p.get("lot_id"):
            lots.add(p["lot_id"])
        ids.append(p["roll_id"])
        await db.inventory_movements.update_one({"id": f"mov_{op_id}_{p['roll_id']}"}, {"$setOnInsert": {
            "id": f"mov_{op_id}_{p['roll_id']}", "product_id": p["product_id"], "warehouse_id": p["warehouse_id"],
            "owner_entity_id": p["owner_entity_id"], "movement_type": "subcon_consume",
            "quantity": round(p["pakai"], 2), "unit": p["unit"], "lot": p.get("lot", ""), "lot_id": p.get("lot_id", ""),
            "roll_id": p["roll_id"], "qty_rolls": None, "source_document": ref, "note": f"kiriman sebagian {gl_ref}" if gl_ref else "",
            "timestamp": now_iso()}}, upsert=True)
    for pid, w, o in segmen:
        await rebuild_balance(pid, w, o)
    return {"consumed_qty": round(qty, 2), "consumed_value": from_cents(sen), "lot_ids": sorted(lots), "roll_ids": ids}


async def _jasa_kiriman(order: Dict[str, Any], step: Dict[str, Any], *, out_prod: Dict[str, Any], q_kum: float,
                        pakai_kum: float, roll_count: int, sudah: float) -> tuple:
    """Jasa kiriman = tarif kontrak atas qty kumulatif − jasa kiriman sebelumnya; basis borongan/lot → 0. Galat tarif
    → 400 (sebelum tulisan apa pun)."""
    from services import contract_service as cs
    from services import uom_rules_service as uomr
    contract = await cs.get_contract(step.get("contract_id")) if step.get("contract_id") else None
    override: Dict[str, Any] = {} if contract else {"tariff_basis": step.get("tariff_basis") or "lumpsum",
                                                    "tariff_rate": step.get("tariff_rate") or 0}
    basis = str(override.get("tariff_basis") or (contract or {}).get("tariff_basis") or "lumpsum").strip().lower()
    if basis in BASIS_DI_AKHIR or step.get("borongan_billed_at_seq"):
        return 0.0, {"source": "kiriman", "amount": 0.0, "basis": basis,
                     "explain": ["Tarif borongan / per lot ditagih di kiriman terakhir."]}
    if (contract or {}).get("tariff_qty_source", "output") == "input":
        t_prod = await db.products.find_one({"id": step.get("input_product_id")}, {"_id": 0}) or {}
        t_qty = pakai_kum
    else:
        t_prod, t_qty = out_prod, q_kum
    try:
        tr = await cs.compute_tariff(product=t_prod, qty_base=t_qty, contract=contract, override=override,
                                     roll_count=roll_count, colors=int(step.get("colors") or 0),
                                     repeats=int(step.get("repeats") or 0), label=f"step{step.get('seq')}-kiriman")
    except (cs.ContractError, uomr.UomRuleError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    total = round(parse_decimal(tr.get("amount"), 2), 2)
    jasa = max(round(total - sudah, 2), 0.0)
    tr = {**tr, "explain": list(tr.get("explain") or []) + [
        f"Kumulatif {rupiah(total)} − jasa kiriman sebelumnya {rupiah(sudah)} = {rupiah(jasa)}."]}
    return jasa, tr


async def _baca_langkah(mko_id: str, seq: int) -> tuple:
    order = await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order makloon tidak ditemukan")
    step = next((s for s in order.get("steps") or [] if int(s.get("seq") or 0) == int(seq)), None)
    if not step:
        raise HTTPException(status_code=404, detail=f"Langkah MKO #{seq} tidak ditemukan.")
    return order, step


async def _hitung(order: Dict[str, Any], step: Dict[str, Any], *, q: float, rolls_in: List[Dict[str, Any]],
                  out_prod: Dict[str, Any]) -> Dict[str, Any]:
    """Nilai satu kiriman per kiriman dari KEADAAN LANGKAH yang diberikan (tanpa tulisan): urutan kiriman `n`, bagian
    bahan `f`, rencana pemakaian bahan per roll di mitra, jasa (tarif kumulatif − jasa kiriman sebelumnya). Dipanggil
    sebelum klaim (PERIKSA: galat tarif = 400 tanpa tulisan) dan SESUDAH klaim dari langkah yang dikunci (angka yang
    ditulis)."""
    lalu = kiriman_per_kiriman(step)
    perkiraan = float(step.get("expected_output_qty") or 0)
    sisa_perkiraan = perkiraan - sum(float(k.get("out_qty") or 0) for k in lalu)
    f = 1.0 if sisa_perkiraan <= q else round(q / sisa_perkiraan, 6)
    di_mitra = await db.inventory_rolls.find({"bucket_ref.id": step["issue_ref"], "status": "subcon"},
                                             {"_id": 0}).to_list(None)
    rencana = _rencana_konsumsi(di_mitra, f)
    pakai = round(sum(p["pakai"] for p in rencana), 4)
    jasa, jejak = await _jasa_kiriman(
        order, step, out_prod=out_prod, q_kum=round(q + sum(float(k.get("out_qty") or 0) for k in lalu), 2),
        pakai_kum=round(pakai + sum(float(k.get("consumed_qty") or 0) for k in lalu), 4),
        roll_count=len(rolls_in) + sum(jumlah_roll(k) for k in lalu),   # R1 — basis per roll juga kumulatif
        sudah=round(sum(float(k.get("service_value") or 0) for k in lalu), 2))
    return {"n": len(lalu) + 1, "f": f, "rencana": rencana, "jasa": jasa, "jejak_tarif": jejak}


async def terima_per_kiriman(grn: Dict[str, Any], mko_id: str, seq: int, entry: Dict[str, Any],
                             actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Kiriman sebagian mode per kiriman (lihat docstring modul). → entri kiriman; `None` = tidak bisa dibagi
    (perkiraan hasil langkah kosong) — pemanggil menahan kiriman seperti dulu. Ulang dengan GRN yang sama = jurnal yang
    kurang diterbitkan, tanpa roll/tagihan kembar.

    Putaran perbaikan 1 (T5) — klaim BERVERSI: prasyarat klaim = jumlah kiriman per kiriman langkah (`kiriman_n`) yang
    dibaca; kiriman lain yang selesai di sela baca dan klaim → klaim ditolak lalu dibaca & dihitung ulang (paling banyak
    tiga kali). Angka yang ditulis (n, f, rencana bahan, jasa) dihitung dari langkah YANG DIKUNCI dan dipotret di
    kemajuan saga sebelum efek pertama, sehingga lanjutan sesudah proses mati memakai angka yang sama."""
    from services import atomic_claim as _saga
    from services import isi_tagihan as _isi_t
    from services import makloon_ap_service as _ap
    from services import makloon_receipt_qc as mqc
    from services import posting_registry as _preg
    from services.book_date import periksa_periode_dokumen_409
    from services.makloon_order_service import _next_service_bill_no
    from services.makloon_persetujuan import tolak_bila_menunggu
    from services.roll_service import create_inbound_roll
    q = round(float(entry.get("out_qty") or 0), 2)
    rolls_in = entry.get("rolls") or []
    for coba in range(3):
        order, step = await _baca_langkah(mko_id, seq)
        ada = next((k for k in step.get("partial_receipts") or [] if k.get("grn_id") == grn["id"]), None)
        if ada:   # percobaan ulang tutup GRN: tidak ada roll/tagihan baru; jurnal yang kurang diterbitkan
            if ada.get("mode") == PER_KIRIMAN:
                await _preg.durable_makloon_step(order, int(seq))
            return ada
        if order.get("status") == "cancelled":   # sama dengan `receive_step`: SPK batal = retur bahan, bukan hasil
            raise HTTPException(status_code=409, detail="Order sudah dibatalkan — catat retur bahan, bukan kiriman hasil.")
        if step.get("status") != "issued":
            raise HTTPException(status_code=409, detail=f"Langkah MKO #{seq} sudah tidak menunggu kiriman.")
        await tolak_bila_kiriman_tertunda(step, kecuali_grn=grn["id"])   # I-2 — sebelum tulisan apa pun
        await tolak_bila_menunggu(order, "Hasilnya bisa diterima")   # G1-H
        if float(step.get("expected_output_qty") or 0) <= 0:
            return None
        eid = order.get("entity_id") or ""
        if q <= 0 or not rolls_in:
            raise HTTPException(status_code=400, detail="Kiriman sebagian tanpa hasil atau tanpa roll.")
        from services.makloon_order_service import periksa_grade_hasil
        await periksa_grade_hasil(rolls_in)
        # ── PERIKSA (tanpa tulisan) ──
        await periksa_periode_dokumen_409(eid, None, jenis="dokumen makloon")
        from services import warehouse_scope_service as _whscope
        wh = entry.get("warehouse_id") or grn.get("warehouse_id") or ""
        await _whscope.assert_usable(wh, eid, action="menerima hasil makloon di sini", field_label="Gudang hasil")
        out_prod = await db.products.find_one({"id": step.get("output_product_id")}, {"_id": 0}) or {}
        out_unit, _ = await mqc.receipt_units(step, out_prod, 0)
        rq = await mqc.receipt_policy(order, step, eid)
        await _hitung(order, step, q=q, rolls_in=rolls_in, out_prod=out_prod)
        mode_hutang = await _ap.ap_mode(eid)
        # ── KLAIM saga berversi (satu kiriman per SPK pada satu saat; langkah yang dibaca = langkah yang ditulis) ──
        try:
            # I-2 — prasyarat juga: kemajuan kiriman yang tertinggal (bila ada) milik GRN INI (null = tidak ada).
            order = await _saga.ambil_alih("makloon_orders", mko_id, "makloon_kiriman", grn_id=grn["id"]) or await _saga.claim(
                "makloon_orders", mko_id, "makloon_kiriman", actor=actor.get("name", ""), niat={"grn_id": grn["id"]},
                precondition={"status": {"$ne": "cancelled"},
                              "steps": {"$elemMatch": {"seq": int(seq), "status": "issued",
                                                       "partial_receipts.grn_id": {"$ne": grn["id"]},
                                                       "kiriman_progress.grn_id": {"$in": [grn["id"], None]},
                                                       "kiriman_n": step.get("kiriman_n")}}})
            break
        except HTTPException as exc:
            kode = exc.detail.get("code") if isinstance(exc.detail, dict) else ""
            if kode != "STATE_CHANGED" or coba == 2:
                raise
    token = order["saga_lock"]["token"]
    step = next(s for s in order["steps"] if int(s.get("seq") or 0) == int(seq))
    milik = {"id": mko_id, "saga_lock.token": token, "steps": {"$elemMatch": {"seq": int(seq)}}}
    prog: Dict[str, Any] = dict(step.get("kiriman_progress") or {})

    async def simpan() -> None:
        await db.makloon_orders.update_one(milik, {"$set": {"steps.$.kiriman_progress": prog}})

    if prog and prog.get("grn_id") != grn["id"]:
        # I-2 — kemajuan GRN lain TIDAK PERNAH ditimpa (efeknya bisa sudah terjadi); prasyarat klaim sudah menyaringnya,
        # ini jaring terakhir. Belum ada tulisan kiriman ini → kunci dilepas.
        await _saga.release("makloon_orders", mko_id, token)
        await tolak_bila_kiriman_tertunda(step, kecuali_grn=grn["id"])
    if not prog.get("hit"):
        try:
            hit = await _hitung(order, step, q=q, rolls_in=rolls_in, out_prod=out_prod)
        except HTTPException:
            await _saga.release("makloon_orders", mko_id, token)   # belum ada tulisan apa pun
            raise
        prog = {"grn_id": grn["id"], "grn_number": grn.get("number") or "", "op_id": new_id("kir"), "n": hit["n"],
                "hit": hit}
        await simpan()
    hit = prog["hit"]
    n, f, jasa, jejak_tarif = hit["n"], float(hit["f"]), float(hit["jasa"]), hit["jejak_tarif"]
    from services import bs_nilai as _bsn   # BSK (spec §7.1) — pengaturan "roll BS dinilai nol" dipotret di `hit`
    if await _bsn.potret_nilai_nol(hit, eid, sudah_ada_roll=bool(prog.get("lots"))):
        await simpan()

    try:
        if not prog.get("consumed"):
            prog["consumed"] = await _konsumsi(step["issue_ref"], hit["rencana"], f, prog["op_id"],
                                               f"{mko_id}:{seq}:k{n}")
            await simpan()
        consumed = prog["consumed"]
        bahan = round(float(consumed.get("consumed_value") or 0), 2)
        if jasa > 0 and not prog.get("bill_id"):
            lama = await db.vendor_bills.find_one({"receive_op_id": f"kiriman:{grn['id']}", "makloon_order_id": mko_id},
                                                  {"_id": 0, "id": 1})
            bid = (lama or {}).get("id") or new_id("vb")
            if not lama:
                await _isi_t.lahirkan({**{
                    "receive_op_id": f"kiriman:{grn['id']}", "id": bid, "bill_number": await _next_service_bill_no(eid),
                    "bill_type": "makloon_service", "makloon_id": step.get("makloon_id"), "makloon_order_id": mko_id,
                    "step_seq": int(seq), "kiriman_ke": n, "kiriman_grn_id": grn["id"], "po_id": "",
                    "supplier_id": step.get("makloon_id"), "supplier_name": step.get("makloon_name") or "Makloon",
                    "supplier_invoice_no": "", "net_amount": jasa, "ppn_amount": 0.0, "grand_total": jasa,
                    "tariff": jasa, "aux_cost": 0.0, "ap_mode": mode_hutang,
                    "status": "awaiting_invoice" if mode_hutang == _ap.MODE_FAKTUR else "posted", "entity_id": eid,
                    "bill_date": now_iso(), "posted_at": now_iso(), "created_by": actor.get("name", ""),
                    "created_at": now_iso(), "updated_at": now_iso()}, **await _ap.kolom_terima(eid, step, mode=mode_hutang, neto=jasa)})
            prog["bill_id"] = bid
            await simpan()
        nilai = round(bahan + jasa, 2)
        lots: List[Dict[str, Any]] = list(prog.get("lots") or [])
        dibuat = {x["roll_id"] for x in lots}
        bagi = _bsn.bagi_nilai_hasil(rolls_in, nilai, nol_bs=bool(hit["bs_nilai_nol"]))   # BSK — roll BS-nol = 0
        induk = consumed.get("lot_ids") or []
        ref_mko = {"type": "makloon_order", "id": mko_id, "number": f"{order.get('mko_number')} step{seq} kiriman {n}"}
        for i, r in enumerate(rolls_in):
            rid = f"roll_mko_{mko_id}_{seq}_k{n}_{i}"
            if rid in dibuat:
                continue
            ln = round(float(r["length"]), 2)
            biaya = bagi["unit_costs"][i]   # BSK — sisa pembulatan di roll penanggung terakhir
            roll = await create_inbound_roll(
                step.get("output_product_id"), r.get("warehouse_id") or wh, eid, ln, lot=str(r["lot"]).strip(),
                unit=out_unit, grade=r.get("grade") or "A", acquired_via="subcon_receipt", ref_id=mko_id,
                unit_cost=biaya, created_by=actor.get("name", ""), lot_source="makloon", lot_source_ref=ref_mko,
                parent_lot_ids=induk, dye_lot=(r.get("dye_lot") or "").strip(), roll_id=rid,
                status=rq["roll_status"], lot_status=rq["lot_status"],
                grade_paksa=bool(r.get("grade")))   # BSK R14, PP-17 (PG-1023) — grade yang dihitung petugas, apa pun gradenya
            if bagi["bs_nol"][i]:   # BSK — lahir bernilai 0 dengan sengaja (spec §6.2)
                await _bsn.tandai_nol_makloon(roll["id"], mko_id, int(seq))
            await mqc.mark_roll(roll, rq, mko_id, f"{seq}-k{n}")   # tugas QC per kiriman (id tugas sendiri)
            lots.append({"roll_id": roll["id"], "lot": roll["lot"], "lot_id": roll.get("lot_id", ""),
                         "length": roll["length_remaining"], "unit": roll["unit"], "kiriman_ke": n})
            prog["lots"] = lots
            await simpan()
        roll_ids = [x["roll_id"] for x in lots]
        if not prog.get("qc_done"):
            if rq.get("qc"):
                prog["receipt_qc"] = await mqc.open_receipt_tasks(
                    order, step, rq, roll_ids, {"grn_id": grn["id"], "grn_number": grn.get("number", ""),
                                                "supplier_dn": (grn.get("dn") or {}).get("number", "")},
                    actor.get("name", ""))
            elif rq.get("final"):
                from services import inbound_qc_common as _iqc
                prog["receipt_qc"] = {"putaway_draft": await _iqc.auto_draft_after_release(
                    roll_ids, {"type": "makloon_receipt", "id": f"{mko_id}:{seq}:k{n}",
                               "number": order.get("mko_number", "")}, actor.get("name", ""))}
            prog["qc_done"] = True
            await simpan()
        if rq.get("final") and not prog.get("after_done"):
            # R1 (T5; INV-QC-02) — SPK inspeksi per tugas QC kiriman + tag RFID otomatis, jalur yang sama dengan
            # penerimaan biasa (best-effort: gagal tidak membatalkan kiriman; tugas tetap terlihat di antrean QC).
            try:
                prog["receipt_qc"] = await mqc.after_receipt(order, int(seq), roll_ids, actor.get("name", ""),
                                                             state=prog.get("receipt_qc") or {}, simpan=False)
            except Exception as exc:  # noqa: BLE001
                logger.warning("SPK inspeksi/RFID kiriman makloon %s gagal: %s", mko_id, exc)
            prog["after_done"] = True
            await simpan()
        now = now_iso()
        kir = {**{k: v for k, v in entry.items() if k != "posted"}, "mode": PER_KIRIMAN, "posted": True,
               "posted_at": now, "n": n, "fraction": round(f, 6), "consumed_qty": round(float(consumed.get(
                   "consumed_qty") or 0), 4), "material_value": bahan, "service_value": jasa, "value": nilai,
               "bill_id": prog.get("bill_id") or "", "tariff_trace": jejak_tarif, "lots": lots,
               "gl_part": f"k{n}", "receipt_qc": prog.get("receipt_qc") or None, "warehouse_id": wh,
               "bs_nilai_nol": _bsn.catatan_nol([f"roll_mko_{mko_id}_{seq}_k{n}_{i}" for i in range(len(rolls_in))],
                                                rolls_in, bagi)}   # BSK — roll BS yang lahir bernilai 0
        tl = {"at": now, "event": "partial_posted",
              "note": f"Step {seq}: kiriman ke-{n} {q:g} {step.get('output_unit') or ''} via {entry.get('grn_number')}"
                      f" langsung jadi stok — bahan {rupiah(bahan)} ({f * 100:.1f} % bahan di mitra) + jasa "
                      f"{rupiah(jasa)} = {rupiah(nilai)}"}
        # Tinjauan akhir G6 I-2 — kemajuan yang tertinggal kini MENGHENTIKAN pintu lain, jadi pencabutannya harus pasti.
        # Jalur langkah ditulis dengan INDEKS (filter `steps.<i>.seq` = seq; setara operator posisi di MongoDB): database
        # tiruan uji tidak mencabut `steps.$.…` bila update yang sama mendorong medan puncak (`timeline`).
        i = next(j for j, x in enumerate(order["steps"]) if int(x.get("seq") or 0) == int(seq))
        p = f"steps.{i}"
        res = await db.makloon_orders.update_one(
            {"id": mko_id, "saga_lock.token": token, f"{p}.seq": step.get("seq")},
            {"$set": {"updated_at": now, f"{p}.gl_status": "pending"},
             "$inc": {f"{p}.kiriman_qty": q, f"{p}.kiriman_value": nilai, f"{p}.kiriman_service": jasa,
                      f"{p}.kiriman_material": bahan, f"{p}.kiriman_n": 1},
             "$push": {f"{p}.partial_receipts": kir, "timeline": tl},
             "$unset": {f"{p}.kiriman_progress": "", "saga_lock": ""}})
        if res.matched_count != 1:
            raise HTTPException(status_code=409, detail="Kunci kiriman sudah dilepas proses lain — muat ulang order.")
    except HTTPException:
        await _saga.mark_failed("makloon_orders", mko_id, "kiriman sebagian gagal di tengah — tutup ulang GRN")
        raise
    order = await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0})
    await _preg.durable_makloon_step(order, int(seq))
    # KODE Task 7 (P-13) — roll kiriman langkah terakhir (tanpa QC kedatangan) yang lahir ber-grade non-A pindah ke varian
    # grade-nya SESUDAH tulisan akhir kiriman (mode kait, tidak menggagalkan kiriman), sebelum isi ulang backorder.
    gv = await mqc.selaraskan_grade_hasil(order, seq, [x["roll_id"] for x in kir.get("lots") or []], rq,
                                          actor.get("name", ""))
    await _sesudah(order, step, kir, grn, rq, pindah={v["product_id"] for v in gv["pindah"]})
    if gv["pindah"] or gv["peringatan"]:
        kir = {**kir, "varian_grade": gv["pindah"], "varian_grade_peringatan": gv["peringatan"]}
    return kir


async def _sesudah(order: Dict[str, Any], step: Dict[str, Any], kir: Dict[str, Any], grn: Dict[str, Any],
                   rq: Dict[str, Any], pindah: Optional[set] = None) -> None:
    """Efek samping best-effort (tidak membatalkan kiriman): rantai dokumen dan pemenuhan backorder (+ varian grade tujuan
    roll yang pindah, KODE Task 7)."""
    from services import doc_refs_service as _refs
    if kir.get("bill_id"):
        await _refs.safe_link(("vendor_bill", kir["bill_id"]), ("makloon_order", order["id"]), "settles",
                              note=f"jasa langkah {step.get('seq')} kiriman ke-{kir['n']}")
        await _refs.safe_link(("vendor_bill", kir["bill_id"]), ("goods_receipt", grn["id"]), "parent",
                              note=f"jasa kiriman ke-{kir['n']}")
    if not rq.get("qc"):
        try:
            from services.backorder_service import auto_fulfill_backorders
            await auto_fulfill_backorders(step.get("output_product_id"), order.get("entity_id") or "")
            for pid in sorted(set(pindah or ()) - {step.get("output_product_id")}):
                await auto_fulfill_backorders(pid, order.get("entity_id") or "")
        except Exception as exc:  # noqa: BLE001
            logger.warning("auto_fulfill_backorders sesudah kiriman makloon %s gagal: %s", order.get("id"), exc)
    from services.makloon_order_service import janji_ikut
    await janji_ikut(order)
