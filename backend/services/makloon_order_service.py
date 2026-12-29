"""M3 + FASE D — Makloon Order service: orkestrasi transaksi subkontrak (Procure→Process→Pay).

Alur (per step, reuse engine roll-SSOT + GL Fase M2):
  1) issue  : bahan `available` → `subcon` (WIP-at-vendor) + JE Dr WIP / Cr Persediaan.
  2) service: tagihan JASA makloon (vendor_bill ber-makloon_id) + JE Dr WIP+PPN / Cr Hutang.
  3) receive: konsumsi roll subcon (retire) → roll output baru (+barang sisa) `available`,
              LOT manual per roll + JE Dr Persediaan / Cr WIP (clear WIP → HPP output).
Rantai berlapis: output step-k jadi input step-(k+1) (unit_cost roll membawa HPP akumulatif).

FASE D (PS-03/PS-04/PS-08/PS-11 · keputusan D-04/D-05/D-07/D-09) menambahkan:
  * **Rantai dipaksa sistem** — output langkah N WAJIB = input langkah N+1; produk output
    wajib ditentukan per langkah (KN_18 §5.2).
  * **Kontrak mitra** (`supplier_contracts`) sebagai SSOT tarif (basis bebas + formula
    custom), **susut standar** (D-05) dan **toleransi selisih** (D-09) per mitra/kontrak.
  * **Estimasi berbasis GSM + lebar + susut** dengan angka antara yang bisa diaudit
    (`services/makloon_calc_service.py`); `yield_factor` hanya override sadar + alasan.
  * **Jejak konversi satuan** pada issue & receive (D-07) — mitra boleh memakai satuan
    sendiri (kg/bale/roll) dan sistem menyimpan doc↔base.
  * **Selisih & klaim** (`steps[].claim`) dengan approval manajer/admin dan konsekuensi
    potong bon / tagih ganti rugi / terima dengan catatan.
  * **HPP berjenjang** per langkah (`costing.steps[]`).
"""
import copy
import logging
from typing import Any, Awaitable, Callable, Dict, List, Optional

from fastapi import HTTPException

from db import db
from services import pintu_status
from services import dual_qty_service as _dual  # FASE U — dua satuan (roll + ukuran)
from core_utils import from_cents, new_id, now_iso, parse_decimal, safe_doc, rupiah
from services import stock_bucket_service as sb
from services import gl_service as gl
from services import contract_service as cs
from services import makloon_calc_service as mcalc
from services import makloon_claim_service as mclaim
from services import makloon_issue_rolls as mir     # issue per roll (pilih/pindai)
from services import makloon_receipt_qc as mqc      # hasil langkah terakhir = barang PO (karantina/journey)
from services import uom_rules_service as uomr
from services.roll_service import create_inbound_roll
from services.process_recipe_service import compute_forecast
from services import line_scope as _lines      # FASE L — satu pintu normalisasi lini
from services import master_registry as mreg   # FASE T — satu pembaca master tahapan
from services import placement_rules as _pr
from services import makloon_po_bahan as mpb      # PO bahan "Beli + Proses": diperiksa dulu, dibuat sesudah ordernya tersimpan
from services import makloon_persetujuan as mpj   # G1-H — batas persetujuan order, saat lahir dan sesudahnya
from services import isi_tagihan as _isi_t      # PP-12 — tagihan jasa lahir lewat pintu yang sama dengan tagihan pemasok lain
from services import atomic_claim as _saga     # FIX-3b — klaim MKO issue/batal (STM-OUT-6)
logger = logging.getLogger(__name__)

#: G2-D (4a, audit 05-A4-1; O9-6) — batas nilai barang sisa makloon (% nilai WIP yang dikliring), per PT.
K_BATAS_NILAI_SISA = "makloon.batas_nilai_sisa_pct"


DRAFT, IN_PROCESS, PARTIAL, COMPLETED, CANCELLED = (
    "draft", "in_process", "partially_received", "completed", "cancelled")
# UAT 24 Okt (audit UI tahap 2) — G4-15: label mode order untuk teks riwayat (sama dengan lencana layar).
MODE_LABELS = {"process_only": "Proses saja", "buy_process": "Beli + Proses"}

# FASE T — aliran kain per langkah (lihat domain_registry.MATERIAL_FLOWS).
FLOW_MOVES, FLOW_SERVICE = "moves", "service_only"


async def _resolve_stage(step_in: Dict[str, Any], process_type: str, entity_id: str,
                         seq: int) -> Dict[str, Any]:
    """FASE T — tentukan TAHAP satu langkah dari master (dengan jalur kompatibilitas).

    Tiga jalur, dari yang paling eksplisit:
      1. `stage_code` diisi klien  → baris master itu yang dipakai.
      2. tidak diisi              → dicari lewat `process_type` (+`target_use`), yaitu
         cara 3 SPK sebelum FASE T menyimpan langkahnya. Ini yang menjaga angkanya
         tidak bergeser saat SPK lama dibuka/dihitung ulang.
      3. tidak ketemu juga        → langkah berperilaku seperti sebelum FASE T
         (`changes_stage=True`, kain bergerak). Diam-diam menolak akan mematikan
         instalasi yang masternya belum ter-seed.

    Mengembalikan bentuk yang SUDAH dinormalkan + `resolved_from` untuk jejak.
    """
    code = str(step_in.get("stage_code") or "").strip().lower()
    stage: Dict[str, Any] = {}
    src = ""
    if code:
        stage = await mreg.stage_meta(code, entity_id)
        src = f"stage_code='{code}'"
        if not stage:
            opts = [r["value"] for r in await mreg.active_stages(entity_id)]
            raise HTTPException(
                status_code=400,
                detail=f"Langkah {seq}: tahapan '{code}' tidak ada di master Tahapan Proses. "
                       f"Pilihan yang aktif: {', '.join(opts) or '(master belum ter-seed)'}. "
                       "Tambahkan tahapnya di Pengaturan → Master → Tahapan Proses.")
    if not stage:
        stage = await mreg.stage_by_process_type(process_type, entity_id,
                                                 step_in.get("target_use") or "")
        src = f"process_type='{process_type}'" if stage else "bawaan (tanpa master)"
    return {
        "code": stage.get("value", "") or "",
        "label": stage.get("label", "") or "",
        "kind": stage.get("kind", "") or ("makloon" if stage else ""),
        "seq": stage.get("seq", 0) or 0,
        "process_type": stage.get("process_type", "") or "",
        "target_use": stage.get("target_use", "") or "",
        "changes_stage": stage.get("changes_stage", True) is not False,
        "from_stage": stage.get("from_stage", "") or "",
        "to_stage": stage.get("to_stage", "") or "",
        "needs_vendor": bool(stage.get("needs_vendor")),
        "material_flow": stage.get("material_flow", "") or "",
        "material_flow_default": stage.get("material_flow_default", "") or "",
        "tariff_basis_default": stage.get("tariff_basis_default", "") or "",
        "found": bool(stage),
        "resolved_from": src,
    }


def _resolve_material_flow(stage: Dict[str, Any], step_in: Dict[str, Any],
                           warnings: List[str], seq: int) -> Dict[str, str]:
    """FASE T (keputusan pemilik 1c) — apakah KAIN bergerak pada langkah ini.

    Master menentukan apa yang BOLEH; langkah menentukan pilihannya bila master
    membuka dua-duanya (`either`). Bila langkah diam, dipakai `material_flow_default`
    master — dan itu **dicatat** di `estimate.explain[]`, bukan diputuskan diam-diam.
    """
    allowed = str(stage.get("material_flow") or "").strip().lower()
    picked = str(step_in.get("material_flow") or "").strip().lower()
    if allowed == "either":
        if picked in (FLOW_MOVES, FLOW_SERVICE):
            return {"flow": picked, "source": "pilihan pada langkah SPK"}
        fallback = str(stage.get("material_flow_default") or "").strip().lower()
        flow = fallback if fallback in (FLOW_MOVES, FLOW_SERVICE) else FLOW_MOVES
        return {"flow": flow,
                "source": f"bawaan master tahap '{stage.get('code') or '-'}'"}
    if allowed in (FLOW_MOVES, FLOW_SERVICE):
        if picked and picked != allowed:
            warnings.append(
                f"Langkah {seq}: aliran kain '{picked}' diabaikan — master tahap "
                f"'{stage.get('code') or '-'}' mengunci langkah ini pada "
                f"'{allowed}'. Ubah di Pengaturan → Master → Tahapan Proses bila "
                "tahap ini memang boleh dua-duanya.")
        return {"flow": allowed, "source": f"master tahap '{stage.get('code') or '-'}'"}
    # Tahap tanpa aliran kain (material/inspection) atau master belum ter-seed →
    # perilaku sebelum FASE T: kainnya bergerak.
    return {"flow": FLOW_MOVES, "source": "bawaan (tahap tanpa aliran kain di master)"}


# ─── FASE D (PS-03) — SATU definisi "override yield wajib beralasan" ─────────
# Kalimatnya berdiri di satu tempat saja supaya pesan penolakan tidak bercabang
# antara pintu HTTP, seed, dan migrasi.
YIELD_REASON_MSG = ("Langkah {seq}: mengisi yield secara manual adalah OVERRIDE atas "
                    "rumus GSM — alasan wajib diisi (kolom 'Alasan override yield').")


def assert_yield_reason(steps_in: List[Dict[str, Any]], settings: Dict[str, Any]) -> None:
    """PS-03 — override yield WAJIB beralasan; dijaga DI SERVICE, bukan di router.

    Kenapa dipindah ke sini (temuan POC FASE T uji T4): pagar ini dulu hanya berdiri
    di `routers/makloon_orders.py`. Akibatnya setiap penulis yang TIDAK lewat HTTP —
    `seed_realistic.py`, skrip migrasi, realisasi PR, panggilan service internal —
    bisa melahirkan langkah ber-`yield_factor` tanpa satu kata alasan. Buktinya ada
    di data demo sendiri: MKO-00001/00002 lahir dengan yield 3.8 tanpa alasan,
    sehingga data demo itu **tidak bisa dibuat ulang lewat API aplikasinya sendiri**
    (uji regresi T4 yang meniru SPK lama ditolak 400). Aturan uang/audit yang hanya
    berdiri di satu pintu bukan aturan — ia cuma kebiasaan pemakai pintu itu.

    Yang diperiksa tetap nilai yang **dikirim pemanggil**, bukan yield hasil resolusi
    kontrak: yield yang datang dari kontrak mitra justru sumber paling bisa dilacak,
    dan menuntut alasan untuknya berarti menuduh orang yang sudah benar.
    """
    if not settings.get("require_yield_reason", True):
        return
    for i, s in enumerate(steps_in or [], start=1):
        if parse_decimal(s.get("yield_factor")) <= 0:
            continue
        if not str(s.get("yield_override_reason") or "").strip():
            raise HTTPException(status_code=400, detail=YIELD_REASON_MSG.format(seq=i))


# ─── Helpers ─────────────────────────────────────────────────────────────────

async def _next_mko_number(entity_id: str = "") -> str:
    """KN-A12 — sequence ATOMIK (find_one_and_update $inc), bukan 'nomor tertinggi + 1'.

    Keputusan pemilik K-09 (26 Okt) — order makloon BARU ikut prefiks badan usaha (deret per badan usaha,
    `KSC/MKO-00037`), seperti PO/SO/CASH. Deret per badan usaha disemai dari nomor tertinggi badan usaha itu
    (termasuk nomor lama `MKO-000nn`), jadi angkanya melanjutkan. Nomor lama TIDAK diubah. Tanpa badan usaha
    (data lama/uji) tetap memakai deret bersama `MKO-`.
    """
    from core_utils import next_doc_number
    if entity_id and entity_id != "all":
        return await next_doc_number("makloon_orders", "mko_number", "MKO-", width=5, entity_id=entity_id)
    return await next_doc_number("makloon_orders", "mko_number", "MKO-", width=5, scheme="shared")


async def _apply_borongan(steps: List[Dict[str, Any]]) -> None:
    """MP-T4b (K-81) — kontrak makloon bertarif borongan (`lot`) yang dipakai beberapa langkah SPK ditagih SEKALI, di
    langkah terakhir yang memakainya; langkah sebelumnya bertarif 0 dengan catatan. Dulu tiap langkah menagih penuh."""
    by_contract: Dict[str, List[Dict[str, Any]]] = {}
    for st in steps:
        if st.get("contract_id"):
            by_contract.setdefault(st["contract_id"], []).append(st)
    for cid, sts in by_contract.items():
        if len(sts) < 2:
            continue
        k = await cs.get_contract(cid)
        if str((k or {}).get("tariff_basis") or "").lower() != "lot":
            continue
        last = max(int(x["seq"]) for x in sts)
        for st in sts:
            st["borongan_contract_id"] = cid
            st["borongan_billed_at_seq"] = last
            if int(st["seq"]) == last:
                continue
            st["tariff"] = 0.0
            if isinstance(st.get("tariff_plan"), dict):
                st["tariff_plan"] = {**st["tariff_plan"], "amount": 0.0, "service_amount": 0.0}
            if isinstance(st.get("tariff_base_equivalent"), dict):
                st["tariff_base_equivalent"] = {**st["tariff_base_equivalent"], "amount": 0.0}
            st["tariff_note"] = " ".join(f"Borongan {(k or {}).get('contract_number') or ''}: ditagih sekali di "
                                         f"langkah {last}.".split())


PURPOSE_KINDS = {"pelanggan": "Untuk pelanggan", "toko": "Untuk toko", "stok": "Stok"}


async def _resolve_purpose(payload: Dict[str, Any], *, mat_snap_stage: Any, entity_id: str) -> Dict[str, Any]:
    """MP-T5b (K-74) — peruntukan pengeluaran bahan. Wajib bila tahap bahan ada di pengaturan
    `makloon.peruntukan_wajib_tahap` (bawaan greige/PFD/PFP), kecuali SPK lahir dari PR (peruntukan mengikuti PR)."""
    import domain_registry as dr
    from services import config_resolver
    raw = payload.get("purpose") or {}
    kind = str(raw.get("kind") or "").strip().lower()
    if not kind:
        if payload.get("pr_id"):
            return {"kind": "pr", "label": "Mengikuti permintaan pembelian", "pr_id": payload.get("pr_id")}
        wajib = [str(x) for x in await config_resolver.value_of("makloon.peruntukan_wajib_tahap",
                                                                {"entity_id": entity_id})]
        st = dr.normalize_stage(mat_snap_stage)
        if st and st in wajib:
            raise HTTPException(status_code=400, detail=(
                f"Peruntukan wajib diisi untuk bahan {dr.label_of('stage', st) or st}: pilih untuk pelanggan, untuk "
                "toko, atau stok."))
        return {}
    if kind not in PURPOSE_KINDS:
        raise HTTPException(status_code=400, detail="Peruntukan harus: untuk pelanggan, untuk toko, atau stok.")
    out: Dict[str, Any] = {"kind": kind, "label": PURPOSE_KINDS[kind], "note": str(raw.get("note") or "")[:200]}
    if kind == "pelanggan":
        cust = await db.customers.find_one({"id": raw.get("customer_id") or ""}, {"_id": 0, "id": 1, "name": 1})
        if not cust:
            raise HTTPException(status_code=400, detail="Pilih pelanggan peruntukan bahan ini.")
        out.update({"customer_id": cust["id"], "customer_name": cust.get("name", "")})
    elif kind == "toko":
        name = str(raw.get("store_name") or "").strip()[:120]
        if not name:
            raise HTTPException(status_code=400, detail="Isi nama toko peruntukan bahan ini.")
        out["store_name"] = name
    return out


def purpose_text(p: Dict[str, Any]) -> str:
    if not p:
        return "-"
    if p.get("kind") == "pelanggan":
        return f"Untuk pelanggan {p.get('customer_name') or '-'}"
    if p.get("kind") == "toko":
        return f"Untuk toko {p.get('store_name') or '-'}"
    if p.get("kind") == "pr":
        return "Mengikuti permintaan pembelian"
    return "Stok"


async def _record_shipment(order: Dict[str, Any], step: Dict[str, Any], *, actor_name: str,
                           sent_from: Optional[Dict[str, Any]] = None) -> None:
    """MP-T5a (K-75) — satu surat jalan kirim bahan per pengiriman langkah, memuat daftar roll (packing list).
    Idempoten per (SPK, langkah)."""
    from core_utils import next_doc_number
    if await db.makloon_shipments.find_one({"mko_id": order["id"], "step_seq": int(step["seq"])}, {"_id": 1}):
        return
    ids = [x for x in step.get("issued_roll_ids") or [] if x]
    rows = await db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "roll_no": 1, "lot": 1,
                                                               "length_remaining": 1, "unit": 1, "grade": 1,
                                                               "product_id": 1}).to_list(2000)
    by_id = {r["id"]: r for r in rows}
    prod = await db.products.find_one({"id": step.get("input_product_id") or ""},
                                      {"_id": 0, "sku": 1, "name": 1, "color": 1}) or {}
    rolls = [{"roll_id": i, "roll_no": (by_id.get(i) or {}).get("roll_no") or i, "lot": (by_id.get(i) or {}).get("lot", ""),
              "length": round(float((by_id.get(i) or {}).get("length_remaining") or 0), 2),
              "unit": (by_id.get(i) or {}).get("unit") or step.get("input_unit") or "",
              "grade": (by_id.get(i) or {}).get("grade", "")} for i in ids]
    wh = await db.warehouses.find_one({"id": order.get("from_warehouse_id") or ""}, {"_id": 0, "name": 1}) or {}
    src = sent_from or {"kind": "gudang", "id": order.get("from_warehouse_id") or "", "name": wh.get("name", "")}
    mk = await db.makloons.find_one({"id": step.get("makloon_id") or ""}, {"_id": 0, "name": 1, "address": 1,
                                                                           "phone": 1}) or {}
    ent = order.get("entity_id") or ""
    doc = {"id": new_id("msj"), "entity_id": ent,
           "number": await next_doc_number("makloon_shipments", "number", "SJM-", entity_id=ent or None, kind="msj"),
           "kind": "teruskan" if src.get("kind") == "mitra" else "kirim",
           "mko_id": order["id"], "mko_number": order.get("mko_number", ""), "step_seq": int(step["seq"]),
           "stage_label": step.get("stage_label") or step.get("process_type") or "",
           "from": src, "to": {"makloon_id": step.get("makloon_id") or "", "name": step.get("makloon_name") or mk.get("name", ""),
                               "address": mk.get("address", ""), "phone": mk.get("phone", "")},
           "product": {"id": step.get("input_product_id") or "", "sku": prod.get("sku", ""),
                       "name": prod.get("name", "") or step.get("input_name", ""), "color": prod.get("color", "")},
           "rolls": rolls, "total_rolls": len(rolls),
           "total_qty": round(sum(r["length"] for r in rolls) or float(step.get("input_qty") or 0), 2),
           "unit": step.get("input_unit") or (rolls[0]["unit"] if rolls else ""),
           "purpose": order.get("purpose") or {}, "created_by": actor_name, "created_at": now_iso()}
    await db.makloon_shipments.insert_one(dict(doc))


async def _assert_stage_chain(seq: int, stage: Dict[str, Any], input_pid: str, out_pid: str,
                              tolak_tanpa_tahap: bool = False) -> None:
    """MP-T2 — tolak langkah yang bahan masuk/hasilnya tidak bertahap sesuai tahap master (pesan sama dengan Rute Produk).
    Produk lama tanpa tahap tercatat tidak ditolak (tidak ada yang bisa dibandingkan) — kecuali pengaturan PT
    `makloon.tolak_produk_tanpa_tahap` menyala (G2-E, N11-03): MD mengisi tahapnya dulu di Master Produk."""
    import domain_registry as dr
    from services.product_route_service import stage_short
    rows = {p["id"]: p async for p in db.products.find({"id": {"$in": [input_pid, out_pid]}},
                                                         {"_id": 0, "id": 1, "sku": 1, "name": 1, "stage": 1})}
    label = stage.get("label") or stage.get("code") or "-"
    for pid, want, what in ((input_pid, stage.get("from_stage"), "bahan masuk"), (out_pid, stage.get("to_stage"), "hasil")):
        want = dr.normalize_stage(want)
        have = dr.normalize_stage((rows.get(pid) or {}).get("stage"))
        if tolak_tanpa_tahap and want and pid and not have:
            prod = rows.get(pid) or {}
            raise HTTPException(status_code=400, detail=(
                f"Langkah {seq} ({label}): {what} {prod.get('sku') or prod.get('name') or pid} belum bertahap. "
                "Lengkapi tahapnya di Master Produk sebelum membuat SPK."))
        if want and have and have != want:
            prod = rows.get(pid) or {}
            raise HTTPException(status_code=400, detail=(
                f"Langkah {seq} ({label}): {what} harus bertahap {stage_short(want)}; "
                f"{prod.get('sku') or prod.get('name') or pid} bertahap {stage_short(have)}."))


async def _prod_snap(pid: str) -> Dict[str, str]:
    if not pid:
        return {"sku": "", "name": "", "base_unit": "", "line_code": ""}
    p = await db.products.find_one({"id": pid},
                                   {"_id": 0, "sku": 1, "name": 1, "base_unit": 1,
                                    "line_code": 1})
    return {"sku": (p or {}).get("sku", ""), "name": (p or {}).get("name", ""),
            "base_unit": (p or {}).get("base_unit", ""),
            # FASE L — lini kerja MD SPK makloon diambil dari produk bahan/output;
            # dipakai penyaring layar Makloon & papan lini.
            "line_code": _lines.norm((p or {}).get("line_code"))}


async def _makloon_name(mid: str) -> str:
    if not mid:
        return ""
    mk = await db.makloons.find_one({"id": mid}, {"_id": 0, "name": 1})
    return (mk or {}).get("name", "")


def _tl(order: Dict[str, Any], event: str, note: str = "") -> None:
    order.setdefault("timeline", []).append({"at": now_iso(), "event": event, "note": note})


async def _get_order(mko_id: str) -> Dict[str, Any]:
    o = await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0})
    if not o:
        raise HTTPException(status_code=404, detail="Order makloon tidak ditemukan")
    return o


def _find_step(order: Dict[str, Any], seq: int) -> Dict[str, Any]:
    for s in order.get("steps", []):
        if int(s.get("seq")) == int(seq):
            return s
    raise HTTPException(status_code=404, detail=f"Step {seq} tidak ada pada order")


# ─── Create ──────────────────────────────────────────────────────────────────

# ─── G1-D MK-0 (N12-02) — SATU penyelesai parameter estimasi langkah: SPK baru & rencana mundur dari rute ──────────
# Dulu rencana dari rute (`product_route_service._step_factor`) memakai yield resep × (1 − susut) tanpa konversi satuan,
# sementara SPK memakai GSM/lebar + susut langkah > kontrak > resep > kebijakan (yield resep TIDAK dipakai, PS-03).
# Keduanya kini membaca parameter dari dua fungsi di bawah. Paket G5-D (rumus per tahap/artikel/mitra) cukup mengganti
# `resolve_shrink_yield`.

async def resolve_step_contract(s: Dict[str, Any], *, seq: int, mk_id: str, process_type: str, out_pid: str,
                                input_pid: str, entity_id: str,
                                warnings: Optional[List[str]] = None) -> Optional[Dict[str, Any]]:
    """Kontrak langkah: `contract_id` diisi (wajib ada) > kontrak aktif mitra untuk proses & barang itu > tidak ada.

    G1-H (X1-02) — kontrak yang diisi hanya berlaku bila milik mitra dan barang langkah itu (atau kontrak umum). Kontrak
    warna lain / mitra yang sudah diganti tidak pernah menghitung tarif: dicari ulang, `warnings` diberi catatan."""
    if s.get("contract_id"):
        contract = await cs.get_contract(s["contract_id"])
        if not contract:
            raise HTTPException(status_code=400, detail=f"Langkah {seq}: kontrak {s['contract_id']} tidak ditemukan.")
        salah = "barang" if out_pid and contract.get("product_id") and contract["product_id"] != out_pid else (
            "mitra" if mk_id and contract.get("partner_id") and contract["partner_id"] != mk_id else "")
        if not salah:
            return contract
        if warnings is not None:
            warnings.append(f"Langkah {seq}: kontrak {contract.get('contract_number') or ''} milik {salah} lain, "
                            "tidak dipakai — kontrak barang ini di mitra langkah dicari ulang.")
    if mk_id:
        return await cs.resolve_active(partner_id=mk_id, process_type=process_type, product_id=out_pid,
                                       input_product_id=input_pid, entity_id=entity_id)
    return None


#: G5-D (MK-5; tambahan pemilik 3, O12-1) — urutan sumber angka hasil langkah (susut, yield, sisa). Pengaturan per PT,
#: BERTANGGAL (dibaca pada tanggal SPK). Isian langkah selalu pertama, susut standar PT selalu terakhir. Bawaan = perilaku
#: sebelum paket ini bila tabel Aturan Hasil kosong (kontrak > resep > kebijakan).
K_URUTAN_SUMBER_HASIL = "makloon.urutan_sumber_hasil"
SUMBER_HASIL = ("kontrak_artikel", "mitra_artikel", "kontrak", "mitra_tahap", "artikel_tahap", "tahap", "resep")


def lengkapi_urutan(urutan: Optional[List[str]]) -> List[str]:
    """G5-fix (M-6) — urutan tingkat yang LENGKAP: butir tak dikenal/kembar dibuang, tingkat yang tidak tercantum
    ditambahkan di akhir menurut urutan bawaan (`SUMBER_HASIL`). Pengaturan hanya mengatur urutan (`lengkap=True` di
    registri menolak daftar tak lengkap saat disimpan); ini menjaga nilai lama / pemanggil langsung supaya kontrak mitra
    (O12-1) tidak pernah hilang diam-diam. None / kosong = urutan bawaan."""
    ada = [x for x in dict.fromkeys(urutan or []) if x in SUMBER_HASIL]
    return ada + [x for x in SUMBER_HASIL if x not in ada]


async def urutan_sumber_hasil(entity_id: str, tanggal: str = "") -> List[str]:
    """Urutan tingkat yang berlaku di PT pada `tanggal` (kosong = hari ini). Galat baca → bawaan registri (KF-06).
    Nilai tak lengkap (tersimpan sebelum G5-fix M-6) dilengkapi `lengkapi_urutan` dan dicatat di log."""
    from services import config_resolver
    import config_registry
    try:
        v = await config_resolver.nilai_pada(K_URUTAN_SUMBER_HASIL, {"entity_id": entity_id or ""}, tanggal or None)
    except Exception:  # noqa: BLE001
        v = config_registry.require(K_URUTAN_SUMBER_HASIL)["default"]
    hasil = lengkapi_urutan(v)
    if [x for x in dict.fromkeys(v or []) if x in SUMBER_HASIL] != hasil:
        logger.warning("[makloon] %s PT %s tidak lengkap (%s) — dilengkapi menjadi %s", K_URUTAN_SUMBER_HASIL,
                       entity_id, v, hasil)
    return hasil


def _label_aturan(row: Dict[str, Any]) -> str:
    bagian = [x for x in (row.get("artikel_nama"), row.get("makloon_name")) if x]
    return (f"aturan hasil {row.get('stage_label') or row.get('stage_code') or ''}"
            + (f" · {' · '.join(bagian)}" if bagian else " (semua artikel & mitra)")
            + f" sejak {row.get('berlaku_dari')}").strip()


def _jejak(tingkat: str, label: str, row: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return {"tingkat": tingkat, "label": label, "rule_id": (row or {}).get("id", ""),
            "berlaku_dari": (row or {}).get("berlaku_dari", "")}


def resolve_shrink_yield(s: Dict[str, Any], rcp: Dict[str, Any], contract: Optional[Dict[str, Any]],
                         settings: Dict[str, Any], aturan: Optional[Dict[str, Dict[str, Any]]] = None,
                         urutan: Optional[List[str]] = None) -> Dict[str, Any]:
    """Pemilih MURNI (tanpa I/O) susut, yield, dan barang sisa satu langkah dari tingkat-tingkat sumber.

    G5-D (MK-5) — dulu urutan tertulis di kode (susut: langkah > kontrak > resep > kebijakan; yield: langkah > kontrak;
    sisa: langkah > resep > kontrak). Kini: isian langkah dulu, lalu tingkat pertama di `urutan`
    (`makloon.urutan_sumber_hasil`) yang mengisi angka itu, lalu (susut saja) kebijakan PT. Kontrak mengisi angka bila
    > 0 (0 = kosong, perilaku lama); resep mengisi susut bila `waste_pct` diisi dan sisa bila > 0, tidak pernah yield
    (PS-03); `aturan` = `{tingkat: versi}` dari `makloon_hasil_service.aturan_berlaku`. Barang sisa: resep tetap
    didahulukan (perilaku lama). `aturan`/`urutan` kosong = persis perilaku sebelum paket ini.
    Mengembalikan `{shrink, shrink_src, yield_factor, yield_reason, byproduct_pct, sumber}`."""
    aturan = aturan or {}
    urutan = lengkapi_urutan(urutan)   # G5-fix (M-6) — tidak ada tingkat yang terbuang (kontrak tidak hilang diam-diam)
    calon: Dict[str, Dict[str, tuple]] = {}
    if contract:
        t = "kontrak_artikel" if contract.get("product_id") else "kontrak"
        lbl = f"kontrak {contract.get('contract_number')}"
        c: Dict[str, tuple] = {}
        if parse_decimal(contract.get("shrinkage_pct")) > 0:
            c["susut"] = (parse_decimal(contract.get("shrinkage_pct")), lbl, None)
        if parse_decimal(contract.get("yield_factor")) > 0:
            c["yield"] = (parse_decimal(contract.get("yield_factor")), lbl, None)
        if parse_decimal(contract.get("byproduct_pct")) > 0:
            c["sisa"] = (parse_decimal(contract.get("byproduct_pct")), lbl, None)
        calon[t] = c
    for t, row in aturan.items():
        lbl = _label_aturan(row)
        c = {}
        if row.get("susut_pct") is not None:
            c["susut"] = (parse_decimal(row.get("susut_pct")), lbl, row)
        if parse_decimal(row.get("yield_factor")) > 0:
            c["yield"] = (parse_decimal(row.get("yield_factor")), lbl, row)
        if row.get("sisa_pct") is not None:
            c["sisa"] = (parse_decimal(row.get("sisa_pct")), lbl, row)
        calon[t] = c
    r: Dict[str, tuple] = {}
    if rcp.get("waste_pct") not in (None, ""):
        r["susut"] = (parse_decimal(rcp.get("waste_pct")), "resep proses", None)
    if parse_decimal(rcp.get("byproduct_pct")) > 0:
        r["sisa"] = (parse_decimal(rcp.get("byproduct_pct")), "resep proses", None)
    calon["resep"] = r

    def pilih(angka: str, tingkat: List[str]) -> Optional[tuple]:
        for t in tingkat:
            if angka in calon.get(t, {}):
                v, lbl, row = calon[t][angka]
                return v, lbl, _jejak(t, lbl, row), row
        return None

    if s.get("waste_pct") not in (None, ""):
        shrink, shrink_src, j_susut = parse_decimal(s.get("waste_pct")), "input langkah", _jejak("langkah",
                                                                                               "input langkah")
    else:
        hit = pilih("susut", urutan)
        if hit:
            shrink, shrink_src, j_susut, _row = hit
        else:
            shrink, shrink_src = parse_decimal(settings.get("default_shrinkage_pct")), "kebijakan global"
            j_susut = _jejak("kebijakan", "kebijakan global")
    yf, yield_reason, j_yield = parse_decimal(s.get("yield_factor")), "", None
    if yf > 0:
        j_yield = _jejak("langkah", "input langkah")
    else:
        hit = pilih("yield", urutan)
        if hit:
            yf, _lbl, j_yield, row = hit
            yield_reason = (row or {}).get("alasan") or ""
        else:
            yf = 0.0
    byp, j_sisa = parse_decimal(s.get("byproduct_pct")), None
    if byp > 0:
        j_sisa = _jejak("langkah", "input langkah")
    else:
        urut_sisa = (["resep"] if "resep" in urutan else []) + [t for t in urutan if t != "resep"]
        hit = pilih("sisa", urut_sisa)
        byp = hit[0] if hit else 0.0
        j_sisa = hit[2] if hit else None
    return {"shrink": shrink, "shrink_src": shrink_src, "yield_factor": yf, "yield_reason": yield_reason,
            "byproduct_pct": byp, "sumber": {"susut": j_susut, "yield": j_yield, "sisa": j_sisa}}


async def resolve_hasil(s: Dict[str, Any], rcp: Dict[str, Any], contract: Optional[Dict[str, Any]],
                        settings: Dict[str, Any], *, entity_id: str, stage_code: str, out_pid: str, makloon_id: str,
                        tanggal: str = "", changes_stage: bool = True) -> Dict[str, Any]:
    """G5-D (MK-5) — SATU penyelesai susut/yield/sisa langkah: SPK baru, rencana mundur rute (`step_forward_estimate`),
    pratinjau Wizard, perkiraan hasil jadi. Membaca Aturan Hasil yang berlaku pada `tanggal` (tanggal SPK; kosong = hari
    ini) untuk tahap × artikel barang hasil × mitra, dan urutan sumber PT pada tanggal yang sama."""
    from services import makloon_hasil_service as _mh
    aturan: Dict[str, Dict[str, Any]] = {}
    if changes_stage and stage_code and entity_id:
        artikel = ((await db.products.find_one({"id": out_pid}, {"_id": 0, "template_id": 1}) or {}).get("template_id")
                   if out_pid else "") or ""
        aturan = await _mh.aturan_berlaku(entity_id, stage_code, artikel, makloon_id or "", tanggal)
    return resolve_shrink_yield(s, rcp, contract, settings, aturan=aturan,
                                urutan=await urutan_sumber_hasil(entity_id, tanggal))


#: G5-D (O12-3, menunggu MD) — konversi berat ↔ panjang: gramasi × lebar dulu (bawaan) atau "yard per kg" artikel dulu.
K_KONVERSI_BERAT = "makloon.konversi_berat_utama"


async def konversi_berat(entity_id: str) -> str:
    """Cara konversi berat ↔ panjang PT (`makloon_calc_service.KONVERSI`). Galat baca → bawaan registri (KF-06)."""
    from services import config_resolver
    import config_registry
    try:
        v = await config_resolver.value_of(K_KONVERSI_BERAT, {"entity_id": entity_id or ""})
    except Exception:  # noqa: BLE001
        v = config_registry.require(K_KONVERSI_BERAT)["default"]
    return v if v in mcalc.KONVERSI else "gsm_lebar"


async def produk_estimasi(pid: str) -> Dict[str, Any]:
    """Produk untuk mesin estimasi: dokumen produk + "yard per kg" artikelnya (G5-D, O12-3) bila produk tidak punya
    angka sendiri. {} bila tidak ada."""
    if not pid:
        return {}
    prod = await db.products.find_one({"id": pid}, {"_id": 0}) or {}
    if prod and not parse_decimal(prod.get("yard_per_kg")) and prod.get("template_id"):
        tpl = await db.product_templates.find_one({"id": prod["template_id"]}, {"_id": 0, "yard_per_kg": 1}) or {}
        if parse_decimal(tpl.get("yard_per_kg")) > 0:
            prod = {**prod, "yard_per_kg": parse_decimal(tpl.get("yard_per_kg"))}
    return prod


async def step_forward_estimate(s: Dict[str, Any], *, seq: int, input_pid: str, input_qty: float, entity_id: str,
                                settings: Dict[str, Any], engine: Dict[str, Any], tanggal: str = "") -> Dict[str, Any]:
    """Estimasi MAJU satu langkah payload SPK persis seperti `create_makloon_order` akan menghitungnya (resep, tahap
    master, kontrak, susut/yield, rumus GSM). → `{est, in_prod, out_prod, contract, stage}`; `est["factor"]` = hasil
    per 1 satuan bahan. Dipakai rencana mundur dari rute (N12-02)."""
    rcp = (await db.process_recipes.find_one({"id": s["recipe_id"]}, {"_id": 0}) or {}) if s.get("recipe_id") else {}
    process_type = s.get("process_type") or rcp.get("process_type") or "tenun"
    stage = await _resolve_stage(s, process_type, entity_id, seq)
    if stage["found"] and stage["process_type"]:
        process_type = stage["process_type"]
    changes_stage = stage["changes_stage"]
    flow = _resolve_material_flow(stage, s, [], seq)
    out_pid = s.get("output_product_id") or rcp.get("output_product_id") or ("" if changes_stage else input_pid)
    mk_id = s.get("makloon_id") or rcp.get("default_makloon_id") or ""
    contract = await resolve_step_contract(s, seq=seq, mk_id=mk_id, process_type=process_type, out_pid=out_pid,
                                           input_pid=input_pid, entity_id=entity_id)
    par = await resolve_hasil(s, rcp, contract, settings, entity_id=entity_id, stage_code=stage["code"],
                              out_pid=out_pid, makloon_id=mk_id, tanggal=tanggal,
                              changes_stage=changes_stage)   # G5-D — satu penyelesai (aturan hasil bertanggal)
    in_prod = await produk_estimasi(input_pid)
    out_prod = await produk_estimasi(out_pid) or in_prod
    est = await mcalc.estimate_output(
        input_product=in_prod, output_product=out_prod, input_qty=input_qty,
        shrinkage_pct=par["shrink"], shrinkage_source=par["shrink_src"],
        yield_factor=par["yield_factor"],
        yield_reason=s.get("yield_override_reason") or par.get("yield_reason") or "",
        byproduct_pct=par["byproduct_pct"], process_type=process_type, engine=engine,
        changes_stage=changes_stage, stage_code=stage["code"], stage_label=stage["label"],
        material_flow=flow["flow"], material_flow_source=flow["source"],
        konversi=await konversi_berat(entity_id))
    return {"est": est, "in_prod": in_prod, "out_prod": out_prod, "contract": contract, "stage": stage, "par": par}


async def create_makloon_order(payload: Dict[str, Any], *, entity_id: str,
                               actor_name: str, can_deviate: bool = False,
                               pesanan_khusus: Optional[Dict[str, Any]] = None,
                               periksa_saja: bool = False,
                               penilai: Optional[Callable[[Dict[str, Any]], Awaitable[Dict[str, Any]]]] = None) -> Dict[str, Any]:
    """Satu pintu SPK makloon (API, Wizard, realisasi PR, Pesanan Khusus, seed). `can_deviate` = aktor memegang izin
    `makloon_order.deviate_route` (dibaca pemanggil dari izin aktor, bukan nama peran) — G2-E rantai artikel.
    `pesanan_khusus` = tautan `special_order_*` dari PR asalnya (diisi server, bukan isian pengguna) — G1-H X1-01.
    `periksa_saja` = jalankan semua pemeriksaan lalu berhenti sebelum menulis apa pun (Realisasi pesanan khusus).
    `penilai` = penilai nilai order dari isinya yang final, dijalankan sebelum menulis apa pun; menolak dengan melempar
    galat, hasilnya isian persetujuan yang disimpan di order — order dari PR (`pr_sourcing_service._lahirkan_mko`) atau dari
    Wizard (`makloon_persetujuan.penilai_wizard`). Yang lahir menunggu persetujuan belum membeli atau mencadangkan bahan."""
    mode = payload.get("mode") or "process_only"
    if mode not in ("process_only", "buy_process"):
        raise HTTPException(status_code=400, detail="Mode order harus 'Proses saja' atau 'Beli + Proses'.")
    steps_in = payload.get("steps") or []
    if not steps_in:
        raise HTTPException(status_code=400, detail="Minimal 1 step proses diperlukan")

    material_pid = payload.get("material_product_id")
    if not material_pid:
        raise HTTPException(status_code=400, detail="Produk bahan (material) wajib diisi")
    mat_snap = await _prod_snap(material_pid)
    material_qty = round(float(payload.get("material_qty") or 0), 2)
    if material_qty <= 0:
        raise HTTPException(status_code=400, detail="Qty bahan harus > 0")
    if mode == "buy_process":   # penjaga satuan — PO bahan otomatis tidak boleh lahir ber-"meter" tebakan
        mqc.require_unit(payload.get("material_unit") or mat_snap["base_unit"], mat_snap.get("sku") or material_pid)

    mko_id = new_id("mko")
    from_wh = payload.get("from_warehouse_id") or ""
    target_wh = payload.get("target_warehouse_id") or from_wh
    isian_po: Dict[str, Any] = {}
    if mode == "buy_process":   # isian PO-nya diperiksa sebelum apa pun ditulis, dan harga 0 tidak pernah lolos diam-diam
        isian_po = await mpb.periksa(payload, qty=material_qty, entity_id=entity_id, gudang=from_wh, satuan=mat_snap["base_unit"], pembuat=actor_name)
        payload = {**payload, "material_price": isian_po.get("harga_dasar") or isian_po["material_price"]}

    # FASE D — kebijakan makloon (toleransi/susut default, mode kontrak) & mesin konversi.
    # E-4 (E4.5): kebijakan dibaca PER BADAN USAHA. Sebelumnya service memanggil
    # `get_settings()` tanpa entitas sementara routernya memakai versi ber-entitas,
    # jadi setelan khusus satu PT tidak pernah sampai ke mesin yang mengeksekusinya.
    settings = await cs.get_settings(entity_id)
    engine = await uomr.load_engine(entity_id or "")   # KF-T3 — toleransi satuan PT dokumen
    from services.book_date import tanggal_buku
    tanggal_spk = tanggal_buku()   # G5-D — SPK memotret aturan hasil yang berlaku pada tanggal dibuat
    konversi = await konversi_berat(entity_id)   # G5-D (O12-3) — gramasi × lebar atau yard per kg artikel
    order_warnings: List[str] = [f"Harga bahan tidak diketik, jadi PO bahannya memakai {isian_po['sumber_harga']} pemasoknya."] if isian_po.get("sumber_harga") else []
    from services import article_chain_service as _chain   # G2-E (MK-3) — rantai artikel
    tolak_tanpa_tahap = await _chain.tolak_tanpa_tahap(entity_id)

    # PS-03 — diperiksa SEBELUM satu langkah pun dibangun: menolak di tengah
    # pembangunan rantai membuat pesannya menyebut nomor langkah yang salah.
    assert_yield_reason(steps_in, settings)

    # Bangun steps (rantai). Step 1 input_qty = material_qty; step>1 diisi dari estimasi step sebelumnya.
    steps: List[Dict[str, Any]] = []
    prev_output_qty = material_qty
    prev_output_pid = material_pid
    for i, s in enumerate(steps_in, start=1):
        # Ambil default dari resep bila step tak melengkapi field (robust untuk semua klien).
        recipe = None
        if s.get("recipe_id"):
            recipe = await db.process_recipes.find_one({"id": s["recipe_id"]}, {"_id": 0})
        rcp = recipe or {}
        input_pid = s.get("input_product_id") or rcp.get("input_product_id") or (material_pid if i == 1 else prev_output_pid)
        in_snap = await _prod_snap(input_pid)
        mk_id = s.get("makloon_id") or rcp.get("default_makloon_id") or ""
        process_type = s.get("process_type") or rcp.get("process_type") or "tenun"

        # ── FASE T — TAHAP dari master (di samping `process_type`, bukan pengganti) ──
        # Diselesaikan SEBELUM pemeriksaan "produk output wajib", karena tahap yang
        # tidak mengubah kain (mis. Screen) memang tidak punya produk hasil baru —
        # outputnya kain yang sama. Kalau urutannya dibalik, tahap sah itu ditolak.
        stage = await _resolve_stage(s, process_type, entity_id, i)
        if stage["found"] and stage["process_type"]:
            # Tahap master adalah sumbernya: `process_type` mengikuti tahap supaya
            # mesin tarif/estimasi & matriks transisi tidak pernah bertengkar dengan
            # papan. (Untuk SPK lama tahapnya justru DICARI dari process_type, jadi
            # nilainya sama dan angkanya tidak bergeser.)
            process_type = stage["process_type"]
        changes_stage = stage["changes_stage"]
        flow_res = _resolve_material_flow(stage, s, order_warnings, i)
        material_flow = flow_res["flow"]
        if stage["found"] and stage["target_use"] and not s.get("target_use"):
            s = {**s, "target_use": stage["target_use"]}
        if stage["needs_vendor"] and not mk_id:
            # Keputusan pemilik 3b — PERINGATAN, bukan penolakan. Menolak di sini
            # membuat SPK darurat (mitra belum diputuskan) tidak bisa dicatat sama
            # sekali; gate INV-DOMAIN-06 tetap memerah bila TIDAK ADA mitra terdaftar
            # untuk prosesnya, jadi kelalaian tetap terlihat.
            order_warnings.append(
                f"Langkah {i} ({stage['label'] or process_type}): tahap ini dikerjakan "
                "mitra, tetapi mitra makloon belum dipilih. Pilih mitra sebelum "
                "Issue/Catat Jasa — kalau belum ada, daftarkan di Mitra Makloon.")

        out_pid = s.get("output_product_id") or rcp.get("output_product_id") or ""
        if not out_pid and not changes_stage:
            # FASE T — tahap tanpa transformasi: kain keluar = kain masuk.
            out_pid = input_pid
        # KN_18 §5.2 — produk output WAJIB eksplisit per langkah (bisa dimatikan via kebijakan).
        if not out_pid and settings.get("require_output_product", True):
            raise HTTPException(
                status_code=400,
                detail=f"Langkah {i}: produk OUTPUT wajib ditentukan (pilih resep atau produk "
                       "hasil proses) agar rantai & HPP berjenjang dapat dihitung.")
        # PS-04 — rantai dipaksa sistem: output langkah sebelumnya = input langkah ini.
        if i > 1 and prev_output_pid and input_pid != prev_output_pid:
            prev_name = (await _prod_snap(prev_output_pid))["name"] or prev_output_pid
            raise HTTPException(
                status_code=400,
                detail=f"Rantai proses terputus pada langkah {i}: bahan masuk "
                       f"'{in_snap['name'] or input_pid}' tidak sama dengan hasil langkah "
                       f"{i - 1} '{prev_name}'. Output langkah N harus menjadi input langkah N+1.")
        out_snap = await _prod_snap(out_pid)
        # MP-T2 (K-57) — tahap bahan masuk & hasil mengikuti Master Tahapan Proses (SPK baru; SPK lama tidak dihitung ulang).
        if stage["found"] and changes_stage:
            await _assert_stage_chain(i, stage, input_pid, out_pid, tolak_tanpa_tahap)
        by_pid = s.get("byproduct_product_id") or rcp.get("byproduct_product_id") or ""
        input_qty = round(parse_decimal(s.get("input_qty")) or 0, 3) if i == 1 and parse_decimal(s.get("input_qty")) > 0 \
            else (material_qty if i == 1 else prev_output_qty)

        # ── Kontrak mitra (SSOT tarif · susut · toleransi) ──────────────────
        contract = await resolve_step_contract(s, seq=i, mk_id=mk_id, process_type=process_type, out_pid=out_pid,
                                               input_pid=input_pid, entity_id=entity_id, warnings=order_warnings)
        mode_contract = settings.get("contract_mode", "warn")
        if not contract and mode_contract != "off":
            msg = (f"Langkah {i} ({process_type}): belum ada kontrak aktif untuk mitra "
                   f"{await _makloon_name(mk_id) or '-'} — tarif, susut & toleransi memakai "
                   "input manual/kebijakan global.")
            if mode_contract == "block":
                raise HTTPException(status_code=400, detail=msg + " Kebijakan saat ini "
                                    "mewajibkan kontrak aktif (Pengaturan → Kebijakan Makloon).")
            order_warnings.append(msg)

        # ── Susut (D-05) & toleransi (D-09): langkah > kontrak > kebijakan ──
        # G1-D MK-0 / G5-D (MK-5) — satu penyelesai (dipakai juga rencana rute, pratinjau, perkiraan): Aturan Hasil
        # tahap × artikel hasil × mitra yang berlaku pada tanggal SPK, urutan sumber dari pengaturan PT. Dipotret di
        # langkah (`hasil_sumber`); estimasi ulang beruntun memakai potret, tidak membaca tabel lagi.
        par = await resolve_hasil(s, rcp, contract, settings, entity_id=entity_id, stage_code=stage["code"],
                                  out_pid=out_pid, makloon_id=mk_id, tanggal=tanggal_spk, changes_stage=changes_stage)
        shrink, shrink_src = par["shrink"], par["shrink_src"]
        if s.get("tolerance_pct") not in (None, ""):
            tolerance = parse_decimal(s.get("tolerance_pct"))
        elif contract and contract.get("tolerance_pct") is not None:
            tolerance = parse_decimal(contract.get("tolerance_pct"))
        else:
            tolerance = parse_decimal(settings.get("variance_tolerance_pct"))

        # ── Estimasi berbasis GSM (PS-03) + override yield sadar ────────────
        yf, byp_pct = par["yield_factor"], par["byproduct_pct"]
        in_prod = await produk_estimasi(input_pid)
        out_prod = await produk_estimasi(out_pid) or in_prod
        est = await mcalc.estimate_output(
            input_product=in_prod, output_product=out_prod, input_qty=input_qty,
            shrinkage_pct=shrink, shrinkage_source=shrink_src,
            yield_factor=yf, yield_reason=s.get("yield_override_reason") or par.get("yield_reason") or "",
            byproduct_pct=byp_pct, process_type=process_type, engine=engine,
            # FASE T — tahap tanpa transformasi memotong rumus GSM (lihat calc service).
            changes_stage=changes_stage, stage_code=stage["code"],
            stage_label=stage["label"], material_flow=material_flow,
            material_flow_source=flow_res["source"], konversi=konversi)
        exp_out = est["expected_output_qty"]
        exp_by = est["expected_byproduct_qty"]
        if not changes_stage:
            # Paksa juga nilai tersimpan, bukan hanya estimasinya: kalau `waste_pct`
            # 3% tetap tersimpan di langkah, penerimaan nanti akan menghitung selisih
            # terhadap angka yang tidak pernah berlaku dan membuka klaim palsu.
            shrink, shrink_src = 0.0, "tahap tidak mengubah kain"
            yf, byp_pct = 0.0, 0.0
            exp_by = 0.0
            par["sumber"] = {"susut": _jejak("tanpa_ubah_kain", shrink_src), "yield": None, "sisa": None}
        if est["method"] == "unknown" and s.get("formula"):
            fc = await compute_forecast({"input_qty": input_qty, "yield_factor": yf or 1.0,
                                         "waste_pct": shrink, "byproduct_pct": byp_pct,
                                         "formula": s.get("formula") or "",
                                         "recipe_id": s.get("recipe_id") or ""})
            exp_out, exp_by = fc["expected_output"], fc["expected_byproduct"]
            est["method"], est["expected_output_qty"] = "formula", exp_out
            est["explain"].append(f"Formula resep dipakai: {fc.get('formula_used')} → {exp_out:g}")

        # ── Rencana tarif (D-07 — basis bebas/formula custom, jejak konversi) ─
        override: Dict[str, Any] = {}
        for key_in, key_out in (("tariff_basis", "tariff_basis"), ("tariff_rate", "tariff_rate"),
                                ("tariff_formula", "tariff_formula"), ("min_charge", "min_charge"),
                                ("ppi", "ppi")):
            if s.get(key_in) not in (None, "", 0):
                override[key_out] = s[key_in]
        if s.get("aux_fees"):
            override["aux_fees"] = s["aux_fees"]
        legacy_amount = parse_decimal(s.get("tariff"), 2)
        if not override and not contract and legacy_amount > 0:
            override = {"tariff_basis": "lumpsum", "tariff_rate": legacy_amount}
        qty_source = (override.get("tariff_qty_source")
                      or (contract or {}).get("tariff_qty_source") or "output")
        tariff_product = out_prod if qty_source == "output" else in_prod
        tariff_qty = exp_out if qty_source == "output" else input_qty
        try:
            plan = await cs.compute_tariff(product=tariff_product, qty_base=tariff_qty,
                                           contract=contract, override=override,
                                           roll_count=int(s.get("roll_count") or 0),
                                           colors=int(s.get("colors") or 0),
                                           repeats=int(s.get("repeats") or 0),
                                           engine=engine, label=f"step{i}")
        except (cs.ContractError, uomr.UomRuleError) as exc:
            raise HTTPException(status_code=400,
                                detail=f"Langkah {i}: {exc}") from exc

        steps.append({
            "seq": i,
            "process_type": process_type,
            # ── FASE T — TAHAP (dari master). `process_type` tetap ada di sampingnya
            # supaya mesin tarif/estimasi lama identik; `stage_code` yang dipakai papan.
            "stage_code": stage["code"],
            "stage_label": stage["label"],
            "stage_kind": stage["kind"],
            "stage_seq": stage["seq"],
            "stage_from_stage": stage["from_stage"],
            "stage_to_stage": stage["to_stage"],
            "stage_source": stage["resolved_from"],
            "changes_stage": changes_stage,
            "needs_vendor": stage["needs_vendor"],
            "material_flow": material_flow,
            "material_flow_source": flow_res["source"],
            "makloon_id": mk_id,
            "makloon_name": await _makloon_name(mk_id),
            "recipe_id": s.get("recipe_id") or "",
            "target_use": s.get("target_use") or "",
            "input_product_id": input_pid,
            "input_sku": in_snap["sku"], "input_name": in_snap["name"],
            "input_unit": in_snap["base_unit"], "input_qty": round(input_qty, 3),
            # FASE U — DUA SATUAN per langkah SPK. `qty_rolls` = jumlah roll yang
            # DIRENCANAKAN masuk (diketik; `roll_count` sudah dipakai basis tarif
            # "per roll" sejak FASE D, jadi angkanya tidak diketik dua kali).
            # `qty_rolls_out` diisi saat hasil DITERIMA (roll nyata yang lahir).
            "qty_rolls": (int(s.get("roll_count")) if s.get("roll_count") else None),
            "qty_rolls_out": None,
            "output_product_id": out_pid,
            "output_sku": out_snap["sku"], "output_name": out_snap["name"],
            "output_unit": out_snap["base_unit"],
            "byproduct_product_id": by_pid,
            "yield_factor": yf,
            "yield_override_reason": s.get("yield_override_reason") or "",
            "waste_pct": shrink, "shrinkage_pct": shrink, "shrinkage_source": shrink_src,
            # G5-D (MK-5) — potret asal susut/yield/sisa (tingkat, versi aturan, tanggal mulai) pada tanggal SPK.
            "hasil_sumber": {**par["sumber"], "tanggal": tanggal_spk},
            "tolerance_pct": tolerance,
            "byproduct_pct": byp_pct,
            "estimate": est,
            # G1-D MK-0 (N10-01) — rumus resep yang dipakai estimasi (data GSM tidak lengkap) disimpan supaya estimasi
            # ulang beruntun memakai rumus yang sama, bukan 1:1.
            "formula": (s.get("formula") or "") if est["method"] == "formula" else "",
            "expected_output_qty": exp_out, "expected_byproduct_qty": exp_by,
            "actual_output_qty": 0.0, "actual_byproduct_qty": 0.0,
            # Kontrak & tarif (Fase D)
            "contract_id": (contract or {}).get("id", ""),
            "contract_number": (contract or {}).get("contract_number", ""),
            "tariff_basis": plan["basis"], "tariff_rate": plan["rate"],
            "tariff_plan": plan,
            "tariff_original": {"basis": plan["basis"], "rate": plan["rate"],
                                "qty": plan["basis_qty"], "uom": plan["basis_uom"]},
            "tariff_base_equivalent": {"qty": plan["qty_base"], "uom": plan["base_uom"],
                                       "amount": plan["amount"]},
            "tariff": plan["amount"], "aux_cost": parse_decimal(s.get("aux_cost"), 2),
            "material_value": 0.0, "service_value": 0.0, "output_value": 0.0,
            "service_bill_id": "", "issue_ref": f"{mko_id}:{i}",
            "input_lot_ids": [], "output_lot_ids": [], "output_lot_id": "",
            "claim": mclaim.blank_claim(),
            # FASE T — jasa "jasa murni" (mis. screen) yang diserap langkah ini.
            "absorbed_service_value": 0.0, "absorbed_service_steps": [],
            "status": "pending", "issued_at": "", "received_at": "", "lots": [],
        })
        prev_output_qty = exp_out
        prev_output_pid = out_pid

    final_output_pid = steps[-1]["output_product_id"]
    final_snap = await _prod_snap(final_output_pid)

    # P05 DEC-07 — tanpa resep/yield: qty bahan manual WAJIB beralasan; jalur restock artikel output divalidasi.
    has_recipe = any(s.get("recipe_id") for s in steps_in)
    manual_reason = (payload.get("manual_material_reason") or "").strip()
    if not has_recipe and not manual_reason:
        raise HTTPException(status_code=422, detail=(
            "Resep/yield belum dipilih — isi alasan qty bahan manual (mis. 'resep artikel belum ada, "
            "qty dari pengalaman mitra')."))
    await _apply_borongan(steps)   # MP-T4b (K-81) — kontrak borongan yang sama ditagih sekali, di langkah terakhirnya
    purpose = await _resolve_purpose(payload, mat_snap_stage=(await db.products.find_one(
        {"id": material_pid}, {"_id": 0, "stage": 1}) or {}).get("stage"), entity_id=entity_id)
    restock_route = None
    if not payload.get("pr_id"):
        from services import restock_source_service as _rss
        _out = await db.products.find_one({"id": final_output_pid}, {"_id": 0, "id": 1, "sku": 1, "name": 1,
                                                                    "stage": 1, "template_id": 1})
        try:
            restock_route = await _rss.check_lines([(_out, "makloon")], reason=payload.get("route_reason") or "",
                                                   entity_id=entity_id, where="Order Makloon")
        except _rss.RestockRouteError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        order_warnings.extend(restock_route["warnings"])
    # G2-E (MK-3) — rantai artikel: SEMUA pembuat SPK (termasuk dari PR & Pesanan Khusus), sebelum efek samping (PO bahan).
    chain_check = await _periksa_rantai(steps, payload, final_output_pid=final_output_pid, entity_id=entity_id,
                                        actor_name=actor_name, can_deviate=can_deviate, warnings=order_warnings)
    for gudang, barang in ((from_wh if mode == "buy_process" else "", material_pid), (target_wh, final_output_pid)):   # ATURAN-GUDANG — peringatan dini
        if sebab := await _pr.sebab_ditolak(gudang, [{"product_id": barang, "owner_entity_id": entity_id}], singgah=_pr.DATANG, mutu=False):
            order_warnings.append(sebab)
    persetujuan = await penilai({
        "entity_id": entity_id, "material_product_id": material_pid, "material_label": mat_snap["sku"] or mat_snap["name"],
        "material_qty": material_qty, "steps": steps,
        "material_price": float(payload.get("material_price") or 0) if mode == "buy_process" else 0.0}) if penilai else {}
    menunggu = persetujuan.get("approval_status") == mpj.MENUNGGU
    if periksa_saja:
        return {}
    for st in steps:   # G1-H — ditandai terpakai sesudah semua pemeriksaan lolos
        await cs.mark_used(st["contract_id"])

    # PO bahannya dibuat SESUDAH ordernya tersimpan (`makloon_po_bahan`), atau sesudah ordernya disetujui (G1-H).
    if menunggu and mode == "buy_process":
        persetujuan["approval_request"]["material_po"] = isian_po

    from services.special_order_brief import isi_dari_pr
    isi_pesanan = await isi_dari_pr(payload.get("pr_id") or "")
    order = {
        "id": mko_id, "mko_number": await _next_mko_number(entity_id), "entity_id": entity_id,
        "mode": mode,
        "material_product_id": material_pid, "material_sku": mat_snap["sku"],
        "material_name": mat_snap["name"], "material_qty": material_qty,
        "material_unit": payload.get("material_unit") or mat_snap["base_unit"],
        "material_source": "purchase" if mode == "buy_process" else "stock",
        "from_warehouse_id": from_wh, "target_warehouse_id": target_wh,
        "po_id": "", "po_number": "",
        **({"po_bahan": {"isian": isian_po}} if isian_po else {}),
        "final_output_product_id": final_output_pid,
        "final_output_sku": final_snap["sku"], "final_output_name": final_snap["name"],
        "final_output_unit": final_snap["base_unit"],
        # FASE L — lini SPK: dari produk OUTPUT akhir (itu yang menentukan papan
        # pekerjaannya); bila output belum punya lini, pakai lini bahan.
        "line_code": (final_snap.get("line_code") or mat_snap.get("line_code") or ""),
        "steps": steps,
        "forecast": {"input_qty": material_qty,
                     "expected_finished_qty": steps[-1]["expected_output_qty"],
                     "expected_byproduct_qty": round(sum(st["expected_byproduct_qty"] for st in steps), 2),
                     "method": steps[0]["estimate"]["method"] if steps else "",
                     "explain": [ln for st in steps for ln in st["estimate"].get("explain", [])]},
        "costing": {"material_cost": 0.0, "service_cost": 0.0, "aux_cost": 0.0,
                    "byproduct_credit": 0.0, "hpp_output": 0.0, "hpp_per_unit": 0.0,
                    "steps": []},
        "planned_service_cost": round(sum(parse_decimal(st.get("tariff"), 2) for st in steps), 2),
        "pr_id": payload.get("pr_id") or "", "pr_number": payload.get("pr_number") or "",
        "pr_line_no": payload.get("pr_line_no") or None,
        **persetujuan,   # G1-H — nilai yang dicakup persetujuannya, dan pengajuannya bila menunggu
        **(pesanan_khusus or {}),   # G1-H (X1-01) — QC, status Siap, dan surat jalan membaca `special_order_id` SPK
        **({"order_briefs": isi_pesanan} if isi_pesanan else {}),   # G1-A — isi pesanan khusus dari PR
        "claim_summary": {"open": 0, "pending_approval": 0, "approved": 0, "rejected": 0,
                          "approved_amount": 0.0, "needs_action": 0},
        # FASE T — biaya jasa langkah "jasa murni" yang BELUM menempel ke kain.
        # Disimpan di kepala dokumen (bukan dihitung ulang) supaya penyerapannya bisa
        # ditelusuri: langkah kain berikutnya menyerapnya, atau — bila SPK habis —
        # `gl_service.post_subcon_service_unabsorbed` mengeluarkannya dari WIP.
        "service_absorption_pending": 0.0,
        "warnings": order_warnings,
        "material_basis": "recipe" if has_recipe else "manual",
        "manual_material_reason": "" if has_recipe else manual_reason,
        "purpose": purpose,   # MP-T5b (K-74)
        "restock_route": restock_route,
        **({"chain_check": chain_check} if chain_check else {}),   # G2-E — tidak ada bila mode PT `off` (seperti dulu)
        "status": DRAFT, "notes": payload.get("notes") or "",
        "timeline": [], "created_by": actor_name, "created_at": now_iso(), "updated_at": now_iso(),
    }
    _tl(order, "created",
        # UAT 24 Okt (audit UI tahap 2) — G4-15: label mode, bukan kode mentah "(process_only)".
        f"Order dibuat ({MODE_LABELS.get(mode, mode)}) · {len(steps)} langkah · "
        f"{len({st['makloon_id'] for st in steps if st.get('makloon_id')})} mitra")
    if menunggu:
        _tl(order, "approval_requested", f"Menunggu persetujuan {await mpj.tunggu(order)} sebelum bahannya bisa dikirim")
    dev = (chain_check or {}).get("deviation")
    if dev:   # G2-E (O11-3) — penyimpangan tercatat di linimasa SPK (alasan + temuan)
        _tl(order, "route_deviation", f"Menyimpang dari rute artikel — alasan: {dev['reason']}. "
                                      + _chain.ringkas([f["message"] for f in chain_check["findings"]], 2))
    # Rincian HPP berjenjang sudah tersedia sejak draft (rencana) — dipakai wizard.
    _recompute_status_and_costing(order)
    order["status"] = DRAFT
    beli = mode == "buy_process" and not menunggu
    if beli:   # ordernya lahir bersama kunci pembuatan PO-nya: server mati sesudah ini → diteruskan penyapu niat
        order[_saga.LOCK] = _saga.kunci_baru(mpb.AKSI, actor_name, {"isian": isian_po, "pelaku": actor_name})
    await db.makloon_orders.insert_one(dict(order))
    if beli:
        from services import pegangan
        pegangan.pegang_kunci("makloon_orders", order)
    await taut_dokumen_order(order)
    if beli:
        order = await mpb.jalankan(order)
    if dev:   # G2-E (O11-3) — jejak audit penyimpangan (siapa, alasan, temuan)
        from dependencies import audit as _audit
        await _audit(actor_name, "makloon_route_deviation", "makloon_order", order["id"],
                     {"mko_number": order["mko_number"], "reason": dev["reason"], "mode": chain_check["mode"],
                      "route_id": chain_check.get("route_id", ""),
                      "findings": [{"kind": f["kind"], "seq": f["seq"], "message": f["message"]}
                                   for f in chain_check["findings"]]},
                     reason=dev["reason"], scope_entity_id=entity_id)
    # P05 DEC-07 — bahan dikunci SAAT order dibuat (jalur PR: setelah cadangan PR dipindah).
    if not order.get("pr_id") and not menunggu:
        from services import material_reservation_service as _mres
        await _mres.reserve_for_mko(order, actor_name)
    return safe_doc((await mpb.tandai([order]))[0])


async def po_bahan_tertunda(order: Dict[str, Any], isian: Dict[str, Any], pembuat: str) -> Dict[str, str]:
    """G1-H — PO bahan order yang baru disetujui. Aman diulang. {"sebab": …} = belum bisa dibuat."""
    return await mpb.buat(order, isian, pembuat)


async def taut_dokumen_order(order: Dict[str, Any]) -> None:
    """FASE G-4 — order makloon menaut ke kontrak & PO bahan (bila ada), dua arah. Aman diulang."""
    from services import doc_refs_service as _refs
    for st in order.get("steps") or []:
        if st.get("contract_id"):
            await _refs.safe_link(("makloon_order", order["id"]),
                                  ("supplier_contract", st["contract_id"]), "fulfills",
                                  note=f"kontrak langkah {st.get('seq', '')}".strip())
    if order.get("po_id"):
        await _refs.safe_link(("makloon_order", order["id"]),
                              ("purchase_order", order["po_id"]), "parent",
                              note="PO bahan makloon")


async def _periksa_rantai(steps: List[Dict[str, Any]], payload: Dict[str, Any], *, final_output_pid: str,
                          entity_id: str, actor_name: str, can_deviate: bool,
                          warnings: List[str]) -> Optional[Dict[str, Any]]:
    """G2-E (MK-3) — terapkan `makloon.rantai_artikel` PT pada langkah SPK yang sudah dibangun.

    `off` → None (dokumen tanpa `chain_check`, seperti dulu). `warn` → temuan jadi peringatan SPK; alasan opsional
    (tercatat bila diisi). `block` → temuan: tanpa alasan 409; tanpa izin `makloon_order.deviate_route` 403; keduanya
    ada → tersimpan dengan `deviation` (O11-3). Alasan = `route_reason` (isian Wizard "Alasan bila menyimpang dari rute
    utama", juga dipakai cek jalur makloon/beli)."""
    from services import article_chain_service as _chain
    mode = await _chain.mode(entity_id)
    if mode == "off":
        return None
    hasil = await _chain.periksa_spk(steps, final_pid=final_output_pid, entity_id=entity_id,
                                     route_id=str(payload.get("route_id") or ""))
    findings = hasil["findings"]
    msgs = [f["message"] for f in findings]
    reason = str(payload.get("route_reason") or "").strip()[:300]
    if findings and mode == "block":
        if not reason:
            raise HTTPException(status_code=409, detail=(
                f"SPK menyimpang dari rantai artikel {hasil['artikel']}: {_chain.ringkas(msgs)} "
                "Ikuti rute dan kain dasar di Master Produk, atau tulis alasan menyimpang dari rute."))
        if not can_deviate:
            from dependencies import denied_message
            raise HTTPException(status_code=403, detail=(
                denied_message([("makloon_order", "deviate_route")])
                + f" SPK ini menyimpang dari rantai artikel {hasil['artikel']}: {_chain.ringkas(msgs, 1)}"))
    warnings.extend(f"Rantai artikel: {m}" for m in msgs)
    route = hasil["route"] or {}
    return {"mode": mode, "checked_at": now_iso(), "artikel": hasil["artikel"],
            "route_id": route.get("id", ""), "route_name": route.get("name", ""),
            "route_is_primary": bool(route.get("is_primary")),
            "findings": findings, "info": hasil["info"],
            "deviation": ({"reason": reason, "by": actor_name, "at": now_iso(),
                           "kinds": sorted({f["kind"] for f in findings})} if findings and reason else None)}


# ─── Issue ───────────────────────────────────────────────────────────────────

async def _source_stock_rows(product_id: str, entity_id: str, mko_id: str = "") -> List[Dict[str, Any]]:
    """Stok `available` bahan per gudang MILIK entitas SPK — dasar pilihan gudang issue.
    FIX-9 — `mko_id` (langkah 1): panjang yang dikunci cadangan MKO itu sendiri ikut dihitung (kunci keluar dari
    `available_qty` saldo, tetapi memang untuk issue ini) + `locked_for_this_qty` per gudang.
    G5-B — `available_qty` tanpa bagian yang sudah dijanjikan ke pesanan (`hak_roll`); bagian itu di `dijanjikan_qty` + nomor
    pesanannya di `dijanjikan_ke`."""
    from services import hak_roll
    rows = await db.inventory_balances.find(
        {"product_id": product_id, "owner_entity_id": entity_id, "available_qty": {"$gt": 0}},
        {"_id": 0, "warehouse_id": 1, "available_qty": 1}).to_list(200)
    hak = await hak_roll.hitung([product_id], entity_id) if rows else hak_roll.Hak()
    janji = {w: n for (_p, w, _e), (n, _r) in hak.per_gudang().items()}
    avail = {r["warehouse_id"]: round(max(float(r.get("available_qty") or 0) - janji.get(r["warehouse_id"], 0.0), 0.0), 2) for r in rows}
    mine: Dict[str, float] = {}
    if mko_id:
        from services import material_reservation_service as _mres
        from services import makloon_roll_lock as _mlk
        for rid in await _mres.own_lock_ids(mko_id, product_id):
            for x in await _mlk.actual_locks(rid):
                mine[x["warehouse_id"]] = mine.get(x["warehouse_id"], 0.0) + float(x["qty"])
    whs = {w["id"]: w for w in await db.warehouses.find({}, {"_id": 0, "id": 1, "name": 1, "code": 1}).to_list(200)}
    out = [{"warehouse_id": w, "warehouse_name": whs.get(w, {}).get("name", w),
            "warehouse_code": whs.get(w, {}).get("code", ""),
            "available_qty": round(avail.get(w, 0.0) + mine.get(w, 0.0), 2),
            **({"dijanjikan_qty": round(janji[w], 2), "dijanjikan_ke": list(dict.fromkeys(
                b["number"] for b in hak.bagian if b["warehouse_id"] == w))} if janji.get(w) else {}),
            **({"locked_for_this_qty": round(mine[w], 2)} if mine.get(w) else {})}
           for w in dict.fromkeys(list(avail) + list(mine))]
    out.sort(key=lambda x: -x["available_qty"])
    return out


async def _assert_source_stock(product_id: str, wh: str, entity_id: str, qty: float,
                               step: Dict[str, Any], mko_id: str = "") -> None:
    """Pesan 409 yang MENUNTUN bila bahan di gudang asal tidak cukup (bukan angka telanjang).
    FIX-9 — `mko_id`: panjang yang dikunci cadangan MKO ini (tidak lagi masuk "tersedia" saldo, tetapi memang milik
    issue ini) ikut dihitung tersedia."""
    rows = await _source_stock_rows(product_id, entity_id, mko_id)
    here = next((r for r in rows if r["warehouse_id"] == wh), None)
    have = round(here["available_qty"] if here else 0.0, 2)
    if have + 0.01 >= qty:
        return
    whdoc = await db.warehouses.find_one({"id": wh}, {"_id": 0, "name": 1}) or {}
    ent = await db.business_entities.find_one({"id": entity_id}, {"_id": 0, "short_name": 1, "legal_name": 1}) or {}
    unit = step.get("input_unit") or ""
    others = [r for r in rows if r["warehouse_id"] != wh and r["available_qty"] > 0]
    hint = (" Gudang lain yang punya stok: " + "; ".join(
        f"{r['warehouse_name']} {r['available_qty']:g} {unit}" for r in others[:3]) + "."
        if others else " Tidak ada gudang lain yang menyimpan bahan ini atas nama badan usaha tersebut — terima barang masuk/transfer lebih dulu.")
    raise HTTPException(status_code=409, detail=(
        f"Bahan {step.get('input_name') or product_id} di {whdoc.get('name') or wh} milik "
        f"{ent.get('short_name') or ent.get('legal_name') or entity_id} hanya tersedia {have:g} {unit}, "
        f"butuh {qty:g} {unit} untuk langkah {step.get('seq')}."
        + (f" {here['dijanjikan_qty']:g} {unit} lagi sudah tiba untuk {' dan '.join(here['dijanjikan_ke'])}." if (here or {}).get("dijanjikan_qty") else "")
        + hint))


async def issue_step(mko_id: str, seq: int, *, from_warehouse_id: str = "",
                     doc_uom: str = "", doc_qty: Any = 0,
                     roll_ids: Optional[List[str]] = None, roll_codes: Optional[List[str]] = None,
                     actor_name: str = "system", sent_from: Optional[Dict[str, Any]] = None,
                     can_approve_deviation: bool = False, deviation_reason: str = "",   # GRG — toleransi kirim
                     pre_approval: Optional[Dict[str, Any]] = None, dari_daftar: bool = False) -> Dict[str, Any]:
    """Keluarkan bahan langkah `seq` ke mitra. `roll_ids`/`roll_codes` (nomor roll/EPC) diisi → roll TERTENTU yang
    keluar dan qty = Σ panjangnya (`makloon_issue_rolls`); kosong → jalur lama berdasarkan jumlah (FEFO).
    GRG — kiriman dari gudang sendiri dinilai toleransinya (`makloon_kirim_toleransi.periksa`):
    `can_approve_deviation` + `deviation_reason` = persetujuan langsung, `pre_approval` = persetujuan daftar kirim.
    PP-03 (A23) — selama langkahnya punya daftar kirim, bahan hanya keluar menurut daftar itu (`dari_daftar`)."""
    order = await _get_order(mko_id)
    tl_awal = len(order.get("timeline") or [])   # G4 MT I-1 — baris Riwayat sesudah potret ini didorong, bukan ditimpa
    if order.get("status") == CANCELLED:
        raise HTTPException(status_code=409, detail="Order sudah dibatalkan")
    step = _find_step(order, seq)
    if step.get("status") != "pending":
        raise HTTPException(status_code=409, detail=f"Step {seq} sudah di-issue/diterima")
    await mpj.tahan_langkah(order, seq, "Bahan bisa dikirim")   # G1-H
    semula = copy.deepcopy(order)
    # FASE T — langkah "jasa murni" TIDAK memindahkan kain. Tanpa penjaga ini, kain
    # akan keluar ke bucket `subcon` pada langkah yang seharusnya tak menyentuhnya,
    # lalu tak pernah kembali (tidak ada penerimaan roll) — stok "hilang" tanpa jejak.
    if str(step.get("material_flow") or FLOW_MOVES) == FLOW_SERVICE:
        raise HTTPException(
            status_code=409,
            detail=f"Langkah {seq} ({step.get('stage_label') or step.get('process_type')}) "
                   "adalah JASA MURNI — tidak ada kain yang dikirim ke mitra. Pakai aksi "
                   "\"Catat Jasa\" untuk mencatat tagihan jasanya. Bila kain memang harus "
                   "dikirim, ubah aliran kain langkah ini menjadi \"kain dikirim & kembali\".")
    # Rantai: step>1 harus setelah step sebelumnya diterima
    if seq > 1:
        prev = _find_step(order, seq - 1)
        if prev.get("status") != "received":
            raise HTTPException(status_code=409, detail=f"Step {seq-1} harus diterima dulu")
    wh = from_warehouse_id or order.get("from_warehouse_id") or ""
    if not wh:
        raise HTTPException(status_code=400, detail="Gudang sumber bahan wajib diisi")
    if not (dari_daftar or sent_from):
        from services.makloon_daftar_kirim import tolak_kirim_langsung
        await tolak_kirim_langsung(mko_id, seq, wh)
    # PK-37 (K-03) — PERIKSA periode buku hari ini sebelum bahan keluar gudang (jurnal persediaan → WIP makloon).
    from services.book_date import periksa_periode_dokumen_409
    await periksa_periode_dokumen_409(order.get("entity_id") or "", None, jenis="dokumen makloon")
    if not step.get("makloon_id"):   # MP-T2 (K-61) — SPK draf boleh tanpa mitra, kirim bahan tidak
        raise HTTPException(status_code=400, detail=f"Isi mitra langkah {seq} sebelum mengirim bahan.")
    input_pid = step["input_product_id"]
    input_qty = round(float(step["input_qty"] or 0), 2)
    # FIX-9 — cadangan makloon MKO ini (langkah 1) DIKUNCI di roll: roll itu boleh dikirim & kuncinya dilepas.
    from services import material_reservation_service as _mres
    own_ids = await _mres.own_lock_ids(mko_id, input_pid) if seq == 1 else []
    for _rid in own_ids:   # sisa belum terkunci (stok kurang saat lahir / kunci dipinjam SO) dicoba dikunci dulu
        await _mres.safe_lock(_rid, actor_name, "isi kunci sebelum issue")
    # Kasus celup (20 roll Esmica Blue) — roll TERTENTU yang dimuat ke truk; qty = Σ panjang roll (satuan dasar).
    picked = await mir.pick_rolls(order, step, wh, roll_ids=roll_ids, roll_codes=roll_codes, own_lock_ids=own_ids) \
        if (roll_ids or roll_codes) else None
    if picked:
        input_qty = picked["qty"]

    # FASE D (PS-08/D-07) — mitra boleh memakai satuan sendiri (kg/bale/roll):
    # konversi ke satuan dasar + SIMPAN JEJAK. Bila diisi, qty dokumen menang (kecuali roll dipilih: roll fisik menang).
    uom_trail = None
    deviation = None
    if doc_uom and parse_decimal(doc_qty) > 0:
        prod = await db.products.find_one({"id": input_pid}, {"_id": 0}) or {}
        try:
            uom_trail = await uomr.convert_with_trail(prod, doc_qty, doc_uom,
                                                      prod.get("base_unit") or "",
                                                      context=f"makloon_issue:{mko_id}:{seq}")
        except uomr.UomRuleError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not picked:
            input_qty = round(float(uom_trail["base_qty"]), 3)
        if input_qty <= 0:
            raise HTTPException(status_code=400, detail="Qty bahan hasil konversi harus > 0")
    # GRG (spec §6.2) — toleransi kirim dari gudang sendiri (terusan mitra tidak dinilai), dinilai terhadap rencana
    # SPK SEBELUM `apply_issue_qty` mengubahnya dan sebelum klaim saga: ditolak = 409 tanpa tulisan apa pun.
    persetujuan = None
    if not sent_from:
        from services import makloon_kirim_toleransi as _tol
        persetujuan = await _tol.periksa(
            order, step, input_qty, roll_ids=[r["id"] for r in (picked or {}).get("rolls", [])], actor_name=actor_name,
            can_approve=can_approve_deviation, alasan=deviation_reason, persetujuan_daftar=pre_approval)
    if picked or uom_trail:
        # P05 ACC-34 — issue parsial: estimasi hasil ikut diskalakan, kalau tidak hasil wajar
        # dari bahan yang dikirim terbaca "kurang dari estimasi" dan membuka klaim palsu.
        deviation = mir.apply_issue_qty(step, input_qty)
        if persetujuan and deviation:   # GRG — persetujuan selisih ikut tercatat di penyimpangan + Riwayat
            deviation["persetujuan"] = persetujuan
            _tl(order, "issue_deviation_approved",
                f"Step {seq}: selisih disetujui {persetujuan['oleh']} — {persetujuan['alasan']}")
        if deviation:   # G1-D MK-0 (N10-01) — langkah sesudahnya + estimasi hasil akhir ikut (beruntun)
            await _reestimate_next(order, seq, float(step.get("expected_output_qty") or 0))
            _refresh_forecast(order)

    await _assert_source_stock(input_pid, wh, order["entity_id"], input_qty, step, mko_id if own_ids else "")
    # L04 LN-043 — dicek SESUDAH konversi dokumen: issue parsial memakai qty yang benar-benar dikirim.
    # W2-REQ-07 — bahan yang sudah dicadangkan untuk PR/MKO LAIN tidak boleh dipakai di sini.
    # FIX-9 — cadangan lain yang TERKUNCI sudah tidak bebas di roll/saldo; yang dikurangkan di sini hanya sisanya
    # yang BELUM terkunci. Kunci MKO ini sendiri dihitung kembali sebagai bebas untuk issue ini.
    _held = await _mres.unlocked_by_others(input_pid, order["entity_id"], exclude_ref_id=mko_id)
    if _held > 0:
        _own_all = await _mres.own_locked_qty(mko_id, input_pid) if own_ids else 0.0
        _free = round(await _mres.free_for_commitment(input_pid, order["entity_id"], exclude_ref_id=mko_id)
                      + _own_all, 3)
        if _free + 0.01 < input_qty:
            raise HTTPException(status_code=409, detail=(
                f"Bahan {step.get('input_name') or input_pid}: {_held:g} sudah dicadangkan untuk order lain; "
                f"bebas {_free:g}, butuh {input_qty:g} untuk langkah {seq}."))
    # G1-H — bahan yang dikirim lebih banyak daripada rencana menaikkan nilai ordernya: dinilai ulang sebelum roll keluar.
    ongkos = await mpj.jasa_kontrak(order, step, hasil=float(step.get("expected_output_qty") or 0), bahan=input_qty, roll=len((picked or {}).get("rolls") or []) or int(step.get("qty_rolls") or 0))
    order.update(await mpj.periksa_ketikan(semula, seq, jenis=mpj.JUMLAH, jumlah_awal=input_qty if seq == 1 else 0, kontrak=ongkos, actor_name=actor_name))

    ref = {"type": "subcon", "id": step["issue_ref"], "makloon_id": step.get("makloon_id"),
           "makloon_name": step.get("makloon_name"), "mko_id": mko_id, "mko_number": order.get("mko_number"),
           "step": seq, "created_by": actor_name, "created_at": now_iso()}
    # G2-F (N10-03) — peta lead time tenggat dibaca SEBELUM klaim (G2-fix, tinjauan akhir makloon I2): sesudah roll
    # keluar sampai tulisan CAS tidak ada bacaan database yang bisa memutus saga; galat → tenggat kosong + catatan.
    # G7-T (KB-06) — bacaan itu dan pembetulannya kini di `_jalankan_kirim_bahan` (dipakai bersama pelanjutnya).
    # FIX-3b (B2b STM-OUT-6 / MKO-01) — klaim MKO (langkah masih `pending`, order belum batal) SEBELUM roll keluar &
    # jurnal; tulisan akhir CAS token klaim (dulu `replace_one({id})` dari snapshot tanpa prasyarat: issue ganda /
    # issue ↔ batal bersamaan saling menimpa).
    _lk = await _saga.claim("makloon_orders", mko_id, "mko_issue_step", actor=actor_name,
                            precondition={"status": {"$ne": CANCELLED}, **mpj.TIDAK_MENUNGGU,
                                          "steps": {"$elemMatch": {"seq": step.get("seq"), "status": "pending"}}},
                            niat={"seq": seq, "order": order, "tl_awal": tl_awal, "ref": ref, "own_ids": own_ids,
                                  "input_qty": input_qty, "wh": wh, "uom_trail": uom_trail, "deviation": deviation,
                                  "roll_ids": [r["id"] for r in picked["rolls"]] if picked else None,
                                  "pelaku": actor_name, "sent_from": sent_from})
    return await _jalankan_kirim_bahan(mko_id, _lk, order, rolls=picked["rolls"] if picked else None)


async def lanjutkan_kirim_bahan(doc: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """G7-T (KB-06) — teruskan kirim bahan yang prosesnya mati: roll yang sudah di mitra dihitung, sisanya dikirim."""
    from services import niat
    lk = await niat.ambil_kunci("makloon_orders", doc, "mko_issue_step")
    return await _jalankan_kirim_bahan(doc["id"], lk, lk[_saga.LOCK]["niat"]["order"], lanjut=True)


async def _jalankan_kirim_bahan(mko_id: str, lk: Dict[str, Any], order: Dict[str, Any], *,
                                rolls: Optional[List[Dict[str, Any]]] = None, lanjut: bool = False) -> Dict[str, Any]:
    """Semua tulisan kirim bahan sesudah klaim; isiannya dari niat di kunci (`order` = potret sebelum klaim)."""
    from services import makloon_wip_service as _wip
    from services import material_reservation_service as _mres
    n, _tok = lk[_saga.LOCK]["niat"], lk[_saga.LOCK]["token"]
    seq, ref, own_ids, wh, input_qty = n["seq"], n["ref"], n["own_ids"], n["wh"], n["input_qty"]
    uom_trail, deviation, actor_name, sent_from = n["uom_trail"], n["deviation"], n["pelaku"], n["sent_from"]
    tl_awal = n["tl_awal"]
    step = _find_step(order, seq)
    input_pid = step["input_product_id"]
    sudah: List[Dict[str, Any]] = []
    try:
        _peta_tenggat = await _wip.peta_tenggat(step)   # sebelum roll keluar (lihat catatan N10-03 di `issue_step`)
        if lanjut:
            sudah = await sb.pindahan_tertinggal(ref, "subcon", "subcon_issue")
        kurang = round(input_qty - sum(x["length"] for x in sudah), 2)
        if lanjut and n["roll_ids"] is not None:
            belum = set(n["roll_ids"]) - {x["roll_id"] for x in sudah}
            rolls = await db.inventory_rolls.find({"id": {"$in": sorted(belum)}}, {"_id": 0}).to_list(len(belum) or 1)
            if abs(sum(float(r.get("length_remaining") or 0) for r in rolls) - kurang) > 0.01:
                raise HTTPException(status_code=409, detail="Roll yang dipilih sudah berubah. Pilih ulang rollnya lalu kirim lagi.")
        if kurang <= 0.01:
            res: Dict[str, Any] = {"rolls": []}
        elif n["roll_ids"] is not None:
            res = await sb.issue_rolls_to_subcon(rolls, ref, own_lock_ids=own_ids)
        else:
            res = await sb.issue_to_subcon(input_pid, wh, order["entity_id"], kurang, ref, own_lock_ids=own_ids)
        if sudah:
            res["rolls"] = sudah + list(res.get("rolls") or [])
            res["value"] = await sb._value_of_moved(res["rolls"])
    except Exception:
        if sudah:   # tidak bisa dituntaskan → semuanya kembali ke gudang, bukan setengah di mitra
            await sb.move_rolls_by_ref(ref["id"], "available", movement_type="subcon_issue_rollback",
                                       from_statuses=["subcon"])
        await _saga.release("makloon_orders", mko_id, _tok)
        for _rid in own_ids:   # FIX-9 — issue gagal di tengah: kunci yang ikut terlepas dipasang lagi (idempoten)
            await _mres.safe_lock(_rid, actor_name, "issue gagal — kunci dipulihkan")
        raise
    material_value = res["value"]
    # PK-18 (IV-04) — roll SUDAH di mitra: langkah dimajukan + klaim dilepas DULU (`gl_status: pending`), jurnal
    # sesudahnya lewat pintu tahan-gagal. Dulu jurnal gagal = 500 dengan roll di mitra dan langkah tetap `pending`.
    step.update({"status": "issued", "material_value": material_value, "gl_status": "pending",
                 "issued_at": now_iso(), "from_warehouse_id": wh,
                 "issue_uom_trail": uom_trail, "issue_mode": "rolls" if n["roll_ids"] is not None else "qty",
                 "issued_roll_ids": [m.get("roll_id") for m in res.get("rolls") or [] if m.get("roll_id")],
                 "issue_deviation": deviation})
    # G2-F (N10-03) — tenggat langkah dari lead time langkah > kontrak > mitra, tersimpan di tulisan CAS yang sama
    # (murni: peta dibaca sebelum klaim).
    if not _wip.pasang_tenggat(step, _peta_tenggat):
        _tl(order, "due_unread", f"Step {seq}: tenggat belum terbaca (lead time kontrak/mitra gagal dibaca) — catat "
            "janji kirim mitra lewat Catat progres.")
    _tl(order, "issued", f"Step {seq}: issue {input_qty} {step.get('input_unit')} "
        f"{step.get('input_name')} → {step.get('makloon_name') or 'makloon'} ({rupiah(material_value)})"
        + (f" · dokumen {uom_trail['doc_qty']:g} {uom_trail['doc_uom']}" if uom_trail else "")
        + (f" · {len(n['roll_ids'])} roll dipilih/dipindai" if n["roll_ids"] is not None else ""))
    if deviation:
        _tl(order, "issue_deviation", f"Step {seq}: qty dikirim {deviation['issued_qty']:g} ≠ rencana "
            f"{deviation['planned_qty']:g} {deviation['unit']} ({deviation['diff_pct']:+g}%) — estimasi hasil diskalakan.")
    order["status"] = IN_PROCESS
    order["updated_at"] = now_iso()
    order.pop(_saga.LOCK, None)
    if seq == 1:   # G7-T — sebelum kuncinya dilepas (idempoten): mati sesudahnya tidak meninggalkan cadangan menggantung
        await _mres.consume_for_issue(mko_id, input_pid, input_qty, actor_name, op=ref["id"])   # FIX-9
    try:   # MP-T5a — surat jalan kirim bahan (dokumen; kegagalan tidak membatalkan pengiriman yang sudah tercatat)
        await _record_shipment(order, step, actor_name=actor_name, sent_from=sent_from)   # G7-T — sebelum kunci dilepas
    except Exception as exc:  # noqa: BLE001
        logger.warning("[issue_step] surat jalan kirim bahan gagal dicatat: %s", exc)
    # FIX-3b — CAS token; G4 MT I-1 — tulisan terarah (potret dibaca SEBELUM klaim: `replace_one` dulu menimpa lampiran
    # progres & baris Riwayat yang masuk sesudahnya).
    await pintu_status.tulis("makloon_orders", {"id": mko_id, f"{_saga.LOCK}.token": _tok}, _tulisan_akhir_saga(order, tl_awal),
                             aktor=actor_name)
    await janji_ikut(order)
    await _post_step_gl(order, step)   # PK-18
    return safe_doc(order)


async def _post_step_gl(order: Dict[str, Any], step: Dict[str, Any]) -> None:
    """PK-18 — jurnal langkah lewat `posting_registry.durable_makloon_step` (resep yang sama dengan Ulang Posting);
    hasilnya disalin ke langkah di memori supaya jawaban API memuat `gl_status`/`gl_error`."""
    from services import posting_registry as _preg
    jr = await _preg.durable_makloon_step(order, int(step["seq"]))
    step.update({"gl_status": jr["gl_status"], "gl_error": jr["gl_error"],
                 "journal_entry_id": jr["journal_entry_id"]})


# ─── FASE T — Catat Jasa (langkah "jasa murni": kain TIDAK bergerak) ─────────

async def _reestimate_step(nxt: Dict[str, Any], input_qty: float, entity_id: str = "") -> None:
    """Satu langkah yang belum dikirim: bahan masuk = `input_qty`, estimasi hasil dihitung ulang (rumus GSM yang sama
    dengan saat SPK dibuat).

    G1-D MK-0 (N10-01) — data GSM/lebar tidak lengkap (metode `unknown`) dulu dihitung `compute_forecast` dengan yield 1,
    sehingga 90 yard bahan menjadi "86,4 kg" hasil (1:1 lintas satuan, diam-diam). Kini sama dengan saat dibuat: rumus
    resep yang dipakai saat SPK dibuat (`formula`), atau — tanpa rumus — estimasi rencana diskalakan qty baru ÷ qty lama
    (estimasi 0 tetap 0 beserta peringatannya)."""
    old_in = float(nxt.get("input_qty") or 0)
    old_out = float(nxt.get("expected_output_qty") or 0)
    old_by = float(nxt.get("expected_byproduct_qty") or 0)
    nxt["input_qty"] = input_qty
    nxt_in = await produk_estimasi(nxt.get("input_product_id") or "")
    nxt_out = await produk_estimasi(nxt.get("output_product_id") or "") or nxt_in
    est_next = await mcalc.estimate_output(
        input_product=nxt_in, output_product=nxt_out, input_qty=input_qty,
        shrinkage_pct=nxt.get("shrinkage_pct", nxt.get("waste_pct") or 0),
        shrinkage_source=nxt.get("shrinkage_source") or "kontrak/kebijakan",
        yield_factor=nxt.get("yield_factor") or 0,
        yield_reason=nxt.get("yield_override_reason") or "",
        byproduct_pct=nxt.get("byproduct_pct") or 0,
        process_type=nxt.get("process_type") or "",
        changes_stage=nxt.get("changes_stage", True) is not False,
        stage_code=nxt.get("stage_code") or "", stage_label=nxt.get("stage_label") or "",
        material_flow=nxt.get("material_flow") or FLOW_MOVES,
        material_flow_source=nxt.get("material_flow_source") or "", konversi=await konversi_berat(entity_id))
    if est_next["method"] == "unknown" and nxt.get("formula"):
        fc = await compute_forecast({"input_qty": input_qty, "yield_factor": nxt.get("yield_factor") or 1.0,
                                     "waste_pct": nxt.get("waste_pct"), "byproduct_pct": nxt.get("byproduct_pct"),
                                     "formula": nxt.get("formula") or "", "recipe_id": nxt.get("recipe_id") or ""})
        est_next["method"] = "formula"
        est_next["expected_output_qty"] = fc["expected_output"]
        est_next["expected_byproduct_qty"] = fc["expected_byproduct"]
        est_next["explain"].append(f"Formula resep dipakai: {fc.get('formula_used')} → {fc['expected_output']:g}")
    elif est_next["method"] == "unknown":
        ratio = input_qty / old_in if old_in > 0 else 0.0
        est_next["expected_output_qty"] = round(old_out * ratio, 3)
        est_next["expected_byproduct_qty"] = round(old_by * ratio, 3)
        est_next["explain"].append(
            f"Estimasi rencana {old_out:g} diskalakan dengan bahan masuk {input_qty:g} ÷ {old_in:g} → "
            f"{est_next['expected_output_qty']:g} (rumus GSM tidak bisa dipakai).")
    nxt["estimate"] = est_next
    nxt["expected_output_qty"] = est_next["expected_output_qty"]
    nxt["expected_byproduct_qty"] = est_next["expected_byproduct_qty"]


async def _reestimate_next(order: Dict[str, Any], seq: int, actual_out: float, *, bs_keluar: float = 0.0,
                           unit: str = "") -> None:
    """Set input langkah berikutnya = hasil aktual langkah `seq`, lalu estimasi ulang — BERUNTUN sampai langkah
    terakhir yang belum dikirim (G1-D MK-0, N10-01: dulu hanya `seq + 1`, sehingga estimasi hasil akhir dan "barang
    akan datang" tetap angka saat SPK dibuat). Berhenti di langkah pertama yang sudah dikirim/diterima.

    Dipakai jalur penyelesaian langkah (terima kain & catat jasa) dan kirim bahan dengan qty ≠ rencana, supaya semuanya
    memakai rumus yang sama. Sebelum FASE T logika ini hanya ada di `receive_step`; menyalinnya akan melahirkan dua versi
    estimasi yang perlahan berbeda.

    GRG-BSK-FIX (I1) — `bs_keluar` (satuan `unit`) = Σ panjang roll BS hasil langkah `seq` yang TIDAK ikut ke langkah
    berikutnya (pengaturan `makloon.bs_lanjut_langkah` mati): bahan langkah berikutnya = `actual_out − bs_keluar`, dan
    penjelasan estimasinya menyebut roll BS itu.
    """
    carried = float(actual_out or 0)
    catatan_bs = ""
    if float(bs_keluar or 0) > 0:   # GRG-BSK-FIX (I1)
        carried = max(0.0, round(carried - float(bs_keluar), 2))
        catatan_bs = (f"Roll BS hasil langkah {int(seq)} ({float(bs_keluar):g} {unit}".rstrip()
                      + ") tidak ikut ke langkah ini — dijual lewat Pesanan BS (pengaturan \"Roll BS ikut ke langkah "
                      "makloon berikutnya\" mati).")
    for nxt in sorted((s for s in order["steps"] if int(s["seq"]) > int(seq)), key=lambda s: int(s["seq"])):
        if nxt.get("status") != "pending":
            break
        await _reestimate_step(nxt, carried, order.get("entity_id") or "")
        if catatan_bs:   # GRG-BSK-FIX (I1) — hanya langkah tepat sesudahnya
            nxt["estimate"].setdefault("explain", []).insert(0, catatan_bs)
            catatan_bs = ""
        carried = float(nxt.get("expected_output_qty") or 0)


def _panjang_bs_langkah(rolls_in: List[Dict[str, Any]], kir: List[Dict[str, Any]]) -> float:
    """GRG-BSK-FIX (I1) — Σ panjang roll grade BS hasil satu langkah: baris terima akhir (termasuk kiriman sebagian
    yang digabung) + baris kiriman per kiriman yang sudah jadi stok. Grade dinormalkan seperti `bs_nilai.adalah_bs`."""
    from services.bs_nilai import adalah_bs
    baris = list(rolls_in or []) + [r for x in kir or [] for r in x.get("rolls") or []]
    return round(sum(round(float(r.get("length") or 0), 2) for r in baris if adalah_bs(r.get("grade"))), 2)


async def periksa_grade_hasil(rolls_in: List[Dict[str, Any]]) -> None:
    """PP-17 — grade yang dihitung petugas disimpan di rollnya, jadi yang tidak dikenal ditolak sebelum apa pun ditulis (dulu diam-diam menjadi A)."""
    import domain_registry as dr
    asing = sorted({str(r["grade"]) for r in rolls_in if r.get("grade") and dr.normalize_grade(r["grade"])["value"] is None})
    if asing:
        raise HTTPException(status_code=400, detail=f"Grade {', '.join(asing)} tidak dikenal. Pilih salah satu: {', '.join(dr.active_grade_values())}.")


def _refresh_forecast(order: Dict[str, Any]) -> None:
    """G1-D MK-0 (N10-01) — `forecast` SPK dari langkah saat ini (dulu hanya ditulis saat SPK dibuat, padahal dibaca
    daftar Order Makloon, rincian, buku bahan makloon, Pesanan Khusus). `based_on_step` = langkah diterima terakhir
    (0 = masih rencana)."""
    steps = sorted(order.get("steps") or [], key=lambda s: int(s.get("seq") or 0))
    if not steps:
        return
    received = [int(s.get("seq") or 0) for s in steps if s.get("status") == "received"]
    fc = dict(order.get("forecast") or {})
    fc.update({"input_qty": steps[0].get("input_qty"),
               "expected_finished_qty": steps[-1].get("expected_output_qty"),
               "expected_byproduct_qty": round(sum(float(st.get("expected_byproduct_qty") or 0) for st in steps), 2),
               "explain": [ln for st in steps for ln in (st.get("estimate") or {}).get("explain", [])],
               "based_on_step": max(received) if received else 0})
    order["forecast"] = fc


# ─── G1-D MK-0 (N10-02) — perkiraan tiba hasil akhir SPK ("barang akan datang") ──────────────────────────────────────

def _lead_days(step: Dict[str, Any], contracts: Dict[str, Dict[str, Any]], partners: Dict[str, Dict[str, Any]]) -> int:
    """Lead time satu langkah (hari): langkah > kontrak > mitra (data master yang sudah ada); 0 = tidak diketahui."""
    for v in (step.get("lead_time_days"), (contracts.get(step.get("contract_id") or "") or {}).get("lead_time_days"),
              (partners.get(step.get("makloon_id") or "") or {}).get("lead_time_days")):
        try:
            n = int(float(v or 0))
        except (TypeError, ValueError):
            n = 0
        if n > 0:
            return n
    return 0


async def lead_time_maps(orders: List[Dict[str, Any]]) -> tuple:
    """(kontrak, mitra) {id: {lead_time_days}} untuk semua langkah `orders` — dua kueri, bukan per SPK."""
    cids = sorted({s.get("contract_id") for o in orders for s in o.get("steps") or [] if s.get("contract_id")})
    mids = sorted({s.get("makloon_id") for o in orders for s in o.get("steps") or [] if s.get("makloon_id")})
    contracts = {c["id"]: c async for c in db.supplier_contracts.find(
        {"id": {"$in": cids}}, {"_id": 0, "id": 1, "lead_time_days": 1})} if cids else {}
    partners = {m["id"]: m async for m in db.makloons.find(
        {"id": {"$in": mids}}, {"_id": 0, "id": 1, "lead_time_days": 1})} if mids else {}
    return contracts, partners


def perkiraan_tiba(order: Dict[str, Any], contracts: Dict[str, Dict[str, Any]], partners: Dict[str, Dict[str, Any]],
                   today: str) -> tuple:
    """(eta `YYYY-MM-DD` | "", dasar) hasil akhir SPK. Dasar: `janji_mitra` (janji kirim terbaru di langkah terakhir —
    catatan progres G2-F) · `tenggat` (tenggat tersimpan di langkah terakhir — dipasang saat dikirim, G2-F) · `dokumen`
    (`expected_date`/`due_date` SPK) · `perkiraan_lead_time` (langkah berjalan: janji kirim > tenggat > hari kirim + lead
    time-nya; langkah berikutnya belum dikirim: `today` + lead time-nya; lalu + Σ lead time langkah sesudahnya) · ""
    (tidak ada data: satu langkah tanpa lead time → tanpa ETA, karena jumlah sebagian akan terlalu cepat)."""
    import datetime as _dt
    from services.book_date import tanggal_buku

    def _tgl(v: Any) -> str:
        try:
            return tanggal_buku(v) if v else ""
        except ValueError:
            return ""
    steps = sorted(order.get("steps") or [], key=lambda s: int(s.get("seq") or 0))
    if not steps:
        return "", ""
    for k, dasar in (("promised_date", "janji_mitra"), ("due_date", "tenggat")):
        if _tgl(steps[-1].get(k)):
            return _tgl(steps[-1][k]), dasar
    for k in ("expected_date", "due_date"):
        if order.get(k):
            return str(order[k])[:10], "dokumen"
    sisa = [s for s in steps if s.get("status") not in ("received", "cancelled")]
    if not sisa:
        return "", ""
    base, lanjut = today, sisa
    cur = sisa[0]
    if cur.get("status") == "issued":
        # G2-F — langkah di mitra: janji kirim terbaru > tenggat tersimpan (sudah = hari kirim + lead time-nya) > hari
        # kirim + lead time; langkah sesudahnya ditambahkan di bawah.
        patok = _tgl(cur.get("promised_date")) or _tgl(cur.get("due_date"))
        if patok:
            base, lanjut = patok, sisa[1:]
        elif _tgl(cur.get("issued_at")):
            base = _tgl(cur["issued_at"])
    total = 0
    for s in lanjut:
        n = _lead_days(s, contracts, partners)
        if n <= 0:
            return "", ""
        total += n
    basis = "janji_mitra" if lanjut is not sisa and _tgl(cur.get("promised_date")) else "perkiraan_lead_time"
    return (_dt.date.fromisoformat(base) + _dt.timedelta(days=total)).isoformat(), basis


async def _flush_unabsorbed_service(order: Dict[str, Any], label: str) -> None:
    """SPK habis tetapi jasa "jasa murni" belum menempel ke kain → keluarkan dari WIP.

    Biaya screen SEHARUSNYA diserap langkah kain berikutnya (masuk HPP kain cetak).
    Kalau SPK-nya hanya berisi Screen — kasus yang sah, mis. membuat kasa untuk order
    bulan depan — tidak ada kain yang bisa menyerapnya. Membiarkannya di WIP 1-1350
    berarti saldo persediaan-dalam-proses membesar tanpa barang, dan
    `verify_data_integrity` akan melaporkan drift yang tak punya pemilik.
    """
    pending = round(float(order.get("service_absorption_pending") or 0), 2)
    if pending <= 0 or order.get("status") != COMPLETED:
        return
    await gl.post_subcon_service_unabsorbed(
        mko_id=order["id"], entity_id=order["entity_id"], amount=pending, label=label)
    order["service_absorption_pending"] = 0.0
    order.setdefault("costing", {})["service_unabsorbed"] = pending
    _tl(order, "service_unabsorbed",
        f"Jasa {rupiah(pending)} tidak menempel ke kain mana pun di SPK ini "
        "(tidak ada langkah kain sesudahnya) → diakui sebagai Beban Jasa Makloon "
        "Tak Terserap (5-1200), keluar dari WIP.")


# ─── PK-38 (IA-08) — nilai tagihan jasa diisi bagian Pembelian ───────────────
PESAN_NILAI_JASA_GUDANG = ("Nilai tagihan jasa diisi bagian Pembelian. Kosongkan Ongkos Jasa, PPN, dan No. Faktur "
                           "Mitra, lalu simpan lagi; tarif dihitung dari kontrak.")
PESAN_TARIF_KONTRAK_NOL = ("Tarif jasa langkah ini belum ada di kontrak. Minta bagian Pembelian mengisi tarifnya, lalu "
                           "catat lagi.")


def _nilai_jasa_dari_kontrak(data: Dict[str, Any], step: Dict[str, Any]) -> Dict[str, Any]:
    """Pelaku tanpa izin `vendor_bill.create` tidak menentukan nilai tagihan jasa: ongkos/PPN/no. faktur terisi, atau
    biaya lain yang berbeda dari biaya lain langkah → 403. Selain itu tarif dihitung dari kontrak/basis langkah dan
    biaya lain diambil dari order (biaya lain 0/kosong = "tidak diisi")."""
    step_aux = round(float(step.get("aux_cost") or 0), 2)
    aux_in = round(parse_decimal(data.get("aux_cost") or 0, 2), 2)
    if (parse_decimal(data.get("tariff") or 0, 2) > 0 or parse_decimal(data.get("ppn") or 0, 2) > 0
            or str(data.get("supplier_invoice_no") or "").strip() or (aux_in > 0 and aux_in != step_aux)):
        raise HTTPException(status_code=403, detail=PESAN_NILAI_JASA_GUDANG)
    return {**data, "tariff": 0, "ppn": 0, "supplier_invoice_no": "", "aux_cost": step_aux}


async def lanjutkan_catat_jasa(doc: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """G7-T (KB-06) — teruskan catat jasa yang prosesnya mati; tagihan yang sudah lahir dipakai lagi."""
    n = doc[_saga.LOCK]["niat"]
    return await record_service_step(doc["id"], n["seq"], n["data"], can_set_service_value=bool(n.get("nilai_jasa")),
                                     actor_name=n.get("pelaku") or actor.get("name") or "system", _lanjut=True)


async def record_service_step(mko_id: str, seq: int, data: Dict[str, Any], *,
                              actor_name: str = "system", can_set_service_value: bool = True,
                              _lanjut: bool = False) -> Dict[str, Any]:
    """FASE T — selesaikan langkah **jasa murni** (mis. pembuatan kasa/screen).

    Tidak ada bahan yang keluar gudang dan tidak ada roll yang lahir; yang terjadi
    hanyalah **tagihan jasa** + jurnalnya. Karena itu langkah ini tidak lewat
    `issue_step`/`receive_step`: memakainya akan memaksa kain bergerak dan menuntut
    LOT roll output yang tidak pernah ada.

    Qty langkah tetap dicatat (`actual_output_qty = input_qty`) supaya rantai
    "output langkah N = input langkah N+1" tidak terputus — kainnya memang tidak
    berubah sedikit pun.
    """
    order = await _get_order(mko_id)
    _isian = {"seq": int(seq), "data": copy.deepcopy(data), "pelaku": actor_name, "nilai_jasa": can_set_service_value}
    tl_awal = len(order.get("timeline") or [])   # G4 MT I-1 — potret dibaca SEBELUM klaim
    if order.get("status") == CANCELLED:
        raise HTTPException(status_code=409, detail="Order sudah dibatalkan")
    step = _find_step(order, seq)
    flow = str(step.get("material_flow") or FLOW_MOVES)
    if flow != FLOW_SERVICE:
        raise HTTPException(
            status_code=409,
            detail=f"Langkah {seq} ({step.get('stage_label') or step.get('process_type')}) "
                   "memindahkan kain ke mitra — selesaikan dengan Issue lalu Terima "
                   "Hasil, bukan Catat Jasa.")
    if step.get("status") != "pending":
        raise HTTPException(status_code=409,
                            detail=f"Langkah {seq} sudah dicatat/diterima sebelumnya")
    if not _lanjut:
        await mpj.tahan_langkah(order, seq, "Jasanya bisa dicatat")   # G1-H
    if seq > 1:
        prev = _find_step(order, seq - 1)
        if prev.get("status") != "received":
            raise HTTPException(status_code=409,
                                detail=f"Langkah {seq - 1} harus diselesaikan dulu")

    if not can_set_service_value:   # PK-38 (IA-08) — sebelum tarif dihitung & tagihan lahir
        data = _nilai_jasa_dari_kontrak(data, step)
    await _periksa_nomor_mitra(order, step, {**data, "supplier_dn": ""})   # PP-15 (PG-1033)

    entity_id = order["entity_id"]
    # PK-37 (K-03) — PERIKSA periode buku hari ini sebelum tagihan jasa & jurnalnya dicatat.
    from services.book_date import periksa_periode_dokumen_409
    await periksa_periode_dokumen_409(entity_id, None, jenis="dokumen makloon")
    label = f"{order.get('mko_number')} step{seq}"
    input_qty = round(float(step.get("input_qty") or 0), 3)

    # ── Tarif: manual menang; kalau tidak, dihitung dari kontrak/basis langkah ──
    tariff_trace: Dict[str, Any] = {}
    manual_tariff = data.get("tariff") is not None and parse_decimal(data.get("tariff"), 2) > 0
    borongan_later = bool(step.get("borongan_billed_at_seq")) and int(step["borongan_billed_at_seq"]) != int(seq)
    if borongan_later and not manual_tariff:   # MP-T4b (K-81) — jasa borongan ditagih di langkah terakhirnya
        tariff = 0.0
        tariff_trace = {"source": "borongan", "amount": 0.0, "basis": "lot",
                        "explain": [step.get("tariff_note") or
                                    f"Borongan: ditagih sekali di langkah {step['borongan_billed_at_seq']}."]}
    elif manual_tariff:
        tariff = round(parse_decimal(data.get("tariff"), 2), 2)
        tariff_trace = {"source": "manual_input", "amount": tariff,
                        "basis": step.get("tariff_basis", "lumpsum"),
                        "explain": [f"Biaya jasa diisi manual: {rupiah(tariff)}"]}
    else:
        contract = await cs.get_contract(step.get("contract_id")) if step.get("contract_id") else None
        override: Dict[str, Any] = {}
        if not contract:
            override = {"tariff_basis": step.get("tariff_basis") or "lumpsum",
                        "tariff_rate": step.get("tariff_rate") or 0}
        t_prod = await db.products.find_one({"id": step.get("input_product_id")}, {"_id": 0}) or {}
        try:
            tariff_trace = await cs.compute_tariff(
                product=t_prod, qty_base=input_qty, contract=contract, override=override,
                roll_count=int(data.get("roll_count") or step.get("roll_count") or 0),
                colors=int(data.get("colors") or 0), repeats=int(data.get("repeats") or 0),
                label=f"step{seq}-jasa")
        except (cs.ContractError, uomr.UomRuleError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        tariff = round(parse_decimal(tariff_trace.get("amount"), 2), 2)
    aux = round(float(data.get("aux_cost") if data.get("aux_cost") is not None
                      else step.get("aux_cost", 0)) or 0, 2)
    ppn = round(float(data.get("ppn") or 0), 2)
    net_service = round(tariff + aux, 2)
    if net_service <= 0 and not can_set_service_value:   # PK-38 — pelaku tidak bisa mengisi tarifnya sendiri
        raise HTTPException(status_code=400, detail=PESAN_TARIF_KONTRAK_NOL)
    if net_service <= 0:
        raise HTTPException(
            status_code=400,
            detail="Biaya jasa harus lebih dari 0. Langkah jasa murni tidak mengubah "
                   "kain — kalau biayanya nol, langkah ini tidak punya alasan dicatat "
                   "(hapus langkahnya atau isi tarifnya).")

    from services import makloon_ap_service as _ap      # MP-T4b — mode tagihan jasa (sakelar PT, dipotret di tagihan)
    _mode = await _ap.ap_mode(entity_id)
    kolom_faktur = await _ap.kolom_terima(entity_id, step, mode=_mode, neto=net_service, ppn=ppn,   # PP-12 — isinya diperiksa seperti faktur
                                          nomor="" if _lanjut else data.get("supplier_invoice_no"))
    if _lanjut:
        kolom_faktur.pop("supplier_invoice_no", None)
    service_bill_id = new_id("vb")
    # INV-ATOMIC-01 — klaim order SESUDAH validasi, sebelum tagihan jasa lahir; klik ganda → 409.
    if _lanjut:   # G7-T
        from services import niat as _niat
        _lk = await _niat.ambil_kunci("makloon_orders", order, "makloon_record_service")
    else:
        order.update(await mpj.periksa_ketikan(order, seq, jenis=mpj.ONGKOS, jasa=net_service, actor_name=actor_name))   # G1-H
        _lk = await _saga.claim("makloon_orders", mko_id, "makloon_record_service", actor=actor_name, niat=_isian,
                          precondition={**mpj.TIDAK_MENUNGGU, "steps": {"$elemMatch": {"seq": step["seq"], "status": "pending"}}})
    _lama = await db.vendor_bills.find_one(   # G7-T — tagihan dari proses yang mati di tengah
        {"makloon_order_id": mko_id, "step_seq": seq, "service_only": True, "status": {"$in": ["posted", "awaiting_invoice"]}},
        {"_id": 0, "id": 1, "bill_number": 1}) or {}
    service_bill_id = _lama.get("id") or service_bill_id
    bill_no = _lama.get("bill_number") or await _next_service_bill_no(entity_id)   # KP-T5 — PT order makloon (N1)
    if _mode == _ap.MODE_FAKTUR:
        ppn = 0.0
    if not _lama:
        await _isi_t.lahirkan({**{
            "id": service_bill_id, "bill_number": bill_no, "bill_type": "makloon_service",
            "makloon_id": step.get("makloon_id"), "makloon_order_id": mko_id, "step_seq": seq,
            "po_id": "", "supplier_id": step.get("makloon_id"),
            "supplier_name": step.get("makloon_name") or "Makloon",
            "supplier_invoice_no": data.get("supplier_invoice_no") or "",
            "net_amount": net_service, "ppn_amount": ppn,
            "grand_total": round(net_service + ppn, 2),
            "tariff": tariff, "aux_cost": aux,
            # FASE T — penanda supaya laporan bisa memisahkan jasa TANPA kain.
            "service_only": True, "stage_code": step.get("stage_code") or "",
            "ap_mode": _mode,
            "status": "awaiting_invoice" if _mode == _ap.MODE_FAKTUR else "posted", "entity_id": entity_id,
            "bill_date": now_iso(), "posted_at": now_iso(),
            "created_by": actor_name, "created_at": now_iso(), "updated_at": now_iso(),
        }, **kolom_faktur})
    from services import doc_refs_service as _refs   # PK-18 — jurnal jasa sesudah langkah tersimpan (`_post_step_gl`)
    await _refs.safe_link(("vendor_bill", service_bill_id), ("makloon_order", mko_id),
                          "settles", note=f"jasa langkah {seq} (tanpa kain)")

    variance = mcalc.evaluate_variance(
        expected_qty=step.get("expected_output_qty"), actual_qty=input_qty,
        tolerance_pct=step.get("tolerance_pct") or 0,
        unit=step.get("output_unit") or step.get("input_unit") or "", unit_value=0)
    step.update({
        "status": "received",
        "actual_output_qty": input_qty, "actual_byproduct_qty": 0.0,
        "tariff": tariff, "aux_cost": aux, "service_value": net_service,
        "service_bill_id": service_bill_id, "tariff_actual": tariff_trace,
        "service_invoice_status": "menunggu_faktur" if _mode == _ap.MODE_FAKTUR else "",   # MP-T4b
        # Tidak ada kain yang bergerak → tidak ada nilai bahan & tidak ada HPP output.
        "material_value": 0.0, "output_value": 0.0, "output_unit_cost": 0.0,
        "byproduct_value": 0.0, "lots": [],
        "received_at": now_iso(), "service_recorded_at": now_iso(),
        "supplier_invoice_no": data.get("supplier_invoice_no") or "",
        "service_note": (data.get("note") or "").strip(),
        "variance": variance, "claim": mclaim.blank_claim(), "gl_status": "pending",
    })
    order["service_absorption_pending"] = round(
        float(order.get("service_absorption_pending") or 0) + net_service, 2)
    _tl(order, "service_recorded",
        f"Langkah {seq} ({step.get('stage_label') or step.get('process_type')}): jasa "
        f"{rupiah(net_service)} dicatat ke {step.get('makloon_name') or 'mitra'} "
        f"({bill_no}) — kain TIDAK bergerak, qty tetap {input_qty:g} "
        f"{step.get('input_unit') or ''}.")

    await _reestimate_next(order, seq, input_qty)
    _recompute_status_and_costing(order)
    order["claim_summary"] = mclaim.summarize(order)
    await _flush_unabsorbed_service(order, label)
    order["updated_at"] = now_iso()
    order.pop("saga_lock", None)
    await _release_leftover_reservation(order, actor_name)   # G7-T — sebelum kuncinya dilepas (tulisan akhir di bawah)
    await pintu_status.tulis("makloon_orders", {"id": mko_id, **_saga.milik(_lk)}, _tulisan_akhir_saga(order, tl_awal),
                             aktor=actor_name)   # G4 MT I-1 — terarah
    await _saga.release("makloon_orders", mko_id)   # tulisan akhir sudah mencabut kunci; jaga-jaga
    await _post_step_gl(order, step)
    return safe_doc(order)


# ─── Receive ─────────────────────────────────────────────────────────────────

async def _periksa_nomor_mitra(order: Dict[str, Any], step: Dict[str, Any], data: Dict[str, Any]) -> None:
    """PP-15 (PG-877, 1033) — nomor surat jalan mitra yang sudah dicatat ditanyakan, nomor faktur yang sudah dipakai ditolak; keduanya sebelum apa pun
    berubah. Yang datang dari Kedatangan sudah diperiksa di sana."""
    from services import isi_tagihan, mungkin_kembar
    pihak, nama = step.get("makloon_id") or "", step.get("makloon_name") or "Mitra"
    if not data.get("grn_id"):
        await mungkin_kembar.tanya_surat_jalan(order.get("entity_id") or "", pihak, data.get("supplier_dn") or "", nama=nama, kecuali=[f"{order['id']}:{step.get('seq')}"])
    await isi_tagihan.tolak_nomor_ganda(order.get("entity_id") or "", pihak, data.get("supplier_invoice_no") or "", kecuali=step.get("service_bill_id") or "",
                                        saran="Bila satu faktur menagih beberapa pekerjaan, tambahkan -1, -2 di belakang nomornya.")


async def receive_step(mko_id: str, seq: int, data: Dict[str, Any], *,
                       actor_name: str = "system", can_set_service_value: bool = True,
                       _lanjut: bool = False) -> Dict[str, Any]:
    order = await _get_order(mko_id)
    if order.get("status") == CANCELLED:
        raise HTTPException(status_code=409, detail="Order sudah dibatalkan — catat retur bahan, bukan penerimaan hasil")
    # G7-T (KB-06) — penerimaan langkah ini yang terputus diteruskan dengan isiannya sendiri (bahannya mungkin sudah habis).
    _isian = {"seq": int(seq), "data": copy.deepcopy(data), "pelaku": actor_name, "nilai_jasa": can_set_service_value}
    _k = order.get("saga_lock") or {}
    if not _lanjut and _k.get("action") == "makloon_receive_step" and _saga.terhenti(_k) \
            and (_k.get("niat") or {}).get("seq") == int(seq):
        # PP-12 — PPN atau nomor faktur yang salah ketik dibetulkan di sini; dulu pengulangannya memakai isian lama dan tertolak terus.
        return await lanjutkan_terima_hasil(order, {"name": actor_name}, betul=data)
    step = _find_step(order, seq)
    if step.get("status") != "issued":
        raise HTTPException(status_code=409, detail=f"Step {seq} belum di-issue / sudah diterima")
    # FASE T — langkah jasa murni tidak pernah berstatus `issued`, tetapi pesan di atas
    # ("belum di-issue") akan menyesatkan. Beri kalimat yang menuntun ke aksi benar.
    if str(step.get("material_flow") or FLOW_MOVES) == FLOW_SERVICE:
        raise HTTPException(
            status_code=409,
            detail=f"Langkah {seq} ({step.get('stage_label') or step.get('process_type')}) "
                   "adalah JASA MURNI — tidak ada kain yang diterima. Selesaikan dengan "
                   "aksi \"Catat Jasa\".")
    if not _lanjut:
        await mpj.tahan_langkah(order, seq, "Hasilnya bisa diterima")   # G1-H
    # Tinjauan akhir G6 I-2 — kiriman per kiriman yang gagal di tengah dituntaskan dulu (GRN-nya ditutup ulang);
    # penerimaan akhir/tutup langkah tidak boleh mengabaikannya (bahan sudah terpotong tanpa jurnal & roll).
    from services.makloon_kiriman_service import tolak_bila_kiriman_tertunda
    await tolak_bila_kiriman_tertunda(step)
    if not can_set_service_value:   # PK-38 (IA-08) — sebelum klaim & konsumsi roll input
        data = _nilai_jasa_dari_kontrak(data, step)
    if not _lanjut:   # PP-15 — sebelum bahan di mitra berkurang
        await _periksa_nomor_mitra(order, step, data)
    # PK-37 (K-03) — PERIKSA periode buku hari ini sebelum roll hasil lahir (jurnal WIP → persediaan).
    from services.book_date import periksa_periode_dokumen_409
    await periksa_periode_dokumen_409(order.get("entity_id") or "", None, jenis="dokumen makloon")
    out_pid = step.get("output_product_id")
    if not out_pid:
        raise HTTPException(status_code=400, detail="Produk output step belum ditentukan")

    actual_out = round(float(data.get("actual_output_qty") or 0), 2)
    actual_by = round(float(data.get("actual_byproduct_qty") or 0), 2)
    out_prod = await db.products.find_one({"id": out_pid}, {"_id": 0}) or {}

    # FASE D (PS-08/D-04/D-07) — mitra melaporkan dalam satuannya sendiri (mis. kg untuk
    # kain rajut, bale/roll untuk gulungan): konversi ke satuan dasar + simpan jejak.
    receive_trail = None
    if data.get("output_uom") and parse_decimal(data.get("output_doc_qty")) > 0:
        try:
            receive_trail = await uomr.convert_with_trail(
                out_prod, data["output_doc_qty"], data["output_uom"],
                out_prod.get("base_unit") or "", context=f"makloon_receive:{mko_id}:{seq}")
        except uomr.UomRuleError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        actual_out = round(float(receive_trail["base_qty"]), 2)

    rolls_in = data.get("rolls") or []
    # Terima bertahap — kiriman SEBAGIAN sebelumnya (GRN "terima sebagian") digabung ke penerimaan
    # akhir ini: satu kali konsumsi WIP & satu tagihan jasa, roll semua kiriman lahir bersama.
    pend = [x for x in step.get("partial_receipts") or [] if not x.get("posted")]
    final_wh = data.get("output_warehouse_id") or step.get("from_warehouse_id") or order.get("target_warehouse_id") or order.get("from_warehouse_id")
    if pend:
        # W2-003 — roll kiriman sebagian lahir di gudang KEDATANGAN-nya, bukan gudang kiriman akhir.
        # Entry lama tanpa gudang → diresolusi dari GRN asal; tak terlacak → tolak (jangan tebak).
        _pend_rolls = []
        for x in pend:
            wh = x.get("warehouse_id")
            if not wh and x.get("grn_id"):
                wh = ((await db.goods_receipts.find_one({"id": x["grn_id"]}, {"_id": 0, "warehouse_id": 1})) or {}).get("warehouse_id")
            if not wh:
                raise HTTPException(status_code=409, detail=f"Gudang kedatangan kiriman sebagian {x.get('grn_number') or ''} tidak terlacak — lengkapi sebelum diposting.")
            _pend_rolls += [{**r, "warehouse_id": wh} for r in x.get("rolls") or []]
        rolls_in = _pend_rolls + list(rolls_in)
        actual_out = round(actual_out + sum(float(x.get("out_qty") or 0) for x in pend), 2)
        actual_by = round(actual_by + sum(float(x.get("by_qty") or 0) for x in pend), 2)
        if not data.get("byproduct_lot"):
            data = {**data, "byproduct_lot": next((x.get("byproduct_lot") for x in pend if x.get("byproduct_lot")), "")}
    # G6-B (O9-4) — kiriman sebagian yang SUDAH jadi stok & tagihan per kiriman: bahan, jasa, dan nilai kain-nya sudah
    # dijurnal; penerimaan akhir hanya menyelesaikan SISA (bahan sisa di mitra, jasa kumulatif − jasa kiriman), langkah
    # menyimpan TOTAL. Sisa bahan (barang sisa) yang ikut kiriman per kiriman diposting di sini.
    kir = [x for x in step.get("partial_receipts") or [] if x.get("mode") == "per_kiriman" and x.get("posted")]
    kir_q = round(sum(float(x.get("out_qty") or 0) for x in kir), 2)
    kir_nilai = round(sum(float(x.get("value") or 0) for x in kir), 2)
    kir_jasa = round(sum(float(x.get("service_value") or 0) for x in kir), 2)
    if kir:
        actual_by = round(actual_by + sum(float(x.get("by_qty") or 0) for x in kir), 2)
        if not data.get("byproduct_lot"):
            data = {**data, "byproduct_lot": next((x.get("byproduct_lot") for x in kir if x.get("byproduct_lot")), "")}
    # G6-B R1 (T5) — TUTUP LANGKAH: seluruh hasil sudah datang per kiriman → penerimaan akhir tanpa hasil tambahan
    # (qty 0, tanpa roll) menyelesaikan langkah: selisih hasil dinilai, sisa bahan di mitra & jasa yang ditunda (basis
    # lot/borongan) menjadi NILAI PENUTUP yang dibagi ke roll kiriman (O9-2 b: yang masih ada naik nilainya; bagian yang
    # sudah keluar ke HPP lewat pemetaan HPP yang ada — putusan lead R2 (a)(ii), bukan akun selisih jasa, jadi tidak ada
    # pemetaan wajib tambahan untuk menutup langkah).
    # R2 — hanya lewat pintu tersendiri `tutup_langkah_kiriman` (penanda `tutup_kiriman`); penerimaan barang biasa
    # qty 0 tanpa roll tetap ditolak seperti dulu.
    tutup = bool(kir) and actual_out <= 0 and not rolls_in and bool(data.get("tutup_kiriman"))
    if actual_out <= 0 and not tutup:
        raise HTTPException(status_code=400, detail="Qty output aktual harus > 0")
    # LOT manual WAJIB (keputusan user §13.3). Bila rolls kosong → tolak.
    if not rolls_in and not tutup:
        raise HTTPException(status_code=400, detail="Minimal 1 roll output dengan LOT manual wajib diisi")
    kir_lots = [lt for x in kir for lt in x.get("lots") or []]
    sum_rolls = round(sum(float(r.get("length") or 0) for r in rolls_in), 2)
    if abs(sum_rolls - actual_out) > 0.5:
        raise HTTPException(status_code=400,
                            detail=f"Total panjang roll ({sum_rolls}) ≠ qty output ({actual_out})")
    for r in rolls_in:
        if not (r.get("lot") or "").strip():
            raise HTTPException(status_code=400, detail="Setiap roll output wajib punya nomor LOT (manual)")
    await periksa_grade_hasil(rolls_in)
    if not _lanjut and not data.get("grn_id") and not data.get("forwarded_to_seq") and data.get("rolls"):
        # ATURAN-GUDANG — sebelum bahan di mitra berkurang. Lewat Kedatangan sudah dinilai saat mulai dihitung; kain yang diteruskan ke mitra lain tidak
        # singgah di gudang.
        await _pr.tolak_bila_melanggar(final_wh, [{"product_id": out_pid, "owner_entity_id": order.get("entity_id")}], singgah=_pr.DATANG, mutu=False,
                                       saran="Pilih gudang lain di isian terima hasil.")

    entity_id = order["entity_id"]
    out_wh = final_wh
    # W2-002 — gudang hasil efektif (sesudah fallback) & gudang kiriman sebagian divalidasi SEBELUM efek apa pun.
    from services import warehouse_scope_service as _whscope
    for _wh in sorted({out_wh, *[r.get("warehouse_id") for r in rolls_in if r.get("warehouse_id")]} - {None, ""}) or [out_wh]:
        await _whscope.assert_usable(_wh, entity_id, action="menerima hasil makloon di sini", field_label="Gudang hasil")
    # Penjaga satuan (400 SEBELUM klaim) — dulu jatuh diam-diam ke "meter" (roll yard bisa dikonversi sebagai meter).
    out_unit, by_unit = await mqc.receipt_units(step, out_prod, actual_by)
    # Langkah TERAKHIR = barang masuk gudang seperti barang PO (karantina QC + journey); langkah tengah tidak berubah.
    rq = await mqc.receipt_policy(order, step, entity_id)
    label = f"{order.get('mko_number')} step{seq}"

    # 1) Konsumsi roll subcon (retire input) → nilai material terkonsumsi
    # CX-13 — klaim MENGIKAT step yang dibaca (masih issued) dan snapshot hasil klaim menjadi dasar
    # perhitungan; request basi → 409. Progres durable per step (`receive_progress`) → retry melanjutkan.
    n_pend = len(pend)
    # G6-B R1 (T5) — klaim BERVERSI: kiriman per kiriman yang dibaca di atas (`kir`) = yang ada saat dikunci
    # (`kiriman_n`); kiriman lain yang selesai di sela baca dan klaim → 409 tanpa tulisan (ulang memakai angka baru).
    # I-2 — prasyarat juga: tidak ada kiriman setengah jalan di langkah ini (muncul di sela baca dan klaim → 409).
    if _lanjut:
        from services import niat as _niat
        order = await _niat.ambil_kunci("makloon_orders", order, "makloon_receive_step")
    else:
        # G1-H — ongkos yang akan ditagih dinilai sebelum kain diterima: yang diketik, atau hitungan tarifnya dari hasil nyata.
        lain = parse_decimal(data.get("aux_cost") if data.get("aux_cost") is not None else step.get("aux_cost"), 2)
        ketik = parse_decimal(data.get("tariff"), 2)
        jasa = float((ketik or max(parse_decimal(step.get("tariff"), 2) - parse_decimal(kir_jasa, 2), 0)) + lain) + kir_jasa
        di_mitra = [float(r.get("length_remaining") or 0) async for r in db.inventory_rolls.find(   # PP-12 — bahan yang benar-benar akan dihitung
            {"bucket_ref.id": step.get("issue_ref"), "status": "subcon"}, {"_id": 0, "length_remaining": 1})]
        bahan = round(sum(di_mitra) + sum(float(x.get("consumed_qty") or 0) for x in kir), 4) or float(step.get("input_qty") or 0)
        ongkos = None if ketik > 0 else await mpj.jasa_kontrak(order, step, hasil=actual_out + kir_q, bahan=bahan, roll=len(rolls_in), lain=lain,
                                                               warna=int(data.get("colors") or 0), ulang=int(data.get("repeats") or 0))
        from services import makloon_ap_service as _ap_isi
        ditagih = float(ketik + lain) if ketik > 0 else (jasa if ongkos is None else ongkos) - kir_jasa
        await _ap_isi.periksa_terima(order, step, data, max(round(ditagih, 2), 0.0))   # PP-12 — PPN dan nomor fakturnya, sebelum bahannya terpakai
        await mpj.periksa_ketikan(order, seq, jenis=mpj.ONGKOS, jasa=jasa, kontrak=ongkos, actor_name=actor_name)
        order = await _saga.claim("makloon_orders", mko_id, "makloon_receive_step", actor=actor_name,
                                  precondition={**mpj.TIDAK_MENUNGGU, "steps": {"$elemMatch": {"seq": step["seq"], "status": "issued",
                                                                         "kiriman_n": step.get("kiriman_n"),
                                                                         "kiriman_progress": {"$exists": False}}}},
                                  niat=_isian)
    token = order["saga_lock"]["token"]
    tl_awal = len(order.get("timeline") or [])   # G4 MT I-1 — baris Riwayat saga didorong, bukan menimpa larik
    step = _find_step(order, seq)
    if len([x for x in step.get("partial_receipts") or [] if not x.get("posted")]) != n_pend:
        await _saga.release("makloon_orders", mko_id, token)
        raise HTTPException(status_code=409, detail="Kiriman sebagian langkah ini berubah bersamaan — muat ulang.")
    prog: Dict[str, Any] = dict(step.get("receive_progress") or {})

    async def _save_prog() -> None:
        await db.makloon_orders.update_one(
            {"id": mko_id, "saga_lock.token": token}, {"$set": {"steps.$[s].receive_progress": prog}},
            array_filters=[{"s.seq": step["seq"]}])

    if prog.get("consumed"):
        consumed = prog["consumed"]
    else:
        # G7-T (KB-06) — rencana pemakaian per roll dipotret SEBELUM roll pertama habis (cara kiriman per kiriman): dulu
        # kemajuan baru disimpan sesudah semuanya habis, jadi ulangannya mengira bahan sudah hilang.
        from services.makloon_kiriman_service import _konsumsi, _rencana_konsumsi
        if prog.get("rencana") is None:
            di_mitra = await db.inventory_rolls.find({"bucket_ref.id": step["issue_ref"], "status": "subcon"},
                                                     {"_id": 0}).to_list(10000)
            prog.update({"op_id": new_id("rcv"), "rencana": _rencana_konsumsi(di_mitra, 1.0), "started_at": now_iso()})
            await _save_prog()
        consumed = await _konsumsi(step["issue_ref"], prog["rencana"], 1.0, prog["op_id"], "")
        if float(consumed.get("consumed_qty") or 0) <= 0 and not kir:   # G6-B — bahan bisa habis di kiriman sebagian
            await _saga.release("makloon_orders", mko_id, token)
            raise HTTPException(status_code=409, detail=(
                f"Bahan input langkah {seq} sudah tidak ada di mitra (sudah dikonsumsi) tanpa catatan "
                "penerimaan yang sah — penerimaan ganda ditolak. Muat ulang order."))
        prog["consumed"] = consumed
        await _save_prog()
    material_value = consumed["consumed_value"] or step.get("material_value", 0.0)
    if kir:   # G6-B — sisa bahan di mitra saja (bagian kiriman sudah keluar dari WIP)
        material_value = round(float(consumed.get("consumed_value") or 0), 2)

    # 2) Tagihan jasa makloon — FASE D (D-07): tarif DIHITUNG dari kontrak/basis memakai
    #    qty AKTUAL bila user tidak menimpa manual; jejak perhitungan disimpan.
    tariff_trace: Dict[str, Any] = {}
    manual_tariff = data.get("tariff") is not None and parse_decimal(data.get("tariff"), 2) > 0
    borongan_later = bool(step.get("borongan_billed_at_seq")) and int(step["borongan_billed_at_seq"]) != int(seq)
    if borongan_later and not manual_tariff:   # MP-T4b (K-81) — jasa borongan ditagih di langkah terakhirnya
        tariff = 0.0
        tariff_trace = {"source": "borongan", "amount": 0.0, "basis": "lot",
                        "explain": [step.get("tariff_note") or
                                    f"Borongan: ditagih sekali di langkah {step['borongan_billed_at_seq']}."]}
    elif manual_tariff:
        tariff = round(parse_decimal(data.get("tariff"), 2), 2)
        tariff_trace = {"source": "manual_input", "amount": tariff,
                        "basis": step.get("tariff_basis", "lumpsum"),
                        "explain": [f"Ongkos jasa diisi manual saat penerimaan: {rupiah(tariff)}"]}
    else:
        contract = await cs.get_contract(step.get("contract_id")) if step.get("contract_id") else None
        override: Dict[str, Any] = {}
        if not contract:
            override = {"tariff_basis": step.get("tariff_basis") or "lumpsum",
                        "tariff_rate": step.get("tariff_rate") or 0}
        qty_source = (contract or {}).get("tariff_qty_source", "output")
        if qty_source == "input":
            t_prod = await db.products.find_one({"id": step.get("input_product_id")}, {"_id": 0}) or {}
            t_qty = consumed.get("consumed_qty") or step.get("input_qty") or 0
            if kir:   # G6-B — tarif kumulatif atas seluruh bahan yang dipakai
                t_qty = round(float(consumed.get("consumed_qty") or 0)
                              + sum(float(x.get("consumed_qty") or 0) for x in kir), 4)
        else:
            t_prod, t_qty = out_prod, round(actual_out + kir_q, 2)
        try:
            # G6-B R1 — dengan kiriman per kiriman, tarif basis per roll memakai jumlah roll KUMULATIF langkah.
            from services.makloon_kiriman_service import jumlah_roll as _jml_roll
            tariff_trace = await cs.compute_tariff(
                product=t_prod, qty_base=t_qty, contract=contract, override=override,
                roll_count=len(rolls_in) + sum(_jml_roll(x) for x in kir), colors=int(data.get("colors") or 0),
                repeats=int(data.get("repeats") or 0), label=f"step{seq}-aktual")
        except (cs.ContractError, uomr.UomRuleError) as exc:
            # roll input SUDAH dikonsumsi (tercatat di receive_progress) → kunci dibiarkan + alasan tercatat
            await _saga.mark_failed("makloon_orders", mko_id, str(exc))
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        tariff = round(parse_decimal(tariff_trace.get("amount"), 2), 2)
        if kir:   # G6-B — jasa kiriman terakhir = tarif kumulatif − jasa kiriman per kiriman
            total_tarif = tariff
            tariff = max(round(total_tarif - kir_jasa, 2), 0.0)
            tariff_trace = {**tariff_trace, "amount": tariff, "explain": list(tariff_trace.get("explain") or []) + [
                f"Kumulatif {rupiah(total_tarif)} − jasa kiriman sebelumnya {rupiah(kir_jasa)} = {rupiah(tariff)}."]}
    aux = round(float(data.get("aux_cost") if data.get("aux_cost") is not None else step.get("aux_cost", 0)) or 0, 2)
    ppn = round(float(data.get("ppn") or 0), 2)
    net_service = round(tariff + aux, 2)
    service_bill_id = prog.get("bill_id") or ""
    if net_service > 0 and not service_bill_id:
        _old = await db.vendor_bills.find_one(
            {"makloon_order_id": mko_id, "step_seq": seq, "bill_type": "makloon_service",
             "receive_op_id": prog["op_id"]}, {"_id": 0, "id": 1})
        service_bill_id = (_old or {}).get("id", "")
    from services import makloon_ap_service as _ap      # MP-T4b — mode tagihan jasa (sakelar PT, dipotret di tagihan)
    _mode = await _ap.ap_mode(entity_id)
    if _mode == _ap.MODE_FAKTUR:
        ppn = 0.0   # PPN datang bersama faktur mitra saat dicocokkan
    if net_service > 0 and not service_bill_id:
        service_bill_id = new_id("vb")
        try:
            kolom_faktur = await _ap.kolom_terima(entity_id, step, mode=_mode, neto=net_service, ppn=ppn, nomor=data.get("supplier_invoice_no"))
        except HTTPException as exc:   # bahannya sudah terpakai: kunci dibiarkan + sebabnya tercatat, terima diulang dengan PPN yang benar
            await _saga.mark_failed("makloon_orders", mko_id, str(exc.detail))
            raise
        bill_no = await _next_service_bill_no(entity_id)   # KP-T5 — PT order makloon (N1)
        await _isi_t.lahirkan({**{
            "receive_op_id": prog["op_id"],
            "id": service_bill_id, "bill_number": bill_no, "bill_type": "makloon_service",
            "makloon_id": step.get("makloon_id"), "makloon_order_id": mko_id, "step_seq": seq,
            "po_id": "", "supplier_id": step.get("makloon_id"),
            "supplier_name": step.get("makloon_name") or "Makloon",
            "supplier_invoice_no": data.get("supplier_invoice_no") or "",
            "net_amount": net_service, "ppn_amount": ppn, "grand_total": round(net_service + ppn, 2),
            "tariff": tariff, "aux_cost": aux, "ap_mode": _mode,
            "status": "awaiting_invoice" if _mode == _ap.MODE_FAKTUR else "posted", "entity_id": entity_id,
            "bill_date": now_iso(), "posted_at": now_iso(),
            "created_by": actor_name, "created_at": now_iso(), "updated_at": now_iso(),
        }, **kolom_faktur})
        # PK-18 — jurnal jasa diterbitkan sesudah langkah tersimpan (`_post_step_gl`, idempoten per tagihan).
        # FASE G-4 — tagihan jasa makloon menaut ke order makloonnya (dua arah).
        from services import doc_refs_service as _refs
        await _refs.safe_link(("vendor_bill", service_bill_id), ("makloon_order", mko_id),
                              "settles", note=f"jasa langkah {seq}")
    if service_bill_id and prog.get("bill_id") != service_bill_id:
        prog["bill_id"] = service_bill_id
        await _save_prog()

    # 3) WIP total di-clear ke Persediaan (output + barang sisa). Rekonsiliasi tetap utuh:
    #    output_value + sisa_value == wip_total (semua ke 1-1300).
    # FASE T — WIP yang di-clear TERMASUK jasa langkah "jasa murni" sebelumnya
    # (mis. pembuatan kasa) yang belum menempel ke kain. Itulah tempat biaya screen
    # seharusnya mendarat: pada HPP kain cetak yang memakai kasa itu. Kalau tidak
    # diserap di sini, WIP 1-1350 tak pernah nol dan HPP kain cetak terlalu murah.
    absorbed = round(float(order.get("service_absorption_pending") or 0), 2)
    absorbed_from = [int(s.get("seq")) for s in order.get("steps", [])
                     if str(s.get("material_flow") or "") == FLOW_SERVICE
                     and s.get("status") == "received"
                     and not s.get("absorbed_by_seq")] if absorbed > 0 else []
    wip_total = round(material_value + net_service + absorbed, 2)
    consumed_qty = consumed.get("consumed_qty") or step.get("input_qty") or 0
    input_unit_cost = round(material_value / consumed_qty, 4) if consumed_qty else 0.0

    # Barang sisa = SISA BAHAN INPUT (benang/grey) → produk master tersendiri, satuan input,
    #    dinilai pada HPP bahan (WAC). Bila resep tak punya byproduct_product_id → fallback ke
    #    produk output & dinilai 0 (perilaku lama, tetap rekonsiliasi).
    by_pid = step.get("byproduct_product_id") or ""
    sisa_value = 0.0
    batas_sisa = None
    if actual_by > 0 and by_pid:
        # G2-D (4a, audit 05-A4-1; keputusan O9-6) — nilai barang sisa paling banyak `makloon.batas_nilai_sisa_pct` % WIP
        # (bawaan 95 = konstanta 0,95 sebelumnya). Dipotret di kemajuan terima supaya terima ulang memakai angka yang sama
        # walau pengaturan berubah di sela, lalu dicatat di langkah (`byproduct_value_cap_pct`).
        if prog.get("batas_sisa_pct") is None:
            from services.nilai_pengaturan import nilai
            prog["batas_sisa_pct"] = float(await nilai(K_BATAS_NILAI_SISA, entity_id))
            await _save_prog()
        batas_sisa = float(prog["batas_sisa_pct"])
        sisa_value = round(min(actual_by * input_unit_cost, wip_total * (batas_sisa / 100.0)), 2)
    by_unit_cost = round(sisa_value / actual_by, 4) if (actual_by > 0 and sisa_value > 0) else 0.0

    output_value = round(wip_total - sisa_value, 2)
    tutup_kiriman = None
    if tutup:   # nilai penutup → roll kiriman (potret pembagian; biaya roll & jurnal lewat resep langkah)
        from services import makloon_ap_service as _ap_t
        split_t = await _ap_t.bagi_nilai(kir_lots, output_value, naik=True) if output_value > 0.005 else {}
        tutup_kiriman = {"nilai": output_value, "ref": f"{mko_id}:{seq}:tutup", "at": now_iso(),
                         **{k: split_t.get(k, 0.0) for k in ("rate", "inventory_amount", "wip_amount", "out_amount")},
                         "per_roll": split_t.get("per_roll") or []}
    # W2-001 — basis costing kanonik = panjang roll TERUKUR (yang benar-benar lahir), bukan qty deklarasi;
    # Σ nilai roll = nilai kapitalisasi (residual pembulatan ditaruh di roll terakhir).
    # BSK (spec §7.1) — pengaturan "roll BS dinilai nol" dipotret sekali di kemajuan; aktif + ada roll non-BS → nilai
    # hanya ke roll non-BS (basis = panjangnya), roll BS lahir 0. Tanpa roll BS-nol = rumus lama (`bagi_nilai_hasil`).
    from services import bs_nilai as _bsn
    if await _bsn.potret_nilai_nol(prog, entity_id, sudah_ada_roll=bool(prog.get("lots"))):
        await _save_prog()
    _bagi = _bsn.bagi_nilai_hasil(rolls_in, output_value, nol_bs=bool(prog["bs_nilai_nol"]))
    cost_qty = _bagi["basis"] or actual_out
    out_uc = _bagi["unit_cost"] if _bagi["basis"] > 0 else (round(output_value / cost_qty, 4) if cost_qty > 0 else 0.0)

    created_lots: List[Dict[str, Any]] = list(prog.get("lots") or [])
    # FASE C (D-10) — genealogi makloon: lot bahan (input) menjadi INDUK lot output,
    # sehingga silsilah benang → grey → PFD/PFP → finished terbaca di layar Silsilah.
    _input_lot_ids = consumed.get("lot_ids") or []
    _mko_ref = {"type": "makloon_order", "id": mko_id,
                "number": f"{order.get('mko_number')} step{seq}"}
    _last = len(rolls_in) - 1
    # G3 V3-MKO-01 — tiap output punya identitas deterministik (mko+langkah+indeks) dan progres
    # disimpan PER roll; retry melanjutkan indeks yang belum ada, bukan membuat ulang semuanya.
    _done_ids = {x.get("roll_id") for x in created_lots}
    for _i, r in enumerate(rolls_in):
        _rid = f"roll_mko_{mko_id}_{seq}_{_i}"
        if _rid in _done_ids or (prog.get("lots") and not prog.get("lots_partial")):
            continue
        _len = round(float(r["length"]), 2)
        _uc = _bagi["unit_costs"][_i]   # BSK — sisa pembulatan di roll penanggung terakhir; roll BS-nol = 0.0
        roll = await create_inbound_roll(
            out_pid, r.get("warehouse_id") or out_wh, entity_id, _len,
            lot=str(r["lot"]).strip(), unit=out_unit,
            grade=r.get("grade") or "A", acquired_via="subcon_receipt", ref_id=mko_id,
            unit_cost=_uc, created_by=actor_name,
            lot_source="makloon", lot_source_ref=_mko_ref,
            parent_lot_ids=_input_lot_ids,
            dye_lot=(r.get("dye_lot") or "").strip(), roll_id=_rid,
            status=rq["roll_status"], lot_status=rq["lot_status"],
            grade_paksa=bool(r.get("grade")))   # BSK R14, PP-17 (PG-1023) — grade yang dihitung petugas, apa pun gradenya
        if _bagi["bs_nol"][_i]:   # BSK — lahir bernilai 0 dengan sengaja (spec §6.2)
            await _bsn.tandai_nol_makloon(roll["id"], mko_id, seq)
        await mqc.mark_roll(roll, rq, mko_id, seq)
        wkg = round(float(r.get("weight_kg") or 0), 3)
        if wkg > 0:
            await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": {
                "weight_kg": wkg, "weight_unit": "kg", "secondary_measures": {"kg": wkg}}})
        created_lots.append({"roll_id": roll["id"], "lot": roll["lot"],
                             "lot_id": roll.get("lot_id", ""),
                             "length": roll["length_remaining"], "unit": roll["unit"],
                             **({"weight_kg": wkg} if wkg > 0 else {})})
        prog["lots"], prog["lots_partial"] = created_lots, _i < _last
        await _save_prog()
    if created_lots and prog.get("lots_partial"):
        prog["lots_partial"] = False
        await _save_prog()

    # Barang sisa → roll available (is_remnant). Satuan roll = base_unit produk sisa (kg/yard).
    byproduct_lot = ""
    if actual_by > 0:
        byproduct_lot = (data.get("byproduct_lot") or f"SISA-{order.get('mko_number')}-{seq}").strip()
    by_roll_id = f"roll_mko_{mko_id}_{seq}_by" if actual_by > 0 else ""   # deterministik: retry = roll sama
    if actual_by > 0 and not prog.get("byproduct_done"):
        target_by_pid = by_pid or out_pid
        by_roll = await create_inbound_roll(
            target_by_pid, out_wh, entity_id, actual_by,
            lot=byproduct_lot, unit=by_unit,
            acquired_via="subcon_receipt_byproduct", ref_id=mko_id,
            unit_cost=by_unit_cost, is_remnant=True, created_by=actor_name,
            lot_source="makloon", lot_source_ref=_mko_ref,
            parent_lot_ids=_input_lot_ids, roll_id=by_roll_id,
            status=rq["roll_status"], lot_status=rq["lot_status"])
        await mqc.mark_roll(by_roll, rq, mko_id, seq)
        prog["byproduct_done"] = True
        await _save_prog()
    # Langkah terakhir — tugas QC (karantina) per produk × gudang; idempoten, disimpan di progres saga.
    final_roll_ids = [x["roll_id"] for x in created_lots] + ([by_roll_id] if by_roll_id else [])
    # G6-B R2 (M3) — tutup langkah tanpa roll tambahan: tidak ada barang baru untuk QC (QC kiriman sudah di entri
    # kirimannya) → jangan membuka keadaan QC kosong di langkah.
    if rq["final"] and final_roll_ids and not prog.get("receipt_qc"):
        prog["receipt_qc"] = await mqc.open_receipt_tasks(order, step, rq, final_roll_ids, data, actor_name)
        await _save_prog()
    if final_roll_ids and prog.get("receipt_qc"):   # G7-T — selagi kuncinya dipegang: yang mati di sini ikut diteruskan
        prog["receipt_qc"] = await mqc.pastikan_inspeksi(prog["receipt_qc"], actor_name)

    # 4) GL terima: Dr Persediaan (output+sisa = wip_total) / Cr WIP (clear penuh). PK-18 — diterbitkan sesudah tulisan
    #    akhir lewat `_post_step_gl` dari nilai tersimpan di langkah (output_value + byproduct_value = wip_total).

    if pend:
        # Riwayat penyerapan: kiriman sebagian mana saja yang ikut terposting di penerimaan akhir ini.
        final_ref = data.get("grn_number") or "layar Terima Hasil"
        step["partial_receipts"] = [{**x, "posted": True, "posted_at": now_iso(),
                                     "absorbed_by_grn_id": data.get("grn_id") or "",
                                     "absorbed_by": final_ref} if not x.get("posted") else x
                                    for x in step.get("partial_receipts") or []]
        final_qty = round(actual_out - sum(float(x.get("out_qty") or 0) for x in pend), 2)
        step["partial_absorption"] = {
            "at": now_iso(), "by": actor_name, "count": len(pend),
            "grn_numbers": [x.get("grn_number") or "" for x in pend],
            "partial_qty": round(actual_out - final_qty, 2), "final_qty": final_qty, "total_qty": actual_out,
            "final_grn_id": data.get("grn_id") or "", "final_ref": final_ref,
            "final_dn": (data.get("supplier_dn") or "").strip()}
        _tl(order, "partial_absorbed",
            f"Step {seq}: {len(pend)} kiriman sebagian ({', '.join(x.get('grn_number') or '-' for x in pend)}) "
            f"digabung ke penerimaan akhir {final_ref} — total {actual_out} {step.get('output_unit') or ''}.")
    total_q = round(actual_out + kir_q, 2)
    total_nilai = round(output_value + kir_nilai, 2)
    # BSK — roll BS bernilai 0 langkah ini (kiriman per kiriman + penerimaan ini); panjangnya bukan basis HPP per unit.
    _nol_kir = _bsn.gabung_nol([x.get("bs_nilai_nol") for x in kir])
    _bs_nol = _bsn.gabung_nol([_nol_kir, _bsn.catatan_nol(
        [f"roll_mko_{mko_id}_{seq}_{i}" for i in range(len(rolls_in))], rolls_in, _bagi)])
    _q_hpp = cost_qty + kir_q - _nol_kir["panjang"]
    uc_total = round(total_nilai / _q_hpp, 4) if kir and _q_hpp > 0 else out_uc
    step.update({
        "status": "received", "actual_output_qty": total_q, "actual_byproduct_qty": actual_by,
        # FASE U — DUA SATUAN pada hasil langkah: jumlah roll yang BENAR-BENAR lahir
        # (dihitung dari roll yang dibuat, bukan diketik) di samping ukurannya.
        "qty_rolls_out": (len(created_lots) if created_lots else None),
        "tariff": tariff, "aux_cost": aux, "service_value": round(net_service + kir_jasa, 2),
        "service_bill_id": service_bill_id,
        "service_invoice_status": "menunggu_faktur" if (_mode == _ap.MODE_FAKTUR and service_bill_id) else "",   # MP-T4b
        "tariff_actual": tariff_trace,
        "receive_uom_trail": receive_trail,
        "output_value": total_nilai, "output_unit_cost": uc_total,
        "bs_nilai_nol": _bs_nol,   # BSK — {roll_ids, panjang} roll BS yang lahir bernilai 0 (spec §7.1)
        "byproduct_value": sisa_value, "byproduct_lot": byproduct_lot,
        "byproduct_product_id": by_pid, "byproduct_value_cap_pct": batas_sisa, "received_at": now_iso(),
        "lots": [lt for x in kir for lt in x.get("lots") or []] + created_lots, "output_warehouse_id": out_wh,
        "input_lot_ids": _input_lot_ids,
        "output_lot_ids": sorted({l["lot_id"] for l in created_lots if l.get("lot_id")}),
        "output_lot_id": (created_lots[0].get("lot_id") if created_lots else ""),
        "supplier_invoice_no": data.get("supplier_invoice_no") or "",
        "supplier_dn": (data.get("supplier_dn") or "").strip(),
        # FASE T — jejak penyerapan jasa "jasa murni" ke HPP kain ini.
        "absorbed_service_value": absorbed,
        "absorbed_service_steps": absorbed_from,
        # Langkah terakhir — karantina QC / journey hasil (None = langkah tengah, perilaku lama).
        "receipt_qc": prog.get("receipt_qc") or None,
        "tutup_kiriman": tutup_kiriman,   # G6-B R1 — langkah ditutup tanpa hasil tambahan (None = penerimaan biasa)
        "gl_status": "pending",   # PK-18 — jurnal jasa + terima diterbitkan sesudah tulisan akhir
    })
    if absorbed > 0:
        for s2 in order.get("steps", []):
            if int(s2.get("seq") or 0) in absorbed_from:
                s2["absorbed_by_seq"] = seq
        order["service_absorption_pending"] = 0.0
        _tl(order, "service_absorbed",
            f"Jasa {rupiah(absorbed)} dari langkah {', '.join(str(x) for x in absorbed_from)} "
            f"(jasa murni — tanpa kain) diserap ke HPP hasil langkah {seq}.")

    # FASE D (PS-11 · D-05/D-09) — selisih estimasi vs aktual + klaim otomatis.
    settings = await cs.get_settings()
    variance = mcalc.evaluate_variance(
        expected_qty=step.get("expected_output_qty"), actual_qty=total_q,
        tolerance_pct=step.get("tolerance_pct", settings.get("variance_tolerance_pct")),
        unit=step.get("output_unit") or "", unit_value=uc_total)
    step["variance"] = variance
    step["claim"] = mclaim.build_claim_from_variance(
        variance, auto_open=bool(settings.get("auto_claim", True)))

    _tl(order, "received", f"Step {seq}: terima {actual_out} {step.get('output_unit')} "
        f"{step.get('output_name')} (HPP {rupiah(output_value)})" +
        (f" — bersama {len(kir)} kiriman per kiriman ({kir_q:g}) total {total_q:g} senilai {rupiah(total_nilai)}"
         if kir else "") +
        (f" + sisa {actual_by} {step.get('input_unit') or ''} ({rupiah(sisa_value)})" if actual_by > 0 else ""))
    if variance.get("message"):
        _tl(order, "variance", f"Step {seq}: {variance['message']}")

    # Rantai: set input step berikutnya = output aktual step ini (estimasi ulang berbasis GSM)
    # GRG-BSK-FIX (I1) — roll BS hasil langkah ini tidak ikut ke langkah berikutnya bila pengaturan PT
    # `makloon.bs_lanjut_langkah` mati (bawaan): bahan langkah berikutnya tanpa panjang roll BS, supaya toleransi kirim
    # 3 % tidak memblok kiriman tanpa roll BS.
    from services import makloon_roll_saran as _saran
    _bs_keluar = 0.0 if await _saran.bs_lanjut_langkah(entity_id) else _panjang_bs_langkah(rolls_in, kir)
    await _reestimate_next(order, seq, total_q, bs_keluar=_bs_keluar, unit=step.get("output_unit") or "")

    _recompute_status_and_costing(order)
    order["claim_summary"] = mclaim.summarize(order)
    # FASE T — jaring pengaman: bila SPK selesai tetapi masih ada jasa "jasa murni"
    # yang belum terserap (mis. langkah screen ADA di belakang langkah kain terakhir),
    # keluarkan dari WIP supaya 1-1350 kembali nol.
    await _flush_unabsorbed_service(order, label)
    order["updated_at"] = now_iso()
    order.pop("saga_lock", None)
    step.pop("receive_progress", None)
    step["receive_op_id"] = prog.get("op_id", "")
    await _release_leftover_reservation(order, actor_name)   # G7-T — sebelum kuncinya dilepas (tulisan akhir di bawah)
    if data.get("grn_id"):   # G7-T — tutup kedatangan yang diulang mengenali penerimaannya sendiri
        step["receive_grn_id"] = data["grn_id"]
    # CX-13 — tulisan terarah milik pemegang token (bukan replace_one seluruh dokumen dari snapshot).
    res = await pintu_status.tulis("makloon_orders", {"id": mko_id, "saga_lock.token": token},
                                   _tulisan_akhir_saga(order, tl_awal), aktor=actor_name)
    if res.matched_count != 1:
        raise HTTPException(status_code=409, detail="Kunci penerimaan sudah dilepas proses lain — muat ulang order.")
    if tutup_kiriman and float(tutup_kiriman.get("nilai") or 0) > 0.005 and tutup_kiriman.get("per_roll"):
        # Tinjauan akhir G6 M-3 — EFEK nilai penutup ke biaya roll kiriman segera sesudah tulisan akhir (pola selisih
        # faktur & susut abnormal), tidak menunggu resep jurnal sampai ke situ: jurnal yang lebih dulu gagal tidak lagi
        # menahan biaya roll (roll terjual di sela memakai biaya lama). Idempoten per `ref`; resep memanggilnya lagi.
        from services import makloon_ap_service as _ap_t
        await _ap_t.terapkan_ke_roll(tutup_kiriman["ref"], tutup_kiriman["per_roll"], naik=True, actor=actor_name,
                                     alasan="makloon_tutup_kiriman")
    await _post_step_gl(order, step)
    await _link_staged_receipts(pend, data.get("grn_id") or "", service_bill_id, seq)
    # KODE Task 7 (P-13) — roll hasil langkah terakhir (tanpa QC kedatangan) yang lahir ber-grade non-A pindah ke varian
    # grade-nya SESUDAH tulisan akhir, sebelum tag RFID otomatis (tag & label lahir dengan kode varian yang benar) dan
    # isi ulang backorder (roll BS/B tidak dialokasikan ke pesanan grade A). Mode kait: tidak menggagalkan penerimaan.
    _gv = await mqc.selaraskan_grade_hasil(order, seq, [x["roll_id"] for x in created_lots], rq, actor_name)
    if rq["final"] and final_roll_ids:   # SPK inspeksi otomatis + tag RFID otomatis (best-effort, seperti jalur PO)
        step["receipt_qc"] = await mqc.after_receipt(order, seq, final_roll_ids, actor_name)
    if (step.get("claim") or {}).get("status") == "open":
        await mclaim.notify_claim_opened(order, step)
    # L03 LN-033 — hasil makloon untuk Pesanan Khusus: korelasi MKO→OD (bukan SKU), lanjut pengiriman OD.
    if order.get("special_order_id"):   # karantina → dilanjutkan saat QC meluluskan (qc_service membaca task.special_order_id)
        from services import special_order_phase2 as _p2
        await _p2.sesudah_mko_selesai(order, "Sistem (MKO diterima)", siapkan_kirim=not rq["qc"])
    from services.special_order_perkiraan import segarkan_dokumen
    await segarkan_dokumen(order)   # G6-A
    # Cek UI UAT v3 (S9) — hasil makloon langsung tersedia, tetapi SO backorder yang menunggunya dulu tidak
    # dicadangkan (jalur PO/QC/antar-PT sudah memanggil ini). Gagal mencadangkan tidak membatalkan penerimaan.
    # Hasil dikarantina → backorder dipenuhi saat QC meluluskan (sama dengan PO).
    if created_lots and not rq["qc"]:
        try:
            from services.backorder_service import auto_fulfill_backorders
            await auto_fulfill_backorders(out_pid, entity_id)
            for _pid in sorted({v["product_id"] for v in _gv["pindah"]} - {out_pid}):   # KODE Task 7 — varian tujuan
                await auto_fulfill_backorders(_pid, entity_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("auto_fulfill_backorders setelah terima makloon %s gagal: %s", mko_id, exc)
    await janji_ikut(order)
    out = safe_doc(order)
    if _gv["pindah"] or _gv["peringatan"]:
        out = {**out, "varian_grade": _gv["pindah"], "varian_grade_peringatan": _gv["peringatan"]}
    return out


async def janji_ikut(order: Optional[Dict[str, Any]]) -> None:
    """G5-B — hasil makloon yang akan datang berubah (bahan dikirim, hasil diterima, dibatalkan): janji ke pesanan yang menunggu
    barangnya ikut saat itu juga. Dipanggil sesudah kunci ordernya lepas."""
    from services.alokasi_pesanan import kedatangan_berubah
    o = order or {}
    await kedatangan_berubah(order, *(x for x in (o.get("final_output_product_id"), *(s.get("output_product_id") for s in o.get("steps") or [])) if x))


async def lanjutkan_terima_hasil(doc: Dict[str, Any], actor: Dict[str, Any], betul: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """G7-T (KB-06) — teruskan penerimaan hasil langkah yang prosesnya mati, dengan isian permintaan pertama. `betul` = isian orang yang
    mengulangnya: yang hanya menyangkut tagihannya (`makloon_ap_service.ISIAN_TAGIHAN`) menggantikan yang lama, bila yang lama ditolak dan
    tagihannya belum lahir."""
    from services.makloon_ap_service import ISIAN_TAGIHAN
    n = doc[_saga.LOCK]["niat"]
    if betul and doc[_saga.LOCK].get("failed_at") and not (_find_step(doc, n["seq"]).get("receive_progress") or {}).get("bill_id"):
        baru = {k: betul[k] for k in ISIAN_TAGIHAN if betul.get(k) is not None and betul[k] != n["data"].get(k)}
    else:   # servernya mati, atau tagihannya sudah lahir: isian permintaan pertama
        baru = {}
    if baru:
        n = {**n, "data": {**n["data"], **baru}}
        await db.makloon_orders.update_one({"id": doc["id"], "saga_lock.token": doc[_saga.LOCK].get("token")},
                                           {"$set": {f"saga_lock.niat.data.{k}": v for k, v in baru.items()}})
    return await receive_step(doc["id"], n["seq"], n["data"], actor_name=n.get("pelaku") or actor.get("name") or "system",
                              can_set_service_value=bool(n.get("nilai_jasa")), _lanjut=True)


async def tutup_langkah_kiriman(mko_id: str, seq: int, *, actor_name: str = "system",
                                can_set_service_value: bool = True) -> Dict[str, Any]:
    """G6-B putaran perbaikan 2 (temuan 7 / I-2) — TUTUP LANGKAH sebagai aksi tersendiri, BUKAN penerimaan barang: semua
    hasil langkah sudah datang per kiriman (mode `per_kiriman`, lewat Kedatangan Barang/GRN atau layar lama), jadi tidak
    ada barang yang diterima di sini dan penjaga mode penerimaan (`guard_makloon_receive`) tidak berlaku. Menjalankan blok
    akhir `receive_step` tanpa hasil tambahan (klaim saga berversi `kiriman_n`, selisih hasil/klaim/susut dinilai, jasa
    lot/borongan ditagih, nilai penutup ke roll kiriman lewat jurnal `subcon_tutup_kiriman`). Kiriman yang masih DITAHAN
    ikut diposting sebagai penerimaan akhir (roll-nya)."""
    order = await _get_order(mko_id)
    if order.get("status") == CANCELLED:
        raise HTTPException(status_code=409, detail="Order sudah dibatalkan.")
    step = _find_step(order, seq)
    if step.get("status") != "issued":
        raise HTTPException(status_code=409, detail=f"Langkah {seq} tidak sedang menunggu hasil (sudah selesai/belum dikirim).")
    await mpj.tolak_bila_menunggu(order, "Langkah ini bisa ditutup")   # G1-H
    if not any(x.get("mode") == "per_kiriman" and x.get("posted") for x in step.get("partial_receipts") or []):
        raise HTTPException(status_code=409, detail=(
            f"Langkah {seq} belum punya kiriman yang langsung jadi stok — terima hasilnya seperti biasa."))
    wh = step.get("output_warehouse_id") or order.get("target_warehouse_id") or step.get("from_warehouse_id") \
        or order.get("from_warehouse_id") or ""
    return await receive_step(mko_id, seq, {"step_seq": seq, "actual_output_qty": 0, "rolls": [],
                                            "output_warehouse_id": wh, "tutup_kiriman": True},
                              actor_name=actor_name, can_set_service_value=can_set_service_value)


async def _link_staged_receipts(pend: List[Dict[str, Any]], final_grn: str, bill_id: str, seq: int) -> None:
    """Rantai dokumen: kiriman sebagian ↔ penerimaan akhir, dan tagihan jasa ↔ semua kedatangannya."""
    from services import doc_refs_service as _refs
    grns = [x["grn_id"] for x in pend if x.get("grn_id")] + ([final_grn] if final_grn else [])
    for gid in [x.get("grn_id") for x in pend if x.get("grn_id")]:
        if final_grn:
            await _refs.safe_link(("goods_receipt", gid), ("goods_receipt", final_grn), "references",
                                  note=f"kiriman sebagian langkah {seq} — diposting bersama penerimaan akhir")
    if bill_id:
        for gid in grns:
            await _refs.safe_link(("vendor_bill", bill_id), ("goods_receipt", gid), "parent",
                                  note=f"jasa langkah {seq} atas kedatangan ini")


async def cancel_partial_receipt(mko_id: str, seq: int, grn_id: str, reason: str,
                                 actor: Dict[str, Any]) -> Dict[str, Any]:
    """Batalkan kiriman sebagian yang MASIH DITAHAN (belum ada stok/tagihan) — alasan wajib."""
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise HTTPException(status_code=400, detail="Alasan pembatalan wajib diisi (min. 5 karakter).")
    order = await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order makloon tidak ditemukan")
    step = next((s for s in order.get("steps") or [] if s.get("seq") == seq), None)
    if not step:
        raise HTTPException(status_code=404, detail=f"Langkah #{seq} tidak ditemukan.")
    entry = next((x for x in step.get("partial_receipts") or [] if x.get("grn_id") == grn_id), None)
    if not entry:
        raise HTTPException(status_code=404, detail="Kiriman sebagian tidak ditemukan di langkah ini.")
    if entry.get("mode") == "per_kiriman":   # G6-B (O9-4) — roll, nilai, dan tagihan jasanya sudah lahir
        raise HTTPException(status_code=409, detail=(
            "Kiriman ini sudah menjadi stok dan tagihan jasa (per kiriman) — tidak bisa dibatalkan dari sini. Koreksi "
            "lewat retur ke mitra atau klaim selisih langkah."))
    if entry.get("posted") or step.get("status") != "issued":
        raise HTTPException(status_code=409, detail="Kiriman ini sudah digabung ke penerimaan akhir — tidak bisa dibatalkan.")
    at = now_iso()
    gone = {**entry, "cancelled_at": at, "cancelled_by": actor.get("name", ""),
            "cancelled_by_id": actor.get("id", ""), "cancel_reason": reason}
    tl = {"at": at, "event": "partial_cancelled",
          "note": f"Step {seq}: kiriman sebagian {entry.get('grn_number') or grn_id} ({entry.get('out_qty')}) "
                  f"DIBATALKAN oleh {actor.get('name', '')} — {reason}"}
    res = await db.makloon_orders.update_one(
        {"id": mko_id, "saga_lock": {"$exists": False},
         "steps": {"$elemMatch": {"seq": seq, "status": "issued",
                                  "partial_receipts": {"$elemMatch": {"grn_id": grn_id, "posted": False}}}}},
        {"$pull": {"steps.$.partial_receipts": {"grn_id": grn_id}},
         "$push": {"steps.$.cancelled_partials": gone, "timeline": tl}, "$set": {"updated_at": at}})
    if not res.modified_count:
        raise HTTPException(status_code=409, detail="Langkah sedang diproses / sudah berubah — muat ulang lalu coba lagi.")
    await pintu_status.tulis("goods_receipts",
        {"id": grn_id, "status": "closed"},
        {"$set": {"status": "cancelled", "cancel_reason": reason, "updated_at": at,
                  "mko_partial_cancelled": {"at": at, "by": actor.get("name", ""), "reason": reason,
                                            "mko_id": mko_id, "step_seq": seq}},
         "$inc": {"version": 1}}, aktor=actor, catatan=reason)
    kini = await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0})
    await janji_ikut(kini)
    return safe_doc(kini)


async def _next_service_bill_no(entity_id: str = "") -> str:
    """KP-T5 (KP-35) — tagihan jasa makloon `VBM-#####` dari deret ATOMIK (`next_doc_number`, jenis `vbm`), bukan
    "baca nomor terakhir + 1" (dua pencatatan jasa bersamaan dulu mendapat nomor yang sama). Bawaan = deret bersama
    seluruh grup, bentuk sama; deret pertama disemai dari nomor `VBM-` tertinggi yang ada. `entity_id` = PT order
    makloon (dipakai bila grup menjadikan deret ini per PT di Pengaturan › Dokumen & Notifikasi › Penomoran Dokumen)."""
    from core_utils import next_doc_number
    return await next_doc_number("vendor_bills", "bill_number", "VBM-", width=5, entity_id=entity_id or None,
                                 scheme="shared", kind="vbm")


async def _release_leftover_reservation(order: Dict[str, Any], actor_name: str) -> None:
    """P05 — MKO selesai dengan issue < cadangan: sisa cadangan bahan dikembalikan ke stok bebas."""
    if order.get("status") != COMPLETED:
        return
    from services import material_reservation_service as _mres
    n = await _mres.release(order["id"], "MKO selesai — sisa cadangan bahan dikembalikan ke stok bebas",
                            actor_name)
    if n:
        await db.makloon_orders.update_one(
            {"id": order["id"]},
            {"$push": {"timeline": {"at": now_iso(), "event": "reservation_released",
                                    "note": f"Sisa cadangan bahan dilepas (MKO selesai) oleh {actor_name}"}}})


#: Field SPK makloon yang BUKAN milik saga (kirim `issue_step`, terima `receive_step`, batal `cancel_order`, catat jasa
#: `record_service_step`, retur bahan batal `_return_material_locked`), jadi tidak ikut `$set` salinan memori di tulisan
#: akhirnya:
#: * `refs` milik `doc_refs_service` — tugas QC hasil (`makloon_receipt_qc.open_receipt_tasks`) menautkan dirinya ke SPK
#:   DI TENGAH penerimaan; salinan lama menimpa tautan balik itu (gate INV-REF-02 17 Nov: `grn:wms_mko_…` →
#:   `makloon_order` satu arah);
#: * `progress_attachments` milik lampiran progres G4-D (`makloon_wip_service.tambah_lampiran`) — tinjauan akhir G4
#:   (MT I-1): foto yang masuk sesudah potret saga dibaca hilang diam-diam;
#: * `timeline` hanya DITAMBAH: baris yang ditulis saga di salinannya (`_tl`) didorong `$push $each`; baris pihak lain
#:   tetap (dulu tertimpa larik salinan);
#: * kunci saga — dilepas `$unset` di tulisan yang sama.
_BUKAN_MILIK_SAGA = ("id", "_id", "refs", "progress_attachments", "timeline", _saga.LOCK)


def _receive_final_set(order: Dict[str, Any]) -> Dict[str, Any]:
    """Isi `$set` tulisan akhir saga: semua field salinan pesanan KECUALI `_BUKAN_MILIK_SAGA`."""
    return {k: v for k, v in order.items() if k not in _BUKAN_MILIK_SAGA}


def _tulisan_akhir_saga(order: Dict[str, Any], tl_awal: int) -> Dict[str, Any]:
    """Dokumen pembaruan tulisan akhir saga makloon: `$set` field milik saga, `$push` baris Riwayat yang ditambah saga
    sesudah potretnya dibaca (`tl_awal` = panjang `timeline` potret), `$unset` kunci saga. Larik yang tidak dimiliki
    saga tidak disentuh (`_BUKAN_MILIK_SAGA`)."""
    upd: Dict[str, Any] = {"$set": _receive_final_set(order), "$unset": {_saga.LOCK: ""}}
    baru = list((order.get("timeline") or [])[tl_awal:])
    if baru:
        upd["$push"] = {"timeline": {"$each": baru}}
    return upd


def _recompute_status_and_costing(order: Dict[str, Any]) -> None:
    steps = order.get("steps", [])
    received = [s for s in steps if s.get("status") == "received"]
    # T7 (audit training L4b) — hasil KURANG dari estimasi (klaim selisih masih
    # terbuka/menunggu ACC) TIDAK boleh menutup SPK: statusnya "Sebagian" sampai
    # klaimnya diputus (potong bon / ganti rugi / terima dengan catatan / ditolak).
    unsettled = [int(s.get("seq") or 0) for s in received
                 if (s.get("claim") or {}).get("status") in ("open", "pending_approval")]
    if len(received) == len(steps) and steps:
        if unsettled:
            order["status"] = PARTIAL
            order["completion_hold"] = {
                "reason": "claim_unsettled", "steps": unsettled,
                "message": (f"Semua langkah sudah diterima, tetapi hasil langkah "
                            f"{', '.join(str(x) for x in unsettled)} kurang dari estimasi dan "
                            "klaim selisihnya belum diputus. SPK berstatus Sebagian sampai "
                            "manajer memutuskan klaim (potong bon / ganti rugi / terima dengan catatan)."),
            }
        else:
            order["status"] = COMPLETED
            order["completion_hold"] = None
    elif received:
        order["status"] = PARTIAL
    elif any(s.get("status") == "issued" for s in steps):
        order["status"] = IN_PROCESS
    # FASE T — bahan pokok tidak selalu masuk di langkah PERTAMA. SPK printing bisa
    # dimulai dengan langkah "jasa murni" (pembuatan kasa) yang `material_value`-nya
    # nol; memakai `steps[0]` di situ melaporkan biaya bahan Rp 0 padahal kainnya
    # dikirim di langkah kedua. Diambil nilai bahan pertama yang BUKAN nol — untuk
    # SPK lama hasilnya persis sama dengan `steps[0]` (jadi angkanya tidak bergeser).
    material_cost = 0.0
    for s in sorted(steps, key=lambda x: int(x.get("seq") or 0)):
        val = float(s.get("material_value", 0) or 0)
        if val:
            material_cost = val
            break
    from services.makloon_kiriman_service import tarif_jasa_langkah   # M-2 — termasuk jasa kiriman per kiriman
    service_cost = round(sum(tarif_jasa_langkah(s) for s in steps), 2)
    aux_cost = round(sum(float(s.get("aux_cost", 0) or 0) for s in steps), 2)
    byproduct_credit = round(sum(float(s.get("byproduct_value", 0) or 0) for s in steps), 2)
    hpp_output = 0.0
    final_qty = 0.0
    if received:
        # FASE T — langkah "jasa murni" tidak melahirkan kain, jadi ia tidak boleh
        # menjadi "hasil akhir" SPK (HPP-nya 0 dan qty-nya bukan barang baru).
        fabric_received = [s for s in received
                           if str(s.get("material_flow") or FLOW_MOVES) != FLOW_SERVICE]
        last = (fabric_received or received)[-1]
        hpp_output = round(float(last.get("output_value", 0) or 0), 2)
        final_qty = round(float(last.get("actual_output_qty", 0) or 0), 2)
    prev_costing = order.get("costing") or {}
    order["costing"] = {
        "material_cost": round(material_cost, 2), "service_cost": service_cost, "aux_cost": aux_cost,
        "byproduct_credit": byproduct_credit, "hpp_output": hpp_output,
        "hpp_per_unit": round(hpp_output / final_qty, 2) if final_qty else 0.0,
        # FASE T — jasa tanpa kain: yang masih menggantung & yang akhirnya dibebankan.
        "service_absorption_pending": round(float(order.get("service_absorption_pending") or 0), 2),
        "service_unabsorbed": round(float(prev_costing.get("service_unabsorbed") or 0), 2),
        # FASE D (PS-04) — HPP BERJENJANG: rincian biaya & HPP/unit tiap langkah.
        "steps": [{
            "seq": s.get("seq"),
            "process_type": s.get("process_type"),
            # FASE T — papan biaya menyebut TAHAP-nya, bukan cuma jenis prosesnya.
            "stage_code": s.get("stage_code", ""),
            "stage_label": s.get("stage_label", ""),
            "changes_stage": s.get("changes_stage", True) is not False,
            "material_flow": s.get("material_flow", "") or FLOW_MOVES,
            "absorbed_service_value": round(float(s.get("absorbed_service_value") or 0), 2),
            "makloon_name": s.get("makloon_name", ""),
            "status": s.get("status"),
            "input_qty": s.get("input_qty"), "input_unit": s.get("input_unit"),
            "expected_output_qty": s.get("expected_output_qty"),
            "actual_output_qty": s.get("actual_output_qty"),
            "output_unit": s.get("output_unit"),
            "material_value": round(float(s.get("material_value") or 0), 2),
            "service_value": round(float(s.get("service_value") or s.get("tariff") or 0), 2),
            "aux_cost": round(float(s.get("aux_cost") or 0), 2),
            "byproduct_value": round(float(s.get("byproduct_value") or 0), 2),
            "output_value": round(float(s.get("output_value") or 0), 2),
            "hpp_per_unit": round(float(s.get("output_unit_cost") or 0), 2),
            "tariff_basis": s.get("tariff_basis", ""),
            "contract_number": s.get("contract_number", ""),
            "variance_pct": (s.get("variance") or {}).get("variance_pct"),
            "claim_status": (s.get("claim") or {}).get("status", "none"),
        } for s in steps],
    }
    _refresh_forecast(order)   # G1-D MK-0 (N10-01) — estimasi hasil akhir mengikuti langkah saat ini


# ─── Cancel ──────────────────────────────────────────────────────────────────

async def cancel_order(mko_id: str, *, reason: str = "", actor_name: str = "system", prasyarat: Optional[Dict[str, Any]] = None,
                       tambahan: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`prasyarat` ikut dicek saat mengunci dan `tambahan` ikut ditulis (penolakan order baru, `makloon_persetujuan.tolak`)."""
    order = await _get_order(mko_id)
    if order.get("status") in (COMPLETED, CANCELLED):
        raise HTTPException(status_code=409, detail="Order sudah selesai/dibatalkan")
    if any(s.get("status") == "received" for s in order.get("steps", [])):
        raise HTTPException(status_code=409,
                            detail="Ada step yang sudah diterima — order tidak bisa dibatalkan")
    # Tinjauan akhir G6 I-2 — kiriman per kiriman setengah jalan dituntaskan dulu: bahan yang sudah terpotong tanpa
    # jurnal tidak terbaca retur/susut bahan sesudah batal.
    from services.makloon_kiriman_service import tolak_bila_kiriman_tertunda
    for _s in order.get("steps", []):
        await tolak_bila_kiriman_tertunda(_s)
    # FIX-3b (B2b STM-OUT-6 / MKO-02) — klaim berprasyarat (status hidup, tidak ada langkah diterima) lalu baca ULANG
    # dokumen dari klaim; tulisan akhir CAS token (dulu replace_one dari snapshot). I-2 — juga tanpa kiriman tertunda.
    _lk = await _saga.claim("makloon_orders", mko_id, "mko_cancel", actor=actor_name,
                            precondition={"status": {"$nin": [COMPLETED, CANCELLED]}, "steps.status": {"$ne": "received"},
                                          "steps.kiriman_progress": {"$exists": False}, **(prasyarat or {})})
    _tok = (_lk.get(_saga.LOCK) or {}).get("token")
    order = {k: v for k, v in _lk.items() if k != _saga.LOCK}
    tl_awal = len(order.get("timeline") or [])   # G4 MT I-1
    # P05 DEC-13 — bahan yang sudah di-issue TETAP di mitra (WIP tetap) sampai retur dicatat.
    awaiting = [s for s in order.get("steps", []) if s.get("status") == "issued"]
    for s in order.get("steps", []):
        if s.get("status") == "issued":
            s["awaiting_return"] = True
    order["status"] = CANCELLED
    order["material_at_partner"] = bool(awaiting)
    # G4-15 — alasan & pelaku pembatalan disimpan di dokumen (layar detail menampilkannya).
    order.update({"cancel_reason": (reason or "").strip(), "cancelled_by": actor_name, "cancelled_at": now_iso(),
                  **({"approval_status": ""} if order.get("approval_status") == mpj.MENUNGGU else {}), **(tambahan or {})})
    _tl(order, "cancelled", (reason or "Dibatalkan") + (
        " · bahan masih di mitra, menunggu retur dicatat" if awaiting else ""))
    order["updated_at"] = now_iso()
    # FIX-3b — CAS token; G4 MT I-1 — tulisan terarah (lampiran progres & baris Riwayat pihak lain tidak ditimpa).
    # G7-T3 — kuncinya berganti menjadi `mko_batal` di tulisan status itu juga: akibatnya diteruskan penyapu bila prosesnya mati.
    kunci = _saga.kunci_baru("mko_batal", actor_name, {"alasan": reason or "", "pelaku": actor_name})
    tulisan = _tulisan_akhir_saga(order, tl_awal)
    res = await pintu_status.tulis("makloon_orders", {"id": mko_id, f"{_saga.LOCK}.token": _tok},
                                   {**{k: v for k, v in tulisan.items() if k != "$unset"}, "$set": {**tulisan["$set"], _saga.LOCK: kunci}},
                                   aktor=actor_name, catatan=(reason or "").strip())
    if not res.matched_count:
        await _saga.tolak_kalah("makloon_orders", mko_id)
    from services import niat
    await niat.akibat("makloon_orders", {**order, _saga.LOCK: kunci}, _akibat_batal)
    return safe_doc(order)


async def lanjutkan_batal(doc: Dict[str, Any], actor: Dict[str, Any]) -> Any:
    """G7-T3 — pelanjut `mko_batal`: ordernya sudah batal, akibatnya belum semua."""
    from services import niat
    return await niat.teruskan("makloon_orders", doc, "mko_batal", _akibat_batal)


async def _akibat_batal(order: Dict[str, Any], n: Dict[str, Any]) -> None:
    """Yang mengikuti order batal: cadangan bahan lepas, baris PR terbuka lagi, janji ke pesanan mengikuti. Aman diulang."""
    from services import material_reservation_service as _mres
    mko_id, actor_name = order["id"], n["pelaku"]
    await _mres.release(mko_id, n["alasan"] or "MKO dibatalkan", actor_name)  # W2-REQ-07
    if order.get("pr_id"):   # G1-H (X1-01) — baris PR-nya terbuka lagi (sama dengan PO batal)
        from services.pr_sourcing_service import release_mko_realizations
        await release_mko_realizations(mko_id, actor_name=actor_name, reason=n["alasan"])
        sisa = await db.purchase_requisitions.find_one({"items.realizations": {"$elemMatch": {"ref_id": mko_id, "voided": {"$ne": True}}}}, {"_id": 0, "id": 1})
        if sisa:   # PR-nya sedang dipegang orang lain: pelepasannya menyusul
            await _saga.tolak_kalah("purchase_requisitions", sisa["id"])
    from services.special_order_perkiraan import segarkan_dokumen
    await segarkan_dokumen(order)   # G6-A — perkiraan pesanan khususnya dihitung ulang saat itu juga
    await janji_ikut(order)


async def partner_rolls(mko_id: str, seq: int) -> Dict[str, Any]:
    order = await _get_order(mko_id)
    step = _find_step(order, seq)
    rolls = await db.inventory_rolls.find({"bucket_ref.id": step.get("issue_ref") or "__none__", "status": "subcon",
                                           "length_remaining": {"$gt": 0}},
                                          {"_id": 0, "id": 1, "roll_no": 1, "lot": 1,
                                           "length_remaining": 1, "unit": 1}).to_list(2000)
    return {"seq": int(seq), "unit": step.get("input_unit") or "", "rolls": rolls,
            "returns": step.get("material_returns") or [],
            "tolerance_pct": float(step.get("tolerance_pct") or 0),
            "contract_tolerance_pct": await _contract_tolerance(step),
            "losses": step.get("material_losses") or []}


async def _contract_tolerance(step: Dict[str, Any]) -> Optional[float]:
    if not step.get("contract_id"):
        return None
    c = await cs.get_contract(step["contract_id"])
    return None if not c or c.get("tolerance_pct") is None else float(c["tolerance_pct"])


async def set_step_tolerance(mko_id: str, seq: int, *, pct: float, reason: str, actor: str) -> Dict[str, Any]:
    """L01 — ubah toleransi susut langkah yang bahannya masih di mitra (mis. ikut kontrak terbaru)."""
    if not (0 <= float(pct) <= 100):
        raise HTTPException(status_code=400, detail="Toleransi harus 0–100%.")
    if len((reason or "").strip()) < 5:
        raise HTTPException(status_code=400, detail="Alasan perubahan toleransi wajib (min. 5 karakter).")
    order = await _get_order(mko_id)
    step = _find_step(order, seq)
    if not step.get("awaiting_return") and step.get("status") != "issued":
        raise HTTPException(status_code=409, detail="Toleransi hanya bisa diubah selama bahan masih di mitra.")
    if any(x.get("status") == "pending_approval" for x in step.get("material_losses") or []):
        raise HTTPException(status_code=409, detail="Ada catatan susut menunggu persetujuan — putuskan dulu "
                                                    "sebelum mengubah toleransi.")
    old = step.get("tolerance_pct")
    res = await db.makloon_orders.update_one(
        {"id": mko_id, "steps.seq": int(seq), "saga_lock": {"$exists": False}},
        {"$set": {"steps.$.tolerance_pct": round(float(pct), 4), "updated_at": now_iso()},
         "$push": {"timeline": {"at": now_iso(), "event": "tolerance_changed",
                                "note": f"Step {seq}: toleransi {old}% → {pct}% oleh {actor} — {reason.strip()}"}}})
    if not res.modified_count:
        raise HTTPException(status_code=409, detail="Order berubah — muat ulang.")
    return await _get_order(mko_id)


async def forward_step(mko_id: str, seq: int, data: Dict[str, Any], *, actor_name: str = "system",
                       can_set_service_value: bool = False) -> Dict[str, Any]:
    """MP-T4a (K-62, K-66, K-67, K-69) — kain hasil langkah `seq` dikirim LANGSUNG dari mitra itu ke mitra langkah
    berikutnya (dicatat MD), tanpa singgah di gudang.

    Dipakai dua pintu yang sudah ada, berurutan: terima hasil langkah `seq` (roll lahir, WIP langkah itu ditutup — jurnal
    terima yang sama) lalu kirim roll yang SAMA ke mitra langkah berikut (jurnal kirim yang sama). Nilai WIP berpindah
    dari langkah ke langkah; tidak ada akun atau arah jurnal baru. Mitra yang melapor hasil akhir saja (K-67) boleh tanpa
    rincian roll: satu roll gabungan dicatat untuk jumlah hasil antara.
    """
    order = await _get_order(mko_id)
    if order.get("status") == CANCELLED:
        raise HTTPException(status_code=409, detail="Order sudah dibatalkan")
    step = _find_step(order, seq)
    nxt = next((x for x in order.get("steps") or [] if int(x.get("seq") or 0) == int(seq) + 1), None)
    if not nxt:
        raise HTTPException(status_code=400, detail=f"Langkah {seq} adalah langkah terakhir — terima hasilnya ke gudang, "
                                                    "bukan diteruskan.")
    if step.get("status") != "issued":
        raise HTTPException(status_code=409, detail=f"Langkah {seq} belum dikirim ke mitra atau sudah selesai.")
    await mpj.tahan_langkah(order, seq, "Kain bisa diteruskan")   # G1-H
    if nxt.get("status") != "pending":
        raise HTTPException(status_code=409, detail=f"Langkah {seq + 1} sudah berjalan.")
    if str(nxt.get("material_flow") or FLOW_MOVES) == FLOW_SERVICE:
        raise HTTPException(status_code=400, detail=f"Langkah {seq + 1} adalah jasa murni — kain tidak dikirim ke mitranya. "
                                                    "Terima hasil langkah ini lalu catat jasanya.")
    if not nxt.get("makloon_id"):
        raise HTTPException(status_code=400, detail=f"Isi mitra langkah {seq + 1} sebelum meneruskan kain.")
    actual_out = round(float(data.get("actual_output_qty") or 0), 2)
    if actual_out <= 0:
        raise HTTPException(status_code=400, detail="Isi jumlah kain yang diteruskan.")
    wh = data.get("output_warehouse_id") or order.get("target_warehouse_id") or order.get("from_warehouse_id") or ""
    rolls = [dict(r) for r in data.get("rolls") or [] if float(r.get("length") or 0) > 0]
    if not rolls:   # K-67 — hasil antara cukup jumlahnya
        rolls = [{"length": actual_out, "lot": f"TERUS-{order.get('mko_number') or mko_id}-{seq}"}]
    for i, r in enumerate(rolls, start=1):
        r["warehouse_id"] = wh
        if not str(r.get("lot") or "").strip():   # surat jalan mitra sering tanpa lot — kain masih di mitra
            r["lot"] = f"TERUS-{order.get('mko_number') or mko_id}-{seq}-{i}"
    rec = {k: v for k, v in data.items() if k not in ("rolls", "output_warehouse_id")}
    rec.update({"rolls": rolls, "output_warehouse_id": wh, "forwarded_to_seq": int(seq) + 1})
    order = await receive_step(mko_id, seq, rec, actor_name=actor_name, can_set_service_value=can_set_service_value)
    # G6-B R1 (T5) — hanya roll yang lahir di penerimaan terusan ini; roll kiriman per kiriman (`kiriman_ke`) sudah di
    # gudang kita (stok jual), bukan di mitra — tidak ikut dikirim ke mitra langkah berikutnya.
    roll_ids = [x["roll_id"] for x in (_find_step(order, seq).get("lots") or [])
                if x.get("roll_id") and not x.get("kiriman_ke")]
    order = await issue_step(mko_id, seq + 1, from_warehouse_id=wh, roll_ids=roll_ids, actor_name=actor_name,
                             sent_from={"kind": "mitra", "id": step.get("makloon_id") or "",
                                        "name": step.get("makloon_name") or ""})
    now = now_iso()
    nxt_name = nxt.get("makloon_name") or ""
    from_name = step.get("makloon_name") or ""
    await db.makloon_orders.update_one(
        {"id": mko_id},
        {"$set": {"steps.$[a].forwarded_to": {"seq": int(seq) + 1, "partner": nxt_name, "at": now, "by": actor_name,
                                              "qty": actual_out, "roll_ids": roll_ids},
                  "steps.$[b].forwarded_from": {"seq": int(seq), "partner": from_name, "at": now, "by": actor_name,
                                                "qty": actual_out},
                  "updated_at": now},
         "$push": {"timeline": {"at": now, "event": "forwarded",
                                "note": f"Langkah {seq} → {seq + 1}: {actual_out:g} {step.get('output_unit') or ''} "
                                        f"diteruskan langsung {from_name} → {nxt_name} oleh {actor_name}"}}},
        array_filters=[{"a.seq": int(seq)}, {"b.seq": int(seq) + 1}])
    return await _get_order(mko_id)


def _borongan_leave(order: Dict[str, Any], step: Dict[str, Any]) -> None:
    """MP-T4b (K-81) — langkah keluar dari kelompok borongan (kontraknya diganti). Bila langkah ini yang menagih, tagihan
    borongan pindah ke langkah terakhir yang tersisa (harus masih menunggu); kelompok tinggal satu → bukan borongan lagi."""
    cid, seq = step.get("borongan_contract_id"), int(step["seq"])
    rest = [st for st in order.get("steps") or [] if st.get("borongan_contract_id") == cid and int(st["seq"]) != seq]
    if int(step.get("borongan_billed_at_seq") or 0) == seq and rest:
        new_last = max(rest, key=lambda x: int(x["seq"]))
        if new_last.get("status") != "pending":
            raise HTTPException(status_code=409, detail=(
                f"Borongan kontrak {step.get('contract_number') or ''} ditagih di langkah {seq}, sedangkan langkah "
                f"{new_last['seq']} sudah berjalan — kontrak langkah ini tidak bisa diganti."))
        for k in ("tariff", "tariff_plan", "tariff_base_equivalent"):
            new_last[k] = step.get(k)
        new_last.pop("tariff_note", None)
        step["tariff"] = 0.0
    last = max((int(x["seq"]) for x in rest), default=0)
    for st in rest:
        if len(rest) == 1:
            for k in ("borongan_contract_id", "borongan_billed_at_seq", "tariff_note"):
                st.pop(k, None)
        else:
            st["borongan_billed_at_seq"] = last
    for k in ("borongan_contract_id", "borongan_billed_at_seq", "tariff_note"):
        step.pop(k, None)


async def set_step_partner(mko_id: str, seq: int, *, makloon_id: str, contract_id: str = "",
                           actor_name: str = "system") -> Dict[str, Any]:
    """MP-T2 (K-61) — isi/ganti mitra langkah yang bahannya belum dikirim. Kontrak dicari ulang (atau yang dipilih);
    tarif dihitung ulang bila kontraknya berganti atau langkah belum punya tarif: penerimaan menagih menurut kontrak langkah,
    jadi rencana dan persetujuannya harus memakai kontrak yang sama."""
    order = await _get_order(mko_id)
    if order.get("status") == CANCELLED:
        raise HTTPException(status_code=409, detail="Order sudah dibatalkan")
    step = _find_step(order, seq)
    if step.get("status") != "pending":
        raise HTTPException(status_code=409, detail=f"Langkah {seq} sudah berjalan — mitra tidak bisa diganti.")
    semula = copy.deepcopy(order)
    entity_id = order.get("entity_id") or ""
    mk = await db.makloons.find_one({"id": makloon_id, "entity_id": {"$in": [entity_id, "all", "", None]}},
                                    {"_id": 0, "id": 1, "name": 1, "process_types": 1, "status": 1, "is_active": 1})
    if not mk or mk.get("is_active") is False or mk.get("status") in ("inactive", "archived"):
        raise HTTPException(status_code=400, detail="Mitra makloon tidak ditemukan atau tidak aktif di PT ini.")
    pt = step.get("process_type") or ""
    if pt and pt not in (mk.get("process_types") or []):
        import domain_registry as dr
        raise HTTPException(status_code=400, detail=f"{mk.get('name')} tidak mengerjakan "
                                                    f"{dr.label_of('process_type', pt) or pt}.")
    if contract_id:
        contract = await cs.get_contract(contract_id)
        if not contract or contract.get("status") != "active" or contract.get("partner_id") != makloon_id \
                or contract.get("contract_type") != "makloon":
            raise HTTPException(status_code=400, detail="Kontrak bukan kontrak makloon aktif milik mitra ini.")
    else:
        contract = await cs.resolve_active(partner_id=makloon_id, process_type=pt,
                                           product_id=step.get("output_product_id") or "",
                                           input_product_id=step.get("input_product_id") or "", entity_id=entity_id)
    patch: Dict[str, Any] = {"makloon_id": makloon_id, "makloon_name": mk.get("name", ""),
                             "contract_id": (contract or {}).get("id", ""),
                             "contract_number": (contract or {}).get("contract_number", "")}
    keep_borongan = bool(step.get("borongan_contract_id")) and step.get("borongan_contract_id") == (contract or {}).get("id")
    if step.get("borongan_contract_id") and not keep_borongan:
        _borongan_leave(order, step)
    if contract and not keep_borongan and (contract["id"] != step.get("contract_id") or not parse_decimal(step.get("tariff"), 2)):
        engine = await uomr.load_engine(entity_id)
        qty_source = contract.get("tariff_qty_source") or "output"
        pid = step.get("output_product_id") if qty_source == "output" else step.get("input_product_id")
        prod = await db.products.find_one({"id": pid}, {"_id": 0}) or {}
        qty = step.get("expected_output_qty") if qty_source == "output" else step.get("input_qty")
        try:
            plan = await cs.compute_tariff(product=prod, qty_base=parse_decimal(qty), contract=contract, override={},
                                           roll_count=int(step.get("qty_rolls") or 0), engine=engine, label=f"step{seq}")
        except (cs.ContractError, uomr.UomRuleError) as exc:
            raise HTTPException(status_code=400, detail=f"Langkah {seq}: {exc}") from exc
        patch.update({"tariff_basis": plan["basis"], "tariff_rate": plan["rate"], "tariff_plan": plan,
                      "tariff_original": {"basis": plan["basis"], "rate": plan["rate"], "qty": plan["basis_qty"],
                                          "uom": plan["basis_uom"]},
                      "tariff_base_equivalent": {"qty": plan["qty_base"], "uom": plan["base_uom"],
                                                 "amount": plan["amount"]},
                      "tariff": plan["amount"]})
    dibaca = {k: order.get(k) for k in ("status", "updated_at")}   # G2-C — langkahnya ditulis utuh: hanya dari order yang tadi dibaca
    step.update(patch)
    if contract and not keep_borongan and str(contract.get("tariff_basis") or "").lower() == "lot":
        grp = [st for st in order["steps"] if st.get("contract_id") == contract["id"]]
        if len(grp) > 1 and all(st.get("status") == "pending" for st in grp):
            await _apply_borongan(grp)   # MP-T4b (K-81) — kelompok borongan dibentuk ulang
    order["planned_service_cost"] = round(sum(parse_decimal(st.get("tariff"), 2) for st in order["steps"]), 2)
    _recompute_status_and_costing(order)
    old_status = order.get("status")
    note = f"Langkah {seq}: mitra {mk.get('name')}" + (f" · kontrak {patch['contract_number']}"
                                                         if patch["contract_number"] else "")
    # G1-H — ongkos yang datang bersama mitranya dinilai ulang dengan batas persetujuan yang sama seperti saat ordernya lahir.
    persetujuan = await mpj.nilai_mitra(semula, order, seq=int(seq), uraian=note, actor_name=actor_name)
    diajukan = persetujuan.get("approval_status") == mpj.MENUNGGU
    note += f" oleh {actor_name}" + (". Menunggu persetujuan karena nilainya naik" if diajukan else "")
    res = await pintu_status.tulis("makloon_orders",
        {"id": mko_id, **dibaca, "saga_lock": {"$exists": False}, "steps": {"$elemMatch": {"seq": int(seq), "status": "pending"}},
         "approval_status": semula.get("approval_status"), "approval_request.id": (semula.get("approval_request") or {}).get("id")},
        {"$set": {"steps": order["steps"], "costing": order.get("costing"), "status": old_status, **persetujuan,
                  "planned_service_cost": order["planned_service_cost"], "updated_at": now_iso()},
         "$push": {"timeline": {"at": now_iso(), "event": "partner_set", "note": note}}})
    if not res.modified_count:
        raise HTTPException(status_code=409, detail="Order berubah — muat ulang.")
    if contract:
        await cs.mark_used(contract["id"])
    return await mpj.lepas_bila_tercakup(await _get_order(mko_id), actor_name)


async def return_cancelled_material(mko_id: str, seq: int, *, reason: str, roll_ids: Optional[List[str]] = None,
                                    partial: Optional[List[Dict[str, Any]]] = None,
                                    actor_name: str = "system") -> Dict[str, Any]:
    """P05 DEC-13 + L00 — retur bahan (seluruh atau sebagian roll) dari mitra untuk MKO batal.
    Nilai WIP dibalik = nilai roll yang benar-benar kembali (tinjauan akhir G6 I-1; dulu pro-rata qty dari nilai bahan
    saat dikirim); sisa tetap di mitra (WIP tetap)."""
    if len((reason or "").strip()) < 5:
        raise HTTPException(status_code=400, detail="Alasan/keterangan retur wajib diisi (min. 5 karakter).")
    from services import atomic_claim as _claim
    order = await _get_order(mko_id)
    if order.get("status") != CANCELLED:
        raise HTTPException(status_code=409, detail="Retur bahan hanya untuk order yang sudah dibatalkan.")
    from services.niat import kunci_niat
    kirim = kunci_niat("bahan_kembali", [mko_id, seq, roll_ids, partial])
    if kirim and any(r.get("kirim") == kirim for r in _find_step(order, seq).get("material_returns") or []):
        return safe_doc(order)   # G7-T3 — permintaan yang sama, sudah dituntaskan sesudah prosesnya mati
    # L00 — satu retur per MKO pada satu waktu; dokumen dibaca ulang SESUDAH klaim (tanpa state basi).
    # G7-T3 — rencananya (roll, potongan beserta idnya, nilainya) tersimpan di kunci sebelum roll pertama bergerak.
    lk = await _claim.claim("makloon_orders", mko_id, "return_material", precondition={"status": CANCELLED},
                            actor=actor_name, niat={"seq": seq, "pelaku": actor_name})
    try:
        rencana = await _rencana_bahan_kembali(lk, seq, reason=reason, roll_ids=roll_ids, partial=partial, actor_name=actor_name)
        await _claim.rencanakan("makloon_orders", lk, {**rencana, "kirim": kirim})
    except Exception:
        await _claim.release("makloon_orders", mko_id, lk[_claim.LOCK]["token"])
        raise
    return await _bahan_kembali(lk, lk[_claim.LOCK]["langkah"]["rencana"])


async def lanjutkan_bahan_kembali(doc: Dict[str, Any], actor: Dict[str, Any]) -> Any:
    """G7-T3 — pelanjut `return_material`."""
    from services import niat
    return await niat.teruskan_rencana("makloon_orders", doc, "return_material", _bahan_kembali)


async def _rencana_bahan_kembali(order: Dict[str, Any], seq: int, *, reason: str, roll_ids: Optional[List[str]],
                                 actor_name: str, partial: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    step = _find_step(order, seq)
    if step.get("status") != "issued" or not step.get("awaiting_return"):
        raise HTTPException(status_code=409, detail=f"Langkah {seq} tidak punya bahan yang menunggu retur.")
    # Tinjauan akhir G6 I-1 — nilai bahan di mitra = nilai roll `subcon` langkah (buku pembantu WIP), dibaca SEBELUM roll
    # dipindah. Dulu `material_value` (saat dikirim) − retur − susut: bahan yang sudah keluar lewat kiriman per kiriman
    # (G6-B O9-4) ikut dibalik lagi (1-1300 lebih, WIP SPK negatif).
    from services.makloon_loss_service import nilai_roll_di_mitra
    from services.roll_service import roll_value_cents
    sebelum = await nilai_roll_di_mitra(step["issue_ref"])
    # L04 — retur SEBAGIAN panjang satu roll: roll dipecah, anak kembali ke gudang, induk tetap di mitra.
    whole = list(roll_ids or [])
    all_ids = whole + [str(p.get("roll_id") or "") for p in partial or []]
    if len(all_ids) != len(set(all_ids)):
        raise HTTPException(status_code=400, detail="Satu roll hanya boleh muncul sekali (pilih utuh ATAU sebagian).")
    cut: List[Dict[str, Any]] = []
    for p in partial or []:
        rid, q = str(p.get("roll_id") or ""), round(float(p.get("qty") or 0), 2)
        r = await db.inventory_rolls.find_one({"id": rid, "bucket_ref.id": step["issue_ref"], "status": "subcon"},
                                              {"_id": 0, "length_remaining": 1, "unit_cost": 1, "base_unit_cost": 1})
        if not r:
            raise HTTPException(status_code=409, detail="Roll yang dipilih tidak (lagi) berada di mitra untuk langkah ini.")
        if q <= 0:
            raise HTTPException(status_code=400, detail="Qty retur sebagian harus lebih dari 0.")
        if q > float(r["length_remaining"]) + 0.01:
            raise HTTPException(status_code=400, detail=f"Qty retur {q:g} melebihi sisa roll di mitra {r['length_remaining']:g}.")
        if q >= float(r["length_remaining"]) - 0.01:
            whole.append(rid)
        else:
            cut.append({"roll_id": rid, "id": new_id("roll"), "qty": q,   # anak = potongan induk, biaya per satuan sama
                        "sen": roll_value_cents({**r, "length_remaining": q})})
    if (roll_ids is not None or partial is not None) and not whole and not cut:
        raise HTTPException(status_code=400, detail="Pilih minimal satu roll yang kembali dari mitra.")
    if roll_ids is None and partial is None:
        whole = list(sebelum)
    utuh = [{"id": r, **sebelum[r]} for r in dict.fromkeys(whole) if r in sebelum]   # FIX-3b (MKO-03) — hanya yang masih di mitra
    if (whole or not cut) and not utuh:
        raise HTTPException(status_code=409, detail="Roll yang dipilih tidak (lagi) berada di mitra untuk langkah ini.")
    return {"seq": int(seq), "reason": reason.strip(), "pelaku": actor_name, "utuh": utuh, "potong": cut,
            "sen_awal": sum(x["sen"] for x in sebelum.values()), "terlewat": sorted(set(whole) - {x["id"] for x in utuh})}


async def _bahan_kembali(lk: Dict[str, Any], n: Dict[str, Any], *, lanjut: bool = False) -> Dict[str, Any]:
    """Jalankan rencana bahan kembali di bawah kunci `lk`. Aman diulang: yang sudah keluar dari mitra tidak dipindah lagi."""
    import hashlib
    mko_id, token, order = lk["id"], lk[_saga.LOCK]["token"], {k: v for k, v in lk.items() if k != _saga.LOCK}
    tl_awal = len(order.get("timeline") or [])   # G4 MT I-1 — potret hasil klaim
    seq, reason, actor_name, semua = n["seq"], n["reason"], n["pelaku"], [*n["utuh"], *n["potong"]]
    step = _find_step(order, seq)
    returns = step.get("material_returns") or []
    ref, jenis, pindah = step["issue_ref"], "subcon_return_cancel", []
    if lanjut:
        pindah = await sb.keluar_dari_ember(ref, jenis, semua)
    if sisa := [x["id"] for x in n["utuh"] if x["id"] not in pindah]:
        try:
            pindah += (await sb.move_rolls_by_ref(ref, "available", movement_type=jenis, roll_ids=sisa, from_statuses=["subcon"]))["roll_ids"]
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
    for c in n["potong"]:   # yang gagal dilaporkan, yang sudah pindah tetap dicatat (tanpa roll yatim)
        if c["id"] not in pindah and await sb.split_off_from_ref(ref, c["roll_id"], c["qty"], "available", movement_type=jenis, child_id=c["id"]):
            pindah.append(c["id"])
    if not pindah:
        await _saga.release("makloon_orders", mko_id, token)
        raise HTTPException(status_code=409, detail="Roll yang dipilih sudah dicatat kembali sebelumnya.")
    left = await sb.subcon_qty_by_ref(ref)
    kembali = [x for x in semua if x["id"] in pindah]
    nomor = {r["id"]: r.get("roll_no") async for r in db.inventory_rolls.find({"id": {"$in": [c["id"] for c in n["potong"]]}}, {"_id": 0, "id": 1, "roll_no": 1})}
    moved = {"roll_ids": [x["id"] for x in kembali], "failed": [c["roll_id"] for c in n["potong"] if c["id"] not in pindah],
             "split": [{"parent_roll_id": c["roll_id"], "child_roll_id": c["id"], "child_roll_no": nomor.get(c["id"]), "qty": c["qty"]}
                       for c in n["potong"] if c["id"] in pindah]}
    qty, value_sen = round(sum(float(x["qty"]) for x in kembali), 2), sum(x["sen"] for x in kembali)
    value = from_cents(value_sen)
    part = "" if (not returns and left <= 1e-6) else hashlib.sha1(
        ",".join(sorted(moved["roll_ids"])).encode()).hexdigest()[:12]
    # PK-18 — jurnal pembalik diterbitkan sesudah retur tersimpan (`_post_step_gl`); `gl_part` = akhiran sumbernya.
    returns.append({"at": now_iso(), "by": actor_name, **({"kirim": n["kirim"]} if n["kirim"] else {}), "reason": reason.strip(), "qty": round(qty, 2),
                    "rolls": len(moved["roll_ids"]), "roll_ids": moved["roll_ids"], "value": value, "gl_part": part,
                    "split": moved["split"], "failed_partial_roll_ids": moved["failed"],
                    "ignored_roll_ids": sorted({*n["terlewat"], *(x["id"] for x in n["utuh"] if x["id"] not in pindah)})})
    step["material_returns"] = returns
    step["material_value_open"] = from_cents(n["sen_awal"] - value_sen)   # MASIH di mitra
    step["returned_qty"] = round(sum(float(r.get("qty") or 0) for r in returns), 2)
    step["gl_status"] = "pending"
    if left <= 1e-6:
        step.update({"status": "returned", "awaiting_return": False, "returned_at": now_iso(),
                     "return_reason": reason.strip(), "returned_by": actor_name})
    order["material_at_partner"] = any(s.get("awaiting_return") for s in order.get("steps", []))
    _tl(order, "material_returned", f"Step {seq}: retur {round(qty, 2)} {step.get('input_unit') or ''} "
        f"({len(moved['roll_ids'])} roll) dari {step.get('makloon_name') or 'mitra'} ke stok"
        + (f" · sisa {round(left, 2)} masih di mitra" if left > 1e-6 else "") + f" — {reason.strip()}")
    order["updated_at"] = now_iso()
    await pintu_status.tulis("makloon_orders", {"id": mko_id, f"{_saga.LOCK}.token": token}, _tulisan_akhir_saga(order, tl_awal),
                             aktor=actor_name)   # G4 MT I-1 — terarah
    await _post_step_gl(order, step)
    return safe_doc(order)


# ─── Read ────────────────────────────────────────────────────────────────────

async def list_makloon_orders(query: Dict[str, Any], *, skip: int = 0, limit: int = 500) -> List[Dict[str, Any]]:
    # FIX-7 (B3b LST-01) — `skip`/`limit` (bawaan 500 = batas lama); jumlah sungguhan dihitung router (header).
    rows = await (db.makloon_orders.find(query, {"_id": 0}).sort([("created_at", -1), ("id", -1)])
                  .skip(max(0, int(skip or 0))).limit(max(1, int(limit or 500))).to_list(max(1, int(limit or 500))))
    return await lengkapi_daftar_mko(rows)


async def lengkapi_daftar_mko(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Kolom turunan daftar order makloon (dipakai daftar lama dan daftar berhalaman)."""
    from services.book_date import tanggal_buku
    hari_ini = tanggal_buku()
    await mpb.tandai(rows)
    for r in rows:
        # G7-L2 — mitra & tenggat di daftar = langkah yang sedang/akan dikerjakan (belum diterima); semua sudah diterima
        # → langkah terakhir. Order yang selesai/batal tidak pernah dihitung telat.
        langkah = r.get("steps") or []
        kini = next((s for s in langkah if s.get("status") != "received"), langkah[-1] if langkah else {})
        r["mitra_kini"] = kini.get("makloon_name") or ""
        r["tenggat"] = str(kini.get("due_date") or "")[:10]
        r["telat"] = bool(r["tenggat"]) and r["tenggat"] < hari_ini and r.get("status") in ("in_process", "partially_received")
        r["step_count"] = len(r.get("steps", []))
        active = 0.0
        for s in r.get("steps", []):
            if s.get("status") == "issued":
                active += await sb.subcon_qty_by_ref(s["issue_ref"])
        r["subcon_active_qty"] = round(active, 2)
        # FASE T — papan daftar menyebut TAHAP-nya (bukan hanya jenis proses), dan
        # menandai SPK yang memuat langkah tanpa transformasi kain (mis. Screen).
        r["stage_codes"] = [s.get("stage_code") or s.get("process_type") or ""
                            for s in r.get("steps", [])]
        r["stage_labels"] = [s.get("stage_label") or s.get("process_type") or ""
                             for s in r.get("steps", [])]
        r["has_service_only_step"] = any(
            str(s.get("material_flow") or "") == FLOW_SERVICE for s in r.get("steps", []))
        r["has_no_transform_step"] = any(
            s.get("changes_stage") is False for s in r.get("steps", []))
    return [safe_doc(r) for r in rows]


async def makloon_order_detail(mko_id: str) -> Optional[Dict[str, Any]]:
    o = await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0})
    if not o:
        return None
    # Enrich: subcon qty aktif per step (untuk UI)
    from services.makloon_kiriman_service import tarif_jasa_langkah
    for s in o.get("steps", []):
        s["subcon_qty"] = await sb.subcon_qty_by_ref(s["issue_ref"]) if s.get("status") == "issued" else 0.0
        s["tariff_total"] = tarif_jasa_langkah(s)   # M-2 — lencana "Ongkos" langkah (termasuk jasa kiriman)
        # FASE T — aksi yang SAH untuk langkah ini. Dihitung server supaya layar tidak
        # menebak: langkah jasa murni tidak punya tombol Issue/Terima sama sekali.
        flow = str(s.get("material_flow") or FLOW_MOVES)
        s["material_flow"] = flow
        if s.get("status") == "pending":
            s["next_action"] = "record_service" if flow == FLOW_SERVICE else "issue"
            # Layar Issue perlu TAHU di gudang mana bahan (milik entitas SPK) benar-benar ada.
            if flow != FLOW_SERVICE and s.get("input_product_id"):
                s["source_stock"] = await _source_stock_rows(s["input_product_id"], o.get("entity_id", ""),
                                                             o["id"] if int(s.get("seq") or 0) == 1 else "")
        elif s.get("status") == "issued":
            s["next_action"] = "return_material" if s.get("awaiting_return") else "receive"
        else:
            s["next_action"] = ""
    o["service_absorption_pending"] = round(float(o.get("service_absorption_pending") or 0), 2)
    await mqc.annotate_detail(o)   # karantina QC hasil langkah terakhir (diharapkan / status tugas QC)
    # Tagihan jasa terkait
    o["service_bills"] = await db.vendor_bills.find(
        {"makloon_order_id": mko_id}, {"_id": 0}).sort("created_at", 1).to_list(None)
    o["claim_summary"] = mclaim.summarize(o)
    await mpb.tandai([o])
    return safe_doc(o)


# ─── FASE D — Estimasi & simulasi untuk wizard (tidak menyimpan apa pun) ──────

async def estimate_step_preview(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Pratinjau 1 langkah wizard: kontrak aktif → susut → estimasi GSM → tarif.

    Dipakai layar **Wizard Order Makloon** agar user melihat rumus & angka antara
    SEBELUM menyimpan (PS-03 \"bisa diaudit\").
    """
    in_pid = payload.get("input_product_id") or ""
    out_pid = payload.get("output_product_id") or ""
    in_prod = await produk_estimasi(in_pid)
    if not in_prod:
        raise HTTPException(status_code=400, detail="Produk bahan (input) tidak ditemukan.")
    out_prod = await produk_estimasi(out_pid) or in_prod
    # Kebijakan dibaca PER BADAN USAHA, sama seperti `create_makloon_order`. Pratinjau
    # yang memakai kebijakan GLOBAL sementara penyimpanan memakai kebijakan PT akan
    # menampilkan angka yang berbeda dari yang tersimpan — persis kelas galat yang
    # paling sulit dipercaya pengguna ("di layar 109, tersimpan 112").
    settings = await cs.get_settings(payload.get("entity_id") or "")
    engine = await uomr.load_engine(payload.get("entity_id") or "")   # KF-T3 — toleransi satuan PT dokumen
    process_type = payload.get("process_type") or ""
    mk_id = payload.get("makloon_id") or ""
    # ── FASE T — tahap dari master menentukan APAKAH kain berubah & bergerak ──
    ent = payload.get("entity_id") or ""
    warn: List[str] = []
    stage = await _resolve_stage(payload, process_type, ent, 1)
    if stage["found"] and stage["process_type"]:
        process_type = stage["process_type"]
    changes_stage = stage["changes_stage"]
    flow_res = _resolve_material_flow(stage, payload, warn, 1)
    contract = await resolve_step_contract(payload, seq=1, mk_id=mk_id, process_type=process_type, out_pid=out_pid,
                                           input_pid=in_pid, entity_id=ent, warnings=warn)
    # G5-D (MK-5) — penyelesai yang SAMA dengan simpan SPK (dulu di sini: langkah > kontrak > kebijakan tanpa resep,
    # tanpa yield/sisa kontrak — pratinjau bisa berbeda dari yang tersimpan; kekhawatiran laporan G1-D).
    rcp = (await db.process_recipes.find_one({"id": payload["recipe_id"]}, {"_id": 0}) or {}) \
        if payload.get("recipe_id") else {}
    par = await resolve_hasil(payload, rcp, contract, settings, entity_id=ent, stage_code=stage["code"],
                              out_pid=out_pid, makloon_id=mk_id, changes_stage=changes_stage)
    shrink, shrink_src = par["shrink"], par["shrink_src"]
    tolerance = (parse_decimal(payload.get("tolerance_pct"))
                 if payload.get("tolerance_pct") not in (None, "")
                 else (parse_decimal(contract.get("tolerance_pct"))
                       if contract and contract.get("tolerance_pct") is not None
                       else parse_decimal(settings.get("variance_tolerance_pct"))))

    input_qty = parse_decimal(payload.get("input_qty"))
    input_trail = None
    doc_uom = payload.get("input_uom") or ""
    if doc_uom and uomr.normalize_unit(doc_uom) != uomr.normalize_unit(in_prod.get("base_unit") or ""):
        try:
            input_trail = await uomr.convert_with_trail(in_prod, input_qty, doc_uom,
                                                        in_prod.get("base_unit") or "",
                                                        engine=engine, context="wizard")
            input_qty = float(input_trail["base_qty"])
        except uomr.UomRuleError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    est = await mcalc.estimate_output(
        input_product=in_prod, output_product=out_prod, input_qty=input_qty,
        shrinkage_pct=shrink, shrinkage_source=shrink_src,
        yield_factor=par["yield_factor"],
        yield_reason=payload.get("yield_override_reason") or par.get("yield_reason") or "",
        byproduct_pct=par["byproduct_pct"],
        process_type=process_type, engine=engine,
        changes_stage=changes_stage, stage_code=stage["code"], stage_label=stage["label"],
        material_flow=flow_res["flow"], material_flow_source=flow_res["source"],
        konversi=await konversi_berat(ent))
    if not changes_stage:
        shrink, shrink_src = 0.0, "tahap tidak mengubah kain"

    override = {k: payload.get(k) for k in ("tariff_basis", "tariff_rate", "tariff_formula",
                                            "min_charge", "ppi") if payload.get(k) not in (None, "", 0)}
    if payload.get("aux_fees"):
        override["aux_fees"] = payload["aux_fees"]
    qty_source = (contract or {}).get("tariff_qty_source", "output")
    t_prod = out_prod if qty_source == "output" else in_prod
    t_qty = est["expected_output_qty"] if qty_source == "output" else input_qty
    tariff = None
    tariff_error = ""
    try:
        tariff = await cs.compute_tariff(product=t_prod, qty_base=t_qty, contract=contract,
                                         override=override,
                                         roll_count=int(payload.get("roll_count") or 0),
                                         colors=int(payload.get("colors") or 0),
                                         repeats=int(payload.get("repeats") or 0),
                                         engine=engine, label="wizard")
    except (cs.ContractError, uomr.UomRuleError) as exc:
        tariff_error = str(exc)

    return {
        "contract": contract, "contract_found": bool(contract),
        "shrinkage_pct": shrink, "shrinkage_source": shrink_src,
        "hasil_sumber": par["sumber"],
        "tolerance_pct": tolerance,
        "input_qty_base": input_qty, "input_unit": in_prod.get("base_unit", ""),
        "input_trail": input_trail,
        "estimate": est, "tariff": tariff, "tariff_error": tariff_error,
        # ── FASE T — apa yang tahap ini lakukan (dipakai layar untuk menjelaskan
        # kenapa kolom susut/yield dimatikan & aksi mana yang akan tersedia).
        "stage": {
            "code": stage["code"], "label": stage["label"], "kind": stage["kind"],
            "found": stage["found"], "resolved_from": stage["resolved_from"],
            "process_type": process_type,
            "changes_stage": changes_stage,
            "from_stage": stage["from_stage"], "to_stage": stage["to_stage"],
            "needs_vendor": stage["needs_vendor"],
            "material_flow": flow_res["flow"], "material_flow_source": flow_res["source"],
            "material_flow_allowed": stage["material_flow"],
            "next_action": ("record_service" if flow_res["flow"] == FLOW_SERVICE else "issue"),
            "warnings": warn + ([
                f"Tahap {stage['label'] or stage['code']} dikerjakan mitra, tetapi mitra "
                "belum dipilih — pilih dulu sebelum Issue/Catat Jasa."]
                if stage["needs_vendor"] and not mk_id else []),
        },
        "policy": {"contract_mode": settings.get("contract_mode"),
                   "auto_claim": settings.get("auto_claim")},
    }


# ─── G2-E (MK-3) — pratinjau rantai artikel untuk Wizard (tidak menyimpan apa pun) ──────────────────────────────────

async def _langkah_rantai(payload: Dict[str, Any], entity_id: str) -> List[Dict[str, Any]]:
    """Langkah payload Wizard dalam bentuk yang dibaca `article_chain_service.periksa_spk` — bahan, hasil, tahap, dan
    mitra diselesaikan dengan aturan yang sama dengan `create_makloon_order` (resep, tahap master, tahap tanpa ubah kain,
    bahan langkah n+1 = hasil langkah n)."""
    material = payload.get("material_product_id") or ""
    prev_out = material
    out: List[Dict[str, Any]] = []
    for i, s in enumerate(payload.get("steps") or [], start=1):
        s = s or {}
        rcp = (await db.process_recipes.find_one({"id": s["recipe_id"]}, {"_id": 0}) or {}) if s.get("recipe_id") else {}
        input_pid = s.get("input_product_id") or rcp.get("input_product_id") or (material if i == 1 else prev_out)
        stage = await _resolve_stage(s, s.get("process_type") or rcp.get("process_type") or "tenun", entity_id, i)
        out_pid = s.get("output_product_id") or rcp.get("output_product_id") or \
            ("" if stage["changes_stage"] else input_pid)
        mk_id = s.get("makloon_id") or rcp.get("default_makloon_id") or ""
        out.append({"seq": i, "stage_code": stage["code"], "stage_label": stage["label"],
                    "input_product_id": input_pid, "output_product_id": out_pid, "makloon_id": mk_id,
                    "makloon_name": s.get("makloon_name") or await _makloon_name(mk_id)})
        prev_out = out_pid
    return out


async def _syarat_simpan(payload: Dict[str, Any], *, final_pid: str, entity_id: str) -> List[Dict[str, str]]:
    """P1-E (M-2) — semua isian yang akan diminta saat menyimpan, sekaligus; dulu ditolak satu per satu di langkah terakhir.
    Aturannya tetap satu: pemeriksa yang dipakai `create_order`. → [{kunci: isian yang diminta, pesan}]."""
    from services import restock_source_service as _rss
    syarat: List[Dict[str, str]] = []
    try:
        bahan = await db.products.find_one({"id": payload.get("material_product_id") or ""}, {"_id": 0, "stage": 1}) or {}
        await _resolve_purpose(payload, mat_snap_stage=bahan.get("stage"), entity_id=entity_id)
    except HTTPException as exc:
        syarat.append({"kunci": "purpose", "pesan": str(exc.detail)})
    if payload.get("mode") == mpb.BELI and payload.get("material_product_id"):
        try:
            snap = await _prod_snap(payload["material_product_id"])
            await mpb.periksa(payload, qty=round(float(payload.get("material_qty") or 0), 2), entity_id=entity_id, gudang=payload.get("from_warehouse_id") or "",
                              satuan=snap["base_unit"])
        except HTTPException as exc:
            syarat.append({"kunci": "po_bahan", "pesan": str(exc.detail)})
    if not any(s.get("recipe_id") for s in payload.get("steps") or []):
        syarat.append({"kunci": "manual_material_reason",
                       "pesan": "Barang ini belum punya resep, jadi jumlah bahannya diisi sendiri. Tulis dasarnya."})
    if final_pid and not payload.get("pr_id"):
        out = await db.products.find_one({"id": final_pid}, {"_id": 0, "id": 1, "sku": 1, "name": 1, "stage": 1, "template_id": 1})
        temuan = None
        for alasan, kunci in (("", "route_reason"), ("beralasan", "sumber_restock")):   # masih ditolak walau beralasan = datanya yang kurang
            try:
                await _rss.check_lines([(out, "makloon")], reason=alasan, entity_id=entity_id, where="Order Makloon")
                break
            except _rss.RestockRouteError as exc:
                temuan = {"kunci": kunci, "pesan": str(exc)}
        if temuan:
            syarat.append(temuan)
    return syarat


async def chain_check_preview(payload: Dict[str, Any], *, entity_id: str, can_deviate: bool) -> Dict[str, Any]:
    """Wizard ringkasan: temuan rantai artikel untuk payload SPK yang akan disimpan + apa yang akan diminta server
    (`needs_reason`, `needs_permission`). Temuan dihitung di semua mode supaya layar bisa menyebut data yang belum
    lengkap; yang diwajibkan hanya pada mode `block` (sama dengan `_periksa_rantai`)."""
    from services import article_chain_service as _chain
    mode = await _chain.mode(entity_id)
    base = {"mode": mode, "findings": [], "info": [], "route": None, "artikel": "", "can_deviate": can_deviate,
            "needs_reason": False, "needs_permission": False}
    steps = await _langkah_rantai(payload, entity_id)
    final_pid = (steps[-1] if steps else {}).get("output_product_id") or ""
    base["syarat"] = await _syarat_simpan(payload, final_pid=final_pid, entity_id=entity_id)
    if not final_pid:
        return base
    hasil = await _chain.periksa_spk(steps, final_pid=final_pid, entity_id=entity_id,
                                     route_id=str(payload.get("route_id") or ""))
    wajib = mode == "block" and bool(hasil["findings"])
    return {**base, **hasil, "needs_reason": wajib, "needs_permission": wajib and not can_deviate}
