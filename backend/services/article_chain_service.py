"""G2-E (MK-3) — rantai artikel teratur: benang A → greige A → PFD/PFP A → jadi A.

Keputusan pemilik 29 Nov 2026 (§O11, `docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md`):
  * O11-1 — "A yang sama" = satu keluarga lewat isian **kain dasar** di master: induk tahap lanjut menunjuk induk tahap
    sebelumnya (`base_fabric_template_id`), jadi ← PFD/PFP ← greige ← benang.
  * O11-2 — satu greige boleh menjadi beberapa artikel jadi (banyak induk boleh menunjuk satu kain dasar); satu artikel
    jadi boleh punya greige pengganti **asal terdaftar di master** (`base_fabric_alt_template_ids` di induk).
  * O11-3 — SPK yang menyimpang dari rute boleh dengan alasan + izin khusus (`makloon_order.deviate_route`), tercatat.
  * O11-4 — produk lama tanpa tahap/kain dasar dilengkapi MD dulu; sistem menyiapkan daftar yang belum lengkap.

Satu tempat untuk semua aturan rantai; dipakai Rute Produk (`product_route_service.validate`), SPK
(`makloon_order_service.create_makloon_order`), pratinjau Wizard, daftar "Data rantai artikel", dan skrip lapor.
Penegakan diatur pengaturan `makloon.rantai_artikel` (off | warn | block, bawaan off = perilaku sebelum paket ini) dan
`makloon.tolak_produk_tanpa_tahap` (bawaan mati).
"""
from typing import Any, Dict, Iterable, List, Optional, Set

import domain_registry as dr
from db import db

KUNCI_MODE = "makloon.rantai_artikel"
KUNCI_TANPA_TAHAP = "makloon.tolak_produk_tanpa_tahap"
MODES = ("off", "warn", "block")
#: Batas kedalaman penelusuran kain dasar (benang → greige → PFD/PFP → jadi = 3; ruang untuk tahap tambahan).
_MAKS_TINGKAT = 8


async def mode(entity_id: str) -> str:
    """Mode penegakan rantai artikel untuk satu PT (`off` bila nilai tersimpan tidak dikenal)."""
    from services import config_resolver
    import config_registry
    try:
        v = await config_resolver.value_of(KUNCI_MODE, {"entity_id": entity_id or ""})
    except Exception:  # noqa: BLE001 — galat baca → bawaan registri (KF-06), bukan nilai cadangan lain
        v = config_registry.require(KUNCI_MODE)["default"]
    return v if v in MODES else "off"


async def tolak_tanpa_tahap(entity_id: str) -> bool:
    """N11-03 — SPK berbahan/berhasil produk tanpa tahap ditolak (pengaturan per PT, bawaan mati)."""
    from services import config_resolver
    import config_registry
    try:
        return bool(await config_resolver.value_of(KUNCI_TANPA_TAHAP, {"entity_id": entity_id or ""}))
    except Exception:  # noqa: BLE001
        return bool(config_registry.require(KUNCI_TANPA_TAHAP)["default"])


def _ids(v: Any) -> List[str]:
    return [str(x).strip() for x in (v or []) if str(x or "").strip()]


async def _induk(ids: Iterable[str]) -> Dict[str, Dict[str, Any]]:
    want = sorted({i for i in ids if i})
    if not want:
        return {}
    return {t["id"]: t async for t in db.product_templates.find(
        {"id": {"$in": want}}, {"_id": 0, "id": 1, "name": 1, "sku_prefix": 1, "stage": 1, "status": 1,
                                "base_fabric_template_id": 1, "base_fabric_alt_template_ids": 1})}


async def leluhur(template_id: str, product: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Keluarga ke atas satu artikel: kain dasar utama + kain dasar pengganti, transitif (O11-1, O11-2).

    Kain dasar utama varian (`products.base_fabric_template_id`) menimpa milik induk — sama dengan
    `product_variant_service` yang mewariskannya; kain dasar pengganti selalu dari induk (satu sumber). → `{"ids": set,
    "filled": bool}`; `filled` = artikel ini sendiri punya kain dasar atau pengganti (bila tidak, keluarganya belum
    bisa diperiksa — data belum lengkap)."""
    tpl = (await _induk([template_id])).get(template_id) or {}
    main = str((product or {}).get("base_fabric_template_id") or tpl.get("base_fabric_template_id") or "").strip()
    first = ([main] if main else []) + [i for i in _ids(tpl.get("base_fabric_alt_template_ids")) if i != main]
    seen: Set[str] = set()
    frontier = [i for i in first if i != template_id]
    for _ in range(_MAKS_TINGKAT):
        frontier = [i for i in frontier if i not in seen]
        if not frontier:
            break
        seen.update(frontier)
        rows = await _induk(frontier)
        nxt: List[str] = []
        for i in frontier:
            r = rows.get(i) or {}
            nxt += ([r["base_fabric_template_id"]] if r.get("base_fabric_template_id") else []) \
                + _ids(r.get("base_fabric_alt_template_ids"))
        frontier = nxt
    return {"ids": seen, "filled": bool(first)}


def stage_of(prod: Optional[Dict[str, Any]]) -> str:
    return dr.normalize_stage((prod or {}).get("stage")) or ""


# ─── Temuan ────────────────────────────────────────────────────────────────────────────────────────────────────────
#: Data rantai belum lengkap (O11-4) — keluarga/rute tidak bisa diperiksa.
DATA = ("tanpa_tahap", "tanpa_induk", "tanpa_kain_dasar", "tanpa_rute")
#: Menyimpang dari rantai artikel (O11-1…O11-3).
MENYIMPANG = ("bukan_keluarga", "beda_rute", "rantai_putus", "hasil_bukan_artikel")
#: Keterangan saja (bukan penyimpangan): mitra berbeda dari rute.
INFO = ("mitra_beda",)


def temuan(kind: str, seq: int, message: str, product_id: str = "") -> Dict[str, Any]:
    return {"kind": kind, "seq": int(seq or 0), "product_id": product_id, "message": message}


def label(prod: Optional[Dict[str, Any]]) -> str:
    p = prod or {}
    return " · ".join(x for x in (p.get("sku"), p.get("name")) if x) or p.get("id", "") or "-"


async def produk(ids: Iterable[str]) -> Dict[str, Dict[str, Any]]:
    want = sorted({i for i in ids if i})
    if not want:
        return {}
    return {p["id"]: p async for p in db.products.find(
        {"id": {"$in": want}}, {"_id": 0, "id": 1, "sku": 1, "name": 1, "stage": 1, "template_id": 1,
                                "base_fabric_template_id": 1, "status": 1})}


async def cek_keluarga(target_tpl_id: str, target_prod: Optional[Dict[str, Any]],
                       items: List[tuple], prods: Dict[str, Dict[str, Any]], *, artikel: str,
                       ketat: bool) -> List[Dict[str, Any]]:
    """Setiap produk rantai (`items` = [(langkah, "bahan masuk"|"hasil", product_id)]) harus berinduk artikel hasil itu
    sendiri atau salah satu leluhurnya (O11-1/O11-2). `ketat` (SPK) = data yang belum lengkap ikut menjadi temuan
    (O11-4); rute (master) hanya ditolak bila kain dasar artikel sudah diisi."""
    fam = await leluhur(target_tpl_id, target_prod)
    boleh = fam["ids"] | {target_tpl_id}
    out: List[Dict[str, Any]] = []
    sudah: Set[tuple] = set()

    def tambah(t: Dict[str, Any]) -> None:
        key = (t["kind"], t["product_id"])
        if key not in sudah:
            sudah.add(key)
            out.append(t)

    for seq, apa, pid in items:
        p = prods.get(pid or "")
        if not p:
            continue
        lbl = label(p)
        if ketat and not stage_of(p):
            tambah(temuan("tanpa_tahap", seq, f"Langkah {seq}: {apa} {lbl} belum bertahap — lengkapi tahapnya di "
                                              "Master Produk.", pid))
        tid = p.get("template_id") or ""
        if tid and tid == target_tpl_id:
            continue
        if not tid:
            if fam["filled"] or ketat:
                tambah(temuan("tanpa_induk", seq, f"Langkah {seq}: {apa} {lbl} belum tertaut artikel (induk) — "
                                                  "keluarganya tidak bisa diperiksa.", pid))
            continue
        if not fam["filled"]:
            if ketat:
                tambah(temuan("tanpa_kain_dasar", 0, f"Kain dasar {artikel} belum diisi di Master Produk — keluarga "
                                                     "bahan tidak bisa diperiksa.", ""))
            continue
        if tid not in boleh:
            tambah(temuan("bukan_keluarga", seq, f"Langkah {seq}: {apa} {lbl} bukan kain dasar atau kain dasar "
                                                 f"pengganti terdaftar {artikel}. Bila memang sekeluarga, daftarkan "
                                                 "di Master Produk › Kain dasar.", pid))
    return out


def hasil_efektif(step: Dict[str, Any]) -> str:
    """Hasil satu langkah rute: isian hasil, atau bahannya sendiri bila tahap tidak mengubah kain (mis. screen)."""
    if step.get("output_product_id"):
        return step["output_product_id"]
    passthru = step.get("kind") == "makloon" and step.get("from_stage") and step.get("from_stage") == step.get("to_stage")
    return step.get("input_product_id", "") if passthru else ""


async def periksa_rute(template: Dict[str, Any], target_pid: str, steps: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Rute Produk — R11 bahan langkah n+1 = hasil langkah n; R12 bahan & hasil sekeluarga artikel (bila kain dasar
    diisi); R13 hasil langkah terakhir varian artikel ini. Langkah sudah dinormalkan `product_route_service.validate`."""
    tpl_id = template["id"]
    artikel = template.get("name") or tpl_id
    pids = [x for s in steps for x in (s.get("input_product_id"), s.get("output_product_id"))] + [target_pid]
    prods = await produk(pids)
    out: List[Dict[str, Any]] = []
    for a, b in zip(steps, steps[1:]):                                                              # R11
        a_out = hasil_efektif(a)
        if b.get("kind") == "makloon" and b.get("input_product_id") and a_out and b["input_product_id"] != a_out:
            out.append(temuan("rantai_putus", b["seq"],
                              f"Langkah {b['seq']}: bahan masuk {label(prods.get(b['input_product_id']))} tidak sama "
                              f"dengan hasil langkah {a['seq']} ({label(prods.get(a_out))}).",
                              b["input_product_id"]))
    last = steps[-1] if steps else {}
    last_out = prods.get(last.get("output_product_id") or "")                                      # R13
    if last_out and (last_out.get("template_id") or "") != tpl_id:
        out.append(temuan("hasil_bukan_artikel", last.get("seq", 0),
                          f"Langkah {last.get('seq')}: hasil {label(last_out)} bukan varian artikel ini ({artikel}).",
                          last_out["id"]))
    items = [(s["seq"], "bahan masuk", s.get("input_product_id")) for s in steps] + \
        [(s["seq"], "hasil", s.get("output_product_id")) for s in steps[:-1]]
    out += await cek_keluarga(tpl_id, prods.get(target_pid), items, prods, artikel=artikel, ketat=False)   # R12
    return out


def ringkas(msgs: List[str], n: int = 3) -> str:
    head = " ".join(msgs[:n])
    return head + (f" (+{len(msgs) - n} temuan lain)" if len(msgs) > n else "")
