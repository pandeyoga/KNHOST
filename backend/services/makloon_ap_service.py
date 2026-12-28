"""MP-T4b — hutang jasa makloon & hasil klaim (keputusan pemilik K-63, K-64, K-78…K-81, 16 Nov 2026).

Sakelar per PT `makloon.jasa_jadi_hutang` (bawaan `saat_faktur` sejak K-82 — semua PT, pemilik 16 Nov 2026):
  * `saat_terima` (cara lama): tagihan jasa langsung `posted` saat hasil diterima (Dr 1-1350 / Cr 2-1100),
    klaim potong bon/ganti rugi selalu ke Pendapatan Klaim 4-9200.
  * `saat_faktur` (bawaan): tagihan jasa `awaiting_invoice` saat hasil diterima — Dr 1-1350 / Cr GR/IR 2-1150
    (tanpa PPN); hutang lahir saat faktur mitra dicocokkan (Dr 2-1150 + Dr PPN 1-1500 / Cr 2-1100). Klaim dibagi menurut keadaan roll hasil
    langkahnya: masih di stok → Cr Persediaan 1-1300 (biaya roll turun), dikirim lagi ke mitra (WIP) → Cr 1-1350,
    sudah keluar/terjual/susut → Cr 4-9200.
Mode dipotret di tagihan (`ap_mode`) saat lahir, sehingga jurnal ulang tidak berubah walau sakelar PT diubah kemudian.
"""
import logging
from typing import Any, Dict, List, Optional

from pymongo.errors import DuplicateKeyError

from core_utils import from_cents, new_id, now_iso, to_cents
from db import db

logger = logging.getLogger(__name__)

MODE_LAMA, MODE_FAKTUR = "saat_terima", "saat_faktur"
_OUT_STATUSES = frozenset({"in_transit_sales", "delivered", "returned_supplier", "in_transit_intercompany", "sold",
                           "consumed", "scrapped", "written_off"})


async def ap_mode(entity_id: str) -> str:
    from services.config_resolver import value_of
    v = await value_of("makloon.jasa_jadi_hutang", {"entity_id": entity_id or ""})
    return v if v in (MODE_LAMA, MODE_FAKTUR) else MODE_FAKTUR   # = bawaan registri (K-82)


# ── G6-B (MK-2) — pengaturan & akun selisih/susut ────────────────────────────────────────────────────────────────────
K_SUSUT = "makloon.susut_di_atas_toleransi"
AKUN_SELISIH_JASA = "makloon.selisih_harga_jasa"
AKUN_BEBAN_SUSUT = "makloon.beban_susut_abnormal"


async def akun_wajib(key: str, entity_id: str) -> str:
    """Kode akun pemetaan `key` untuk PT; kosong (H4: akun tidak disebut keputusan, tanpa bawaan) → 409 berkalimat."""
    from fastapi import HTTPException
    from services import gl_mapping_registry as reg
    from services.gl_mapping_service import account_for
    code = await account_for(key, entity_id or "")
    if not code:
        raise HTTPException(status_code=409, detail=(
            f'Akun "{reg.require(key)["label"]}" belum dipetakan untuk PT ini. Minta Finance memetakannya di '
            "Pengaturan › Pemetaan Akun."))
    return code


async def susut_ke_beban(entity_id: str, tanggal: str = "") -> bool:
    """O9-5 — susut di atas toleransi tanpa klaim dibebankan? Dibaca PADA tanggal hasil langkah diterima."""
    from config_registry import default_of
    from services.config_resolver import nilai_pada
    try:
        v = await nilai_pada(K_SUSUT, {"entity_id": entity_id or ""}, tanggal or None)
    except Exception:  # noqa: BLE001
        v = None
    return (default_of(K_SUSUT) if v is None else v) == "ke_beban"


def _treatment(roll: Dict[str, Any]) -> str:
    st = str(roll.get("status") or "")
    if st == "subcon":
        return "wip"
    if st in _OUT_STATUSES or float(roll.get("length_remaining") or 0) <= 0:
        return "keluar"
    return "persediaan"


def _bs_makloon(roll: Dict[str, Any]) -> bool:   # BSK — roll BS hasil makloon yang lahir bernilai 0 (spec §6.2)
    return (roll.get("bs_nilai") or {}).get("alasan") == "makloon"


async def bagi_nilai(lots: List[Dict[str, Any]], amount: float, *, naik: bool) -> Dict[str, Any]:
    """Bagi `amount` (positif) ke roll hasil satu langkah/kiriman (`lots`: roll asli + potongannya) menurut panjang awal.

    tarif = amount ÷ Σ panjang awal roll asli. Roll hidup (di stok → `persediaan`, dikirim lagi ke mitra → `wip`):
    `naik` (G6-B selisih faktur lebih mahal) → nilai baru = sisa × (biaya + tarif); turun (klaim, susut, faktur lebih murah)
    → sisa × (biaya − tarif), biaya tidak di bawah 0. Hitungan per roll dalam sen (nilai lama − nilai baru), jadi buku besar
    = Σ perubahan nilai roll. Sisa (bagian yang sudah keluar/terjual/susut + pembulatan) = `out_amount` (klaim: pendapatan
    klaim, nama lama `income_amount`)."""
    ids = [x.get("roll_id") for x in lots or [] if x.get("roll_id")]
    originals = await db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0}).to_list(2000) if ids else []
    # BSK (spec §7.1) — roll BS makloon yang lahir bernilai 0 (dan potongannya) tidak ikut menanggung, kecuali semua
    # roll begitu.
    lewati = {r["id"] for r in originals if _bs_makloon(r)}
    if lewati and len(lewati) < len(originals):
        originals = [r for r in originals if r["id"] not in lewati]
        ids = [i for i in ids if i not in lewati]
    else:
        lewati = set()
    # P1-A — hasil perbaikan: panjang yang menanggung ongkosnya = hasil perbaikannya, bukan panjang awal rollnya (`dasar`), dan
    # potongan yang lepas sebelum hasil itu diterima (`sejak`) bukan hasil jasa ini.
    dasar = {x["roll_id"]: float(x["dasar"]) for x in lots or [] if x.get("dasar")}
    sejak = {x["roll_id"]: x["sejak"] for x in lots or [] if x.get("sejak")}
    total_len = sum(dasar.get(r["id"]) or float(r.get("length_initial") or r.get("length") or 0) for r in originals)
    amount_c = to_cents(abs(float(amount or 0)))
    if total_len <= 0 or amount_c <= 0:
        return {"rate": 0.0, "inventory_amount": 0.0, "wip_amount": 0.0, "out_amount": from_cents(amount_c),
                "income_amount": from_cents(amount_c), "per_roll": []}
    rate = from_cents(amount_c) / total_len
    family = await db.inventory_rolls.find(
        {"$or": [{"id": {"$in": ids}}, {"root_roll_id": {"$in": ids}}, {"parent_roll_id": {"$in": ids}}]},
        {"_id": 0}).to_list(5000)
    if lewati:   # BSK
        family = [r for r in family if not _bs_makloon(r)]
    if sejak:
        family = [r for r in family if r["id"] in sejak or str(r.get("created_at") or "") >= max(
            sejak.get(r.get("parent_roll_id")) or "", sejak.get(r.get("root_roll_id")) or "")]
    sen = {"persediaan": 0, "wip": 0}
    hidup_persis = 0.0   # Σ sisa × tarif roll hidup TANPA pembulatan — pemisah bagian keluar nyata dari sisa sen
    per_roll: List[Dict[str, Any]] = []
    for r in sorted(family, key=lambda x: x["id"]):
        golongan = _treatment(r)
        if golongan == "keluar":
            continue
        sisa = float(r.get("length_remaining") or 0)
        biaya = float(r.get("unit_cost") or r.get("base_unit_cost") or 0)
        per = rate if naik else min(rate, biaya)
        ubah = (to_cents(sisa * (biaya + per)) - to_cents(sisa * biaya)) if naik \
            else (to_cents(sisa * biaya) - to_cents(sisa * (biaya - per)))
        hidup_persis += sisa * per
        if ubah <= 0:
            continue
        sen[golongan] += ubah
        per_roll.append({"roll_id": r["id"], "treatment": golongan, "per_unit": round(per, 6),
                         "value": from_cents(ubah)})
    out = amount_c - sen["persediaan"] - sen["wip"]
    # R2 (probe RR2) — sisa pembulatan sen per roll BUKAN bagian yang keluar: bagian keluar = nilai − Σ porsi hidup tanpa
    # pembulatan; selisih sen ditaruh di porsi roll hidup (persediaan, atau WIP bila semua roll hidup di mitra).
    out_nyata = max(amount_c - to_cents(hidup_persis), 0)
    if sen["persediaan"] or sen["wip"]:
        sen["persediaan" if sen["persediaan"] or not sen["wip"] else "wip"] += out - out_nyata
        out = out_nyata
    if out < 0:   # pembulatan sen ke atas — kurangi dari porsi persediaan, jangan biarkan sisa negatif
        sen["persediaan"] += out
        out = 0
    return {"rate": round(rate, 6), "inventory_amount": from_cents(sen["persediaan"]),
            "wip_amount": from_cents(sen["wip"]), "out_amount": from_cents(out), "income_amount": from_cents(out),
            "per_roll": per_roll}


async def claim_split(step: Dict[str, Any], amount: float) -> Dict[str, Any]:
    """Bagi nilai klaim ke roll hasil langkah (asli + potongannya) menurut panjang awal hasil — `bagi_nilai` arah turun.
    Sisa klaim (bagian yang sudah keluar, susut, pembulatan) = pendapatan klaim (`income_amount`)."""
    return await bagi_nilai(step.get("lots") or [], amount, naik=False)


async def terapkan_ke_roll(ref: str, per_roll: List[Dict[str, Any]], *, naik: bool, actor: str, alasan: str,
                           undo: bool = False, refs_field: str = "biaya_refs", total_field: str = "") -> int:
    """Naikkan (`naik`) / turunkan biaya roll sebesar porsinya; `undo` membalik. Idempoten per `ref` (larik
    `refs_field`). `total_field` (opsional) = jumlah nilai yang dicatat di roll (klaim: `claim_value_total`)."""
    from services import roll_cost_history
    n = 0
    arah = 1 if naik else -1
    for a in per_roll:
        sign = -arah if undo else arah
        cond = {"id": a["roll_id"], refs_field: ref} if undo else {"id": a["roll_id"], refs_field: {"$ne": ref}}
        before = await db.inventory_rolls.find_one({"id": a["roll_id"]}, {"_id": 0})
        inc: Dict[str, Any] = {"unit_cost": sign * float(a["per_unit"])}
        if total_field:
            inc[total_field] = -sign * float(a["value"])
        upd: Dict[str, Any] = {"$inc": inc, "$set": {"updated_at": now_iso()}}
        upd["$pull" if undo else "$push"] = {refs_field: ref}
        res = await db.inventory_rolls.update_one(cond, upd)
        if before and res.modified_count:
            await roll_cost_history.record(before, float(before.get("unit_cost") or 0) + sign * float(a["per_unit"]),
                                           alasan if not undo else f"{alasan}_undo", actor=actor,
                                           ref_type=alasan, ref_id=ref, ref_number=ref)
        n += res.modified_count
    return n


async def apply_claim_to_rolls(ref: str, per_roll: List[Dict[str, Any]], *, actor: str, undo: bool = False) -> int:
    """Turunkan (atau, `undo`, kembalikan) biaya roll sebesar porsi klaimnya. Idempoten per `ref` (SPK:langkah)."""
    return await terapkan_ke_roll(ref, per_roll, naik=False, actor=actor, alasan="makloon_claim", undo=undo,
                                  refs_field="claim_refs", total_field="claim_value_total")


def nilai_susut_abnormal(step: Dict[str, Any], claim: Dict[str, Any]) -> Dict[str, Any]:
    """G6-B (O9-5) — nilai susut hasil DI ATAS toleransi (biaya proses: susut wajar diserap hasil, susut abnormal dinilai
    dengan biaya per satuan yang sama dengan hasil baik).

    hasil wajar = perkiraan × (1 − toleransi %); susut abnormal = max(hasil wajar − hasil nyata, 0);
    nilai = nilai hasil × susut abnormal ÷ hasil wajar (sen). Toleransi = potret klaim (sama dengan yang dilihat pemutus),
    cadangan toleransi langkah."""
    e = float(step.get("expected_output_qty") or 0)
    a = float(step.get("actual_output_qty") or 0)
    tol = float(claim.get("tolerance_pct") if claim.get("tolerance_pct") is not None else step.get("tolerance_pct") or 0)
    wajar = round(e * (1 - tol / 100.0), 6)
    abnormal = round(max(wajar - a, 0.0), 6)
    nilai = from_cents(to_cents(float(step.get("output_value") or 0) * abnormal / wajar)) if wajar > 0 and abnormal > 0 \
        else 0.0
    return {"expected_qty": e, "actual_qty": a, "tolerance_pct": tol, "allowed_qty": round(wajar, 3),
            "abnormal_qty": round(abnormal, 3), "value": nilai}


async def _preflight_409(lines: List[Dict[str, Any]], *, entity_id: str, tanggal: str, source_type: str,
                         apa: str) -> None:
    """Tinjauan akhir G6 M-6 (G6-B T2-M1) — PERIKSA baris jurnal (`preflight_entry`) dengan galat yang bisa dibaca:
    akun nonaktif / tidak ada / jurnal tak sah dan periode tertutup → 409 tanpa tulisan (dulu lolos sebagai 500)."""
    from fastapi import HTTPException

    from services import gl_service as gl
    try:
        await gl.preflight_entry(lines=lines, entity_id=entity_id, date=tanggal or now_iso(), source_type=source_type)
    except ValueError as exc:   # JournalValidationError, ClosedPeriodError
        raise HTTPException(status_code=409, detail=f"Jurnal {apa} belum bisa diterbitkan: {exc}. Periksa pemetaan dan "
                                                    "status akunnya di Akuntansi. Tidak ada yang berubah.") from exc


async def siapkan_susut_abnormal(order: Dict[str, Any], step: Dict[str, Any], claim: Dict[str, Any]) -> Dict[str, Any]:
    """PERIKSA + potret perlakuan susut di atas toleransi untuk keputusan "terima dengan catatan" (tanpa tulisan).
    Pengaturan `makloon.susut_di_atas_toleransi` PT dibaca pada tanggal hasil langkah diterima. `ke_beban` dengan nilai
    > 0: akun `makloon.beban_susut_abnormal` wajib terpetakan (H4, 409), pembagian ke roll hasil menurut keadaan roll SAAT
    diputus (stok → 1-1300, di mitra → 1-1350; bagian yang sudah keluar tetap di harga pokok penjualan), baris jurnal lolos
    `preflight_entry`. → `{perlakuan, …nilai_susut_abnormal, inventory_amount, wip_amount, out_amount, per_roll, ref}`."""
    from services import gl_service as gl
    from services.book_date import tanggal_buku
    eid = order.get("entity_id") or ""
    n = nilai_susut_abnormal(step, claim)
    beban = await susut_ke_beban(eid, tanggal_buku(step["received_at"]) if step.get("received_at") else "")
    out: Dict[str, Any] = {"perlakuan": "ke_beban" if beban else "ke_hpp", **n,
                           "ref": f"{order['id']}:{step.get('seq')}:susut"}
    if not beban or n["value"] <= 0:
        return out
    await akun_wajib(AKUN_BEBAN_SUSUT, eid)
    split = await bagi_nilai(step.get("lots") or [], n["value"], naik=False)
    out.update({k: split[k] for k in ("rate", "inventory_amount", "wip_amount", "out_amount", "per_roll")})
    if float(split["inventory_amount"]) + float(split["wip_amount"]) > 0.005:
        await _preflight_409(gl.baris_susut_abnormal_makloon(out, "Susut makloon di atas toleransi"), entity_id=eid,
                             tanggal=now_iso(), source_type="makloon_susut_abnormal", apa="susut makloon di atas toleransi")
    return out


async def alasan_tolak_batal(bill: Dict[str, Any]) -> str:
    """G1-D MK-0 (N9-01) — pesan 409 bila tagihan TIDAK boleh dibatalkan dari Hutang › Tagihan; "" bila boleh.

    Tagihan jasa makloon apa pun statusnya ditolak. Nilai jasanya sudah masuk nilai kain hasil saat langkah diterima
    (Dr 1-1350 / Cr GR/IR 2-1150 atau Cr Hutang 2-1100, lalu Dr 1-1300 / Cr 1-1350 untuk roll hasil). Batal generik dulu
    hanya membalik jurnal tagihan `posted`; tagihan "menunggu faktur" lolos tanpa pembalik, sehingga sisa GR/IR SPK
    menggantung dan hutang tidak pernah lahir. Membalik GR/IR saja juga salah: roll hasil sudah membawa nilai jasa dan bisa
    sudah diteruskan, dipotong, atau terjual. Koreksi yang sejalan sudah ada di Order Makloon: cocokkan faktur (nilai
    sama) atau klaim potong bon (`claim_split` membagi menurut keadaan roll)."""
    if bill.get("bill_type") != "makloon_service":
        return ""
    mko_id = bill.get("makloon_order_id") or ""
    spk = ((await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0, "mko_number": 1})) or {}).get("mko_number") \
        if mko_id else ""
    seq = bill.get("step_seq")
    letak = f"SPK {spk or mko_id or '-'}" + (f" langkah {seq}" if seq not in (None, "") else "")
    nomor = bill.get("bill_number") or bill.get("id") or ""
    if bill.get("repair_order_id"):   # P1-A — ongkos perbaikan di mitra
        return (f"Tagihan {nomor} adalah ongkos perbaikan {bill.get('repair_number') or ''} yang sudah masuk nilai roll hasilnya, jadi "
                "tidak bisa dibatalkan dari sini." + (" Bila nilainya berbeda dari faktur mitra, buka Perbaikan itu lalu cocokkan "
                                                       "fakturnya; selisihnya ikut disesuaikan." if bill.get("status") == "awaiting_invoice" else ""))
    if bill.get("status") == "awaiting_invoice":
        return (f"Tagihan jasa makloon {nomor} sedang menunggu faktur mitra: nilai jasanya sudah masuk nilai kain hasil "
                f"{letak} (GR/IR per SPK), jadi tidak bisa dibatalkan dari Hutang › Tagihan. Bila faktur mitra datang "
                f"dengan nilai yang sama, buka Order Makloon › {letak} › Cocokkan faktur. Bila jasanya harus dikurangi "
                "atau tidak jadi ditagih, ajukan klaim potong bon di Order Makloon supaya GR/IR, WIP, dan nilai "
                "persediaan tetap sejalan.")
    # W2-004 — tagihan terposting (dan status lain) — pesan lama dipertahankan, ditambah letak SPK.
    return (f"Tagihan jasa makloon {nomor} sudah diserap ke nilai hasil makloon ({letak}) — tidak bisa dibatalkan dari "
            "sini. Koreksi lewat Order Makloon (klaim potong bon) agar utang, WIP dan nilai persediaan tetap sejalan.")


def _lots_tagihan(step: Dict[str, Any], bill: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Roll hasil yang dinilai tagihan jasa ini: kiriman per kiriman (G6-B T5) → roll kiriman itu; selain itu roll
    hasil penerimaan akhir langkah (tanpa roll kiriman per kiriman) — atau, bila langkah ditutup tanpa hasil tambahan,
    roll kiriman yang menanggung nilai tagihan akhir."""
    for k in step.get("partial_receipts") or []:
        if k.get("bill_id") and k.get("bill_id") == bill.get("id"):
            return list(k.get("lots") or [])
    # R1 — tagihan langkah (akhir) hanya menilai roll penerimaan akhir; roll kiriman per kiriman punya tagihannya sendiri.
    akhir = [x for x in step.get("lots") or [] if not x.get("kiriman_ke")]
    # R2 (I-1) — langkah DITUTUP tanpa hasil tambahan: nilai tagihan akhir (jasa lot/borongan) sudah dibagi ke roll
    # kiriman lewat nilai penutup, jadi roll kiriman itulah yang menanggung selisih fakturnya.
    if not akhir and step.get("tutup_kiriman"):
        return list(step.get("lots") or [])
    return akhir


async def _tagihan_langkah(order: Dict[str, Any], step: Dict[str, Any], seq: int, bill_id: str = "") -> Dict[str, Any]:
    """Tagihan jasa langkah yang dipilih (`bill_id`, bawaan tagihan langkah); wajib milik SPK & langkah ini (N2)."""
    from fastapi import HTTPException
    bid = bill_id or step.get("service_bill_id") or "-"
    bill = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    if bill and ((bill.get("makloon_order_id") or bill.get("repair_order_id")) != order["id"] or int(bill.get("step_seq") or 0) != int(seq)):
        bill = None
    if not bill or bill.get("ap_mode") != MODE_FAKTUR:
        raise HTTPException(status_code=409, detail=f"Langkah {seq} tidak punya tagihan jasa yang menunggu faktur.")
    return bill


async def _siapkan_selisih(order: Dict[str, Any], step: Dict[str, Any], bill: Dict[str, Any], *, selisih: float,
                           net: float, tol: float, jalur: str, tanggal: str) -> Dict[str, Any]:
    """PERIKSA + potret selisih faktur (O9-2 b), TANPA tulisan: bagi ke roll hasil tagihan menurut keadaan roll saat ini,
    akun selisih wajib terpetakan bila ada bagian yang sudah keluar (H4), dan baris jurnalnya lolos `preflight_entry`
    (pemetaan, akun aktif, periode). → potret `invoice_variance`."""
    from services import gl_service as gl
    eid = bill.get("entity_id") or order.get("entity_id") or ""
    split = await bagi_nilai(_lots_tagihan(step, bill), abs(selisih), naik=selisih > 0)
    if float(split.get("out_amount") or 0) > 0.005:
        await akun_wajib(AKUN_SELISIH_JASA, eid)
    desc = f"Selisih faktur jasa makloon {bill.get('bill_number') or ''}".strip()
    await _preflight_409(gl.baris_selisih_faktur_makloon(split, selisih, desc), entity_id=eid, tanggal=tanggal,
                         source_type="subcon_invoice_variance", apa="selisih faktur jasa makloon")
    expected = round(float(bill.get("net_amount") or 0), 2)
    return {"amount": round(selisih, 2), "pct": round(selisih / expected * 100, 4) if expected else None,
            "tolerance_pct": tol, "path": jalur, "invoice_net_amount": round(net, 2),
            "ref": f"{bill['id']}:selisih_faktur", "at": now_iso(),
            "split": {k: split[k] for k in ("rate", "inventory_amount", "wip_amount", "out_amount", "per_roll")}}


async def terapkan_selisih_faktur(bill: Dict[str, Any], actor: str = "system") -> int:
    """EFEK selisih faktur: biaya roll naik/turun sebesar potret `invoice_variance.split.per_roll` (idempoten per ref)."""
    iv = bill.get("invoice_variance") or {}
    if abs(float(iv.get("amount") or 0)) <= 0.005:
        return 0
    return await terapkan_ke_roll(iv.get("ref") or f"{bill['id']}:selisih_faktur", (iv.get("split") or {}).get(
        "per_roll") or [], naik=float(iv["amount"]) > 0, actor=actor, alasan="makloon_selisih_faktur")


def _rp(v: float) -> str:
    from core_utils import rupiah
    return rupiah(v)


def _persen(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".").replace(".", ",")


#: G6-B (O9-2) — kontrol dua orang yang dipakai memutus selisih faktur di atas toleransi: aksi "Tagihan pemasok" yang
#: sudah ada (izin `vendor_bill.approve`; bawaan dua orang, kelompok B; pola longgar M7 a & O0-1).
AKSI_KONTROL = "tagihan_pemasok"


async def _order_langkah(mko_id: str, seq: int) -> tuple:
    from fastapi import HTTPException
    order = await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0})
    if not order:   # P1-A — perbaikan di mitra dibaca sebagai order satu langkah
        from services import repair_tagihan_service as _rt
        ro = await db.repair_orders.find_one({"id": mko_id}, {"_id": 0})
        if ro and int(seq) == _rt.SEQ:
            return _rt.sebagai_langkah(ro)
        raise HTTPException(status_code=404, detail="Order makloon tidak ditemukan")
    step = next((s for s in order.get("steps") or [] if int(s.get("seq") or 0) == int(seq)), None)
    if not step:
        raise HTTPException(status_code=404, detail=f"Langkah {seq} tidak ditemukan")
    return order, step


def _sebut(bill: Dict[str, Any], seq: int) -> str:
    """Awalan catatan: langkah SPK disebut, perbaikan tidak punya langkah."""
    return "" if bill.get("repair_order_id") else f"Langkah {seq}: "


async def _catat_order(order: Dict[str, Any], step: Dict[str, Any], seq: int, bill: Dict[str, Any], *, event: str, note: str, status: str,
                       oleh: str = "", isi: Optional[Dict[str, Any]] = None) -> None:
    """Riwayat dan status faktur di dokumen yang jasanya ditagih: langkah SPK, atau perbaikan di mitra (P1-A)."""
    kolom = {"service_invoice_status": status, **(isi or {})}
    if bill.get("repair_order_id"):
        from services import repair_tagihan_service as _rt
        return await _rt.catat(order["id"], note, kolom, oleh)
    now = now_iso()
    # `$set` lebih dulu: database tiruan (mongomock) salah menerapkan operator posisi bila `$push` mendahuluinya.
    upd: Dict[str, Any] = {"$set": {"updated_at": now}, "$push": {"timeline": {"at": now, "event": event, "note": note}}}
    if bill["id"] == step.get("service_bill_id"):
        upd["$set"].update({f"steps.$.{k}": v for k, v in kolom.items()})
    await db.makloon_orders.update_one({"id": order["id"], "steps.seq": int(seq)}, upd)


def _menunggu(bill: Dict[str, Any]) -> bool:
    return (bill.get("invoice_variance_request") or {}).get("status") == "menunggu"


async def match_invoice(mko_id: str, seq: int, data: Dict[str, Any], *, actor_name: str = "system",
                        actor: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """MP-T4b (K-78) — cocokkan faktur mitra ke tagihan jasa langkah yang `awaiting_invoice`; G6-B (O9-2 b) — dengan
    selisih.

    Selisih nilai jasa di faktur (tanpa PPN) terhadap nilai tagihan sesudah potongan klaim:
      * ≤ Rp 1 → pembulatan;
      * beda kecil menurut `isi_tagihan.ambang` (PP-12: batas rupiahnya sama dengan tagihan dari PO; persennya
        `makloon.toleransi_selisih_faktur_pct`, dibaca pada tanggal faktur) → dicocokkan
        langsung; selisihnya dibagi ke roll hasil (stok → 1-1300, di mitra → 1-1350, sudah keluar → akun
        `makloon.selisih_harga_jasa`) dan menjadi hutang;
      * di atasnya → tanpa alasan ditolak (400); dengan alasan DIAJUKAN (`ajukan_selisih`) dan diputus pemegang
        `vendor_bill.approve` (`putus_selisih`).
    Tagihan menjadi `posted` (hutang = nilai diterima + selisih + PPN); jurnal Dr GR/IR 2-1150 + Dr PPN Masukan 1-1500 /
    Cr Hutang 2-1100 dan jurnal selisih lewat jalur posting durable langkah."""
    from fastapi import HTTPException
    from services import isi_tagihan as isi
    order, step = await _order_langkah(mko_id, seq)
    bill = await _tagihan_langkah(order, step, seq, str(data.get("bill_id") or ""))
    if bill.get("status") != "awaiting_invoice":
        raise HTTPException(status_code=409, detail=f"Tagihan {bill.get('bill_number')} sudah dicocokkan dengan faktur "
                                                    f"{bill.get('supplier_invoice_no') or ''}.".replace(" .", "."))
    if _menunggu(bill):
        raise HTTPException(status_code=409, detail=(
            f"Faktur untuk tagihan {bill.get('bill_number')} sedang menunggu persetujuan selisih. Putuskan dulu "
            "(setujui atau tolak) sebelum mencocokkan lagi."))
    inv_no = str(data.get("supplier_invoice_no") or "").strip()
    if not inv_no:
        raise HTTPException(status_code=400, detail="Isi nomor faktur mitra.")
    net, ppn = round(float(data.get("net_amount") or 0), 2), round(float(data.get("ppn_amount") or 0), 2)
    expected = round(float(bill.get("net_amount") or 0), 2)
    entity_id = bill.get("entity_id") or order.get("entity_id") or ""
    # PP-12 — nomor, tanggal, jatuh tempo (termin kontrak/mitra), PPN, dan bulan diperiksa aturan yang sama dengan tagihan lain.
    kolom = await _isi_faktur(order, step, bill, inv_no=inv_no, tanggal=str(data.get("invoice_date") or ""), net=net, ppn=ppn)
    tanggal = kolom["invoice_date"]
    await isi.periksa_bulan(bill, "faktur jasa makloon")
    selisih = round(net - expected, 2)
    iv: Dict[str, Any] = {}
    bulat = 0.0
    if abs(selisih) <= 1.0:   # pembulatan: hutangnya tetap sebesar fakturnya (sen diabaikan)
        bulat = selisih if abs(selisih) >= 1.0 else 0.0
    else:
        a = await isi.ambang(entity_id, jasa=True, tanggal=tanggal)
        tol = a["harga_pct"]
        if isi.ukuran_beda(selisih, expected, a) == "besar":
            alasan = str(data.get("alasan") or "").strip()
            if len(alasan) < 5:
                pct = _persen(abs(selisih) / expected * 100) if expected else "-"
                raise HTTPException(status_code=400, detail=(
                    f"Nilai jasa di faktur {_rp(net)} tidak sama dengan nilai yang diterima {_rp(expected)} (sesudah "
                    f"potongan klaim): selisih {_rp(abs(selisih))} ({pct} %) di atas toleransi {_persen(tol)} % PT "
                    f"ini{_batas_rp(a)}. Untuk mengajukannya ke penyetuju tagihan pemasok, isi alasan selisih (minimal 5 huruf); "
                    "atau selesaikan dulu lewat tarif atau klaim."))
            return await ajukan_selisih(order, step, seq, bill, inv_no=inv_no, tanggal=tanggal, net=net, ppn=ppn,
                                        tol=tol, alasan=alasan, actor=actor or {"name": actor_name, "id": ""})
        iv = await _siapkan_selisih(order, step, bill, selisih=selisih, net=net, tol=tol, jalur="otomatis",
                                    tanggal=tanggal)
    return await _jalankan_cocok(order, step, seq, bill, kolom=kolom, iv=iv, bulat=bulat, actor_name=actor_name,
                                 syarat={"invoice_variance_request.status": {"$ne": "menunggu"}})


#: Saran bila nomor faktur mitranya sudah dicatat (P1-A RP1): satu faktur yang menagih beberapa pekerjaan masih dicatat per pekerjaan.
SARAN_KEMBAR = ("Jangan dicocokkan dua kali, nanti hutangnya dobel. Periksa nomornya, atau bila satu faktur menagih beberapa pekerjaan, "
                "tambahkan akhiran pada nomornya (mis. -1, -2).")


def _batas_rp(a: Dict[str, float]) -> str:
    return f" atau di atas {_rp(a['paling_besar_rp'])}" if a.get("paling_besar_rp") else ""


async def _termin_jasa(step: Dict[str, Any]) -> str:
    """Termin yang disepakati di kontrak tarif langkahnya; kosong = termin di data mitra."""
    if not step.get("contract_id"):
        return ""
    from services.contract_service import get_contract
    return ((await get_contract(step["contract_id"])) or {}).get("payment_term_code") or ""


async def _isi_faktur(order: Dict[str, Any], step: Dict[str, Any], bill: Dict[str, Any], *, inv_no: str, tanggal: str, net: float,
                      ppn: float) -> Dict[str, Any]:
    """PP-12 (PG-512, 532, 1107) — kolom tagihan jasa dari faktur mitranya: nomor, tanggal faktur, jatuh tempo, NPWP, DPP, PPN."""
    from services import isi_tagihan as isi
    eid = bill.get("entity_id") or order.get("entity_id") or ""
    k = await isi.kepala(entity_id=eid, pihak_id=bill.get("supplier_id") or "", nomor=inv_no, tanggal=tanggal, termin=await _termin_jasa(step),
                         kecuali=bill["id"], saran_ganda=SARAN_KEMBAR)
    p = await isi.pajak(eid, k["bill_date"], isi.sen(net), ppn=ppn or None, tax_mode="ppn" if ppn else "non_ppn", pemasok=k.pop("pihak"))
    k["invoice_date"] = k.pop("bill_date")   # `bill_date` tagihan jasa = hari hasilnya diterima
    p.pop("grand_total")
    p.pop("net_amount")
    return {**k, **p, "tax_mode": "ppn" if ppn else "non_ppn"}


#: Isian penerimaan yang hanya menyangkut tagihannya: boleh dibetulkan saat penerimaan yang terhenti diulang. Kain, roll, dan ongkosnya
#: tidak: bahannya sudah terpakai dan ongkosnya sudah lewat pemeriksaan persetujuan.
ISIAN_TAGIHAN = ("ppn", "supplier_invoice_no")


async def periksa_terima(order: Dict[str, Any], step: Dict[str, Any], data: Dict[str, Any], neto: float) -> None:
    """Untuk PT yang menagih "saat terima": nomor faktur dan PPN yang diketik di penerimaan diperiksa SEBELUM bahannya terpakai, terhadap
    ongkos yang akan ditagih (`neto` = yang diketik, atau hitungan tarif kontraknya dari hasil nyata). Ditolak = tidak ada yang berubah."""
    eid = order.get("entity_id") or ""
    if await ap_mode(eid) != MODE_FAKTUR and (float(data.get("ppn") or 0) or str(data.get("supplier_invoice_no") or "").strip()):
        await kolom_terima(eid, step, mode=MODE_LAMA, neto=neto, ppn=round(float(data.get("ppn") or 0), 2), nomor=data.get("supplier_invoice_no"))


async def kolom_terima(entity_id: str, step: Dict[str, Any], *, mode: str, neto: float, ppn: float = 0.0, nomor: Any = "",
                       kecuali: str = "", mitra_id: str = "", tanggal: Any = "") -> Dict[str, Any]:
    """Kolom tagihan jasa yang langsung menjadi hutang saat hasil diterima (cara "saat terima"): isinya diperiksa seperti faktur. Cara
    "saat faktur": nomor, PPN, dan jatuh temponya datang bersama faktur mitra."""
    if mode == MODE_FAKTUR:
        return {"nomor_kunci": ""}
    from services import isi_tagihan as isi
    k = await isi.kepala(entity_id=entity_id, pihak_id=mitra_id or step.get("makloon_id") or "", nomor=nomor, tanggal=tanggal,
                         jarak=not tanggal, termin=await _termin_jasa(step), kecuali=kecuali, saran_ganda=SARAN_KEMBAR)
    p = await isi.pajak(entity_id, k.pop("bill_date"), isi.sen(neto), ppn=ppn or None, tax_mode="ppn" if ppn else "non_ppn", pemasok=k.pop("pihak"))
    p.pop("net_amount")
    return {**k, **p}


async def ajukan_selisih(order: Dict[str, Any], step: Dict[str, Any], seq: int, bill: Dict[str, Any], *, inv_no: str,
                         tanggal: str, net: float, ppn: float, tol: float, alasan: str,
                         actor: Dict[str, Any]) -> Dict[str, Any]:
    """G6-B (O9-2) — selisih di atas toleransi menjadi PENGAJUAN di tagihan (`invoice_variance_request`), tanpa jurnal
    dan tanpa mengubah biaya roll (periode tanggal faktur sudah diperiksa `match_invoice`). Pembagian ke roll dan akun
    selisih (H4) diperiksa saat DIPUTUS, menurut keadaan roll saat itu — penyetuju (Finance) yang bisa memetakan akunnya.
    Potret kontrol dua orang saat diajukan (`02` §2.3)."""
    from fastapi import HTTPException
    from services import dual_control as _dc
    expected = round(float(bill.get("net_amount") or 0), 2)
    selisih = round(net - expected, 2)
    eid = bill.get("entity_id") or order.get("entity_id") or ""
    now = now_iso()
    rq = {"id": new_id("ivr"), "status": "menunggu", "supplier_invoice_no": inv_no, "invoice_date": tanggal, "net_amount": net,
          "ppn_amount": ppn, "amount": selisih, "pct": round(selisih / expected * 100, 4) if expected else None,
          "tolerance_pct": tol, "alasan": alasan, "requested_by": actor.get("name", ""),
          "requested_by_id": actor.get("id", ""), "requested_at": now,
          "kontrol_potret": await _dc.potret_keputusan(AKSI_KONTROL, eid, abs(selisih)),
          # T3-I3 — keterangan baris papan Pusat Persetujuan `vendor_bill` (tempat memutusnya).
          "keterangan": (f"Selisih faktur jasa makloon {'+' if selisih > 0 else '−'}{_rp(abs(selisih))} — putuskan di "
                         + (f"Perbaikan {order.get('number') or ''}" if bill.get("repair_order_id") else
                            f"Order Makloon {order.get('mko_number') or ''} langkah {seq}") + f". Alasan: {alasan}")}
    res = await db.vendor_bills.update_one(
        {"id": bill["id"], "status": "awaiting_invoice", "invoice_variance_request.status": {"$ne": "menunggu"}},
        {"$set": {"invoice_variance_request": rq, "updated_at": now}})
    if not res.modified_count:
        raise HTTPException(status_code=409, detail="Tagihan berubah — muat ulang.")
    await _catat_order(order, step, seq, bill, event="service_invoice_variance_requested", status="menunggu_persetujuan", oleh=actor.get("name", ""),
                       note=f"{_sebut(bill, seq)}faktur {inv_no} untuk {bill.get('bill_number')} berselisih "
                            f"{'+' if selisih > 0 else '−'}{_rp(abs(selisih))} di atas toleransi — diajukan oleh "
                            f"{actor.get('name', '')}: {alasan}")
    return {"bill_id": bill["id"], "status": "menunggu_persetujuan", "selisih": selisih,
            "grand_total": round(net + ppn, 2), "kontrol_dua_orang": rq["kontrol_potret"]["dua_orang"]}


async def putus_selisih(mko_id: str, seq: int, bill_id: str, *, setuju: bool, actor: Dict[str, Any],
                        catatan: str = "", request_id: str = "", nominal: Optional[float] = None) -> Dict[str, Any]:
    """G6-B (O9-2) — putuskan pengajuan selisih faktur. Setuju: kontrol dua orang aksi `tagihan_pemasok` (pembanding =
    pengaju, potret saat diajukan), PERIKSA ulang (periode tanggal faktur, pembagian menurut keadaan roll SAAT diputus,
    akun selisih) lalu pencocokan seperti selisih otomatis (jalur `disetujui`). Tolak: catatan wajib; pengajuan pindah ke
    riwayat dan tagihan kembali menunggu faktur.

    Putaran perbaikan 1 (T3-I1) — keputusan BERVERSI: tubuh membawa id pengajuan (`request_id`) dan nominal selisih yang
    dilihat pemutus (`nominal`); pengajuan yang sudah diganti / nominal berbeda → 409, dan CAS tagihan mensyaratkan id
    pengajuan yang sama. Setuju juga menolak (409) bila nilai jasa diterima tagihan bergeser sejak diajukan (mis. klaim
    potong bon atas tagihan yang menunggu faktur), karena selisihnya tidak lagi sama dengan yang diajukan."""
    from fastapi import HTTPException
    from services import dual_control as _dc
    from services import isi_tagihan as isi
    order, step = await _order_langkah(mko_id, seq)
    bill = await _tagihan_langkah(order, step, seq, bill_id)
    rq = bill.get("invoice_variance_request") or {}
    if bill.get("status") != "awaiting_invoice" or rq.get("status") != "menunggu":
        raise HTTPException(status_code=409, detail="Tidak ada selisih faktur yang menunggu persetujuan pada tagihan ini.")
    if not request_id:
        raise HTTPException(status_code=400, detail="Muat ulang layar: pengajuan selisih yang diputus tidak disebut.")
    jumlah = round(float(rq.get("amount") or 0), 2)
    if request_id != rq.get("id") or (nominal is not None and abs(round(float(nominal), 2) - jumlah) > 0.005):
        raise HTTPException(status_code=409, detail=(
            f"Pengajuan selisih faktur tagihan {bill.get('bill_number')} sudah berubah: sekarang selisih "
            f"{'+' if jumlah > 0 else '−'}{_rp(abs(jumlah))} (faktur {rq.get('supplier_invoice_no') or '-'}, diajukan "
            f"{rq.get('requested_by') or '-'}). Muat ulang lalu periksa nominalnya sebelum memutus."))
    if setuju and abs(round(float(rq.get("net_amount") or 0) - float(bill.get("net_amount") or 0), 2) - jumlah) > 0.005:
        raise HTTPException(status_code=409, detail=(
            f"Nilai jasa yang diterima tagihan {bill.get('bill_number')} berubah sejak selisih diajukan (sekarang "
            f"{_rp(float(bill.get('net_amount') or 0))}, mis. karena klaim potong bon), jadi selisihnya tidak lagi "
            f"{_rp(abs(jumlah))}. Tolak pengajuan ini, lalu cocokkan faktur lagi dengan nilai yang baru."))
    catatan = (catatan or "").strip()
    eid = bill.get("entity_id") or order.get("entity_id") or ""
    # Putaran perbaikan 1 (T3-I2; `02` §3.1 Z4) — wewenang memutus = izin + Aturan Persetujuan `vendor_bill` dengan
    # nominal SELISIH, sama dengan persetujuan tagihan pemasok biasa (`routers/vendor_bills.approve_vendor_bill`).
    # Tolak: izin sudah diperiksa router (`vendor_bill.approve`), jadi hanya batas peran aturannya yang dinilai.
    from services import approval_policy_service as _aps
    await _aps.assert_can_decide("vendor_bill", eid, abs(jumlah), actor, action="approve" if setuju else "reject",
                                 check_permission=setuju)
    now = now_iso()
    jejak = {**{k: v for k, v in rq.items() if k != "status"}, "status": "disetujui" if setuju else "ditolak",
             "diputus_oleh": actor.get("name", ""), "diputus_oleh_id": actor.get("id", ""), "diputus_pada": now,
             "catatan": catatan}
    if not setuju:
        if len(catatan) < 5:
            raise HTTPException(status_code=400, detail="Alasan penolakan wajib diisi (minimal 5 huruf).")
        res = await db.vendor_bills.update_one(
            {"id": bill["id"], "status": "awaiting_invoice", "invoice_variance_request.status": "menunggu",
             "invoice_variance_request.id": request_id},
            {"$unset": {"invoice_variance_request": ""}, "$set": {"updated_at": now},
             "$push": {"invoice_variance_history": jejak}})
        if not res.modified_count:
            raise HTTPException(status_code=409, detail="Tagihan berubah — muat ulang.")
        await _catat_order(order, step, seq, bill, event="service_invoice_variance_rejected", status="menunggu_faktur", oleh=actor.get("name", ""),
                           note=f"{_sebut(bill, seq)}selisih faktur {rq.get('supplier_invoice_no')} ({bill.get('bill_number')}) ditolak "
                                f"oleh {actor.get('name', '')}: {catatan}")
        return {"bill_id": bill["id"], "status": "awaiting_invoice", "keputusan": "ditolak"}
    # PERIKSA dulu (tanpa tulisan): periode tanggal faktur, pembagian menurut keadaan roll sekarang, akun selisih (H4).
    kolom = await _isi_faktur(order, step, bill, inv_no=rq.get("supplier_invoice_no") or "", tanggal=rq.get("invoice_date") or "",
                              net=float(rq["net_amount"]), ppn=float(rq.get("ppn_amount") or 0))
    await isi.periksa_bulan(bill, "faktur jasa makloon")
    iv = await _siapkan_selisih(order, step, bill, selisih=float(rq["amount"]), net=float(rq["net_amount"]),
                                tol=float(rq.get("tolerance_pct") or 0), jalur="disetujui",
                                tanggal=rq.get("invoice_date") or "")
    # Kontrol dua orang sesudah PERIKSA: jejak "putus sendiri" hanya tercatat untuk keputusan yang benar-benar dijalankan.
    await _dc.tolak_bila_pelaku_sama(
        AKSI_KONTROL, {**rq, "id": bill["id"], "number": bill.get("bill_number") or "", "entity_id": eid}, actor, eid,
        nominal=abs(float(rq.get("amount") or 0)), pengaju=[rq.get("requested_by_id"), rq.get("requested_by")],
        dua_orang=_dc.dua_orang_dari(rq.get("kontrol_potret")), tindakan="approve")
    iv.update({"alasan": rq.get("alasan") or "", "diajukan_oleh": rq.get("requested_by") or "",
               "disetujui_oleh": actor.get("name", ""), "disetujui_pada": now, "catatan": catatan})
    out = await _jalankan_cocok(
        order, step, seq, bill, kolom=kolom, iv=iv, actor_name=actor.get("name", ""),
        syarat={"invoice_variance_request.status": "menunggu", "invoice_variance_request.id": request_id},
        tambahan={"$unset": {"invoice_variance_request": ""}, "$push": {"invoice_variance_history": jejak}})
    return {**out, "keputusan": "disetujui"}


async def _tuntaskan_cocok(bill: Dict[str, Any]) -> tuple:
    """Sesudah tagihannya terposting: SPK ditandai cocok, biaya roll disesuaikan, jurnal, lalu potongan uang muka. Aman
    diulang. → (hasil jurnal, hasil potongan)."""
    from services import ap_payment_service as _aps
    from services import posting_registry as _preg
    c = bill["cocok_belum_tuntas"]
    mko_id, seq = c["mko_id"], c["seq"]
    order, step = await _order_langkah(mko_id, seq)
    if not any(t.get("note") == c["catatan"] for t in order.get("timeline") or []):
        await _catat_order(order, step, seq, bill, event="service_invoice_matched", note=c["catatan"], status="cocok", oleh=c["oleh"],
                           isi={"supplier_invoice_no": bill.get("supplier_invoice_no")})
    await terapkan_selisih_faktur(bill, c["oleh"])
    if bill.get("repair_order_id"):   # P1-A
        from services import repair_tagihan_service as _rt
        jr = await _rt.durable(mko_id)
    else:
        jr = await _preg.durable_makloon_step(await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0}), seq)
    # G5-B (O9-3) — mitra yang dibayar di muka: uang mukanya dipotong saat faktur jasa dicocokkan (hutang baru lahir);
    # tidak pernah menggagalkan pencocokan (dilewati → diusulkan lagi saat tagihan dibayar).
    potong = await _aps.potong_saat_faktur(bill["id"], {"name": c["oleh"], "id": ""})
    await db.vendor_bills.update_one({"id": bill["id"]}, {"$unset": {"cocok_belum_tuntas": ""}})
    return jr, potong


async def sapu_cocok_faktur(sejak: str, sebelum: str) -> int:
    """G7-T3 — penyapu berkala (`niat.sapu`): faktur jasa yang tagihannya sudah terposting tetapi prosesnya mati sebelum jurnal
    atau potongan uang mukanya. → jumlah tagihan yang dituntaskan."""
    beres = 0
    async for bill in db.vendor_bills.find({"cocok_belum_tuntas": {"$exists": True}, "status": {"$in": ["posted", "paid"]},
                                            "updated_at": {"$gt": sejak, "$lt": sebelum}}, {"_id": 0}):
        try:
            await _tuntaskan_cocok(bill)
            beres += 1
        except Exception as exc:  # noqa: BLE001 — satu kegagalan tidak menghentikan sisanya; dicoba lagi putaran berikutnya
            logger.warning("[makloon] faktur jasa %s belum dituntaskan: %s", bill["id"], getattr(exc, "detail", None) or exc)
    return beres


async def _jalankan_cocok(order: Dict[str, Any], step: Dict[str, Any], seq: int, bill: Dict[str, Any], *, kolom: Dict[str, Any],
                          iv: Dict[str, Any], actor_name: str, bulat: float = 0.0,
                          syarat: Optional[Dict[str, Any]] = None,
                          tambahan: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """NIAT/EFEK/JURNAL pencocokan (sesudah PERIKSA): CAS tagihan `awaiting_invoice` → `posted` dengan potret selisih
    (`syarat`/`tambahan` = saringan & tulisan tambahan pemanggil), langkah ditandai cocok, biaya roll disesuaikan, jurnal
    lewat `durable_makloon_step`, lalu potongan uang muka."""
    from fastapi import HTTPException
    mko_id = order["id"]
    expected = round(float(bill.get("net_amount") or 0), 2)
    selisih = round(float(iv.get("amount") or 0), 2)
    now = now_iso()
    inv_no, grand = kolom["supplier_invoice_no"], round(expected + selisih + bulat + kolom["ppn_amount"], 2)
    patch = {"status": "posted", **kolom, "grand_total": grand, "invoice_matched_at": now, "invoice_matched_by": actor_name, "updated_at": now}
    if bulat:
        patch["pembulatan_faktur"] = bulat
    if iv:
        patch["invoice_variance"] = iv
    catatan = f"{_sebut(bill, seq)}faktur {inv_no} dicocokkan ke {bill.get('bill_number')} oleh {actor_name}"
    if selisih:
        catatan += f" — selisih {'+' if selisih > 0 else '−'}{_rp(abs(selisih))} ({iv.get('path')})"
    patch["cocok_belum_tuntas"] = {"mko_id": mko_id, "seq": int(seq), "catatan": catatan, "oleh": actor_name}
    tulis: Dict[str, Any] = {"$set": patch, **(tambahan or {})}
    # CAS: hanya pemenang yang memindah tagihan dari `awaiting_invoice`; SPK & jurnal sesudahnya idempoten dan, bila
    # prosesnya mati, dituntaskan `sapu_cocok_faktur` selama tanda `cocok_belum_tuntas` masih ada (G7-T3).
    try:
        res = await db.vendor_bills.update_one({"id": bill["id"], "status": "awaiting_invoice",
                                                "net_amount": bill.get("net_amount"), **(syarat or {})}, tulis)
        if not res.modified_count:
            raise HTTPException(status_code=409, detail="Tagihan berubah — muat ulang.")
    except DuplicateKeyError as exc:   # nomor faktur yang sama baru saja disimpan di tagihan lain mitra ini (`uq_supplier_invoice`)
        from services.isi_tagihan import pesan_nomor_ganda
        raise HTTPException(status_code=409, detail=pesan_nomor_ganda(inv_no, saran=SARAN_KEMBAR)) from exc
    jr, potong = await _tuntaskan_cocok(await db.vendor_bills.find_one({"id": bill["id"]}, {"_id": 0}) or {})
    fresh = await db.vendor_bills.find_one({"id": bill["id"]}, {"_id": 0, "status": 1}) or {}
    return {"bill_id": bill["id"], "status": fresh.get("status") or "posted",
            "grand_total": grand, "selisih": selisih, "due_date": kolom["due_date"],
            "selisih_jalur": iv.get("path") or "", "gl_status": jr.get("gl_status"), "gl_error": jr.get("gl_error"),
            "potongan_uang_muka": potong}
