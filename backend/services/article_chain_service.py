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


async def leluhur(template_id: str, product: Optional[Dict[str, Any]] = None, *,
                  dengan_putus: bool = False) -> Dict[str, Any]:
    """Keluarga ke atas satu artikel: kain dasar utama + kain dasar pengganti, transitif (O11-1, O11-2).

    Kain dasar utama varian (`products.base_fabric_template_id`) menimpa milik induk — sama dengan
    `product_variant_service` yang mewariskannya; kain dasar pengganti selalu dari induk (satu sumber). → `{"ids": set,
    "filled": bool}`; `filled` = artikel ini sendiri punya kain dasar atau pengganti (bila tidak, keluarganya belum
    bisa diperiksa — data belum lengkap). G2-fix (tinjauan akhir makloon Minor 1) — `dengan_putus=True` menambah `putus` = induk
    tingkat antara di keluarga itu yang kain dasarnya belum diisi (selain benang): rantai terputus di sana, jadi bahan
    bertahap lebih awal dari induk itu belum bisa diperiksa (`{"id", "name", "stage"}`)."""
    tpl = (await _induk([template_id])).get(template_id) or {}
    main = str((product or {}).get("base_fabric_template_id") or tpl.get("base_fabric_template_id") or "").strip()
    first = ([main] if main else []) + [i for i in _ids(tpl.get("base_fabric_alt_template_ids")) if i != main]
    seen: Set[str] = set()
    putus: List[Dict[str, Any]] = []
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
            naik = ([r["base_fabric_template_id"]] if r.get("base_fabric_template_id") else []) \
                + _ids(r.get("base_fabric_alt_template_ids"))
            tahap = dr.normalize_stage(r.get("stage")) or ""
            if r and not naik and tahap != "yarn":
                putus.append({"id": i, "name": r.get("name") or i, "stage": tahap})
            nxt += naik
        frontier = nxt
    out: Dict[str, Any] = {"ids": seen, "filled": bool(first)}
    if dengan_putus:
        out["putus"] = putus
    return out


#: Urutan tahap rantai (benang → greige → PFD/PFP → jadi) — untuk menilai apakah bahan bisa berada di atas titik putus.
_URUT_TAHAP = {"yarn": 0, "grey": 1, "pfd": 2, "pfp": 2, "finished": 3}


def _di_atas_putus(prod: Dict[str, Any], putus: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Induk antara tanpa kain dasar yang MUNGKIN menjadi turunan bahan `prod` (tahap bahan lebih awal dari tahap induk
    itu, atau bahan tanpa tahap) — keluarganya belum bisa dinilai. None bila tidak ada."""
    t = _URUT_TAHAP.get(stage_of(prod))
    for x in putus:
        u = _URUT_TAHAP.get(x.get("stage") or "")
        if t is None or u is None or t < u:
            return x
    return None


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
    fam = await leluhur(target_tpl_id, target_prod, dengan_putus=True)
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
            antara = _di_atas_putus(p, fam.get("putus") or [])
            if antara:   # G2-fix (makloon Minor 1) — data belum lengkap di tingkat antara, bukan penyimpangan
                if ketat:
                    tambah(temuan("tanpa_kain_dasar", seq, f"Langkah {seq}: {apa} {lbl} belum bisa diperiksa — kain "
                                                           f"dasar {antara['name']} belum diisi di Master Produk › Kain "
                                                           f"dasar (rantai {artikel} terputus di situ).", pid))
                continue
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


async def rute_artikel(product: Dict[str, Any], entity_id: str) -> List[Dict[str, Any]]:
    """Rute aktif yang berlaku untuk satu varian di PT: rute artikel + rute khusus varian itu (utama lebih dulu)."""
    if not product or not product.get("template_id") or not entity_id:
        return []
    rows = await db.product_routes.find(
        {"entity_id": entity_id, "template_id": product["template_id"], "status": "active",
         "product_id": {"$in": ["", product.get("id", "")]}}, {"_id": 0}).to_list(200)
    return sorted(rows, key=lambda r: (not r.get("is_primary"), not r.get("product_id"), r.get("created_at") or ""))


def urutan_tahap(route: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [s for s in route.get("steps") or [] if s.get("kind") == "makloon"]


def _ekor(rute: List[str], spk: List[str]) -> bool:
    """SPK mengikuti rute bila urutan tahapnya = ekor urutan tahap rute (SPK boleh mulai dari tengah, mis. dari greige
    atau PFD yang sudah di stok; selalu berakhir di barang artikel ini)."""
    return bool(spk) and len(spk) <= len(rute) and rute[len(rute) - len(spk):] == spk


def _teks_tahap(langkah: List[Dict[str, Any]]) -> str:
    return " → ".join(s.get("stage_label") or s.get("stage_code") or s.get("process_type") or "?" for s in langkah)


async def periksa_spk(steps: List[Dict[str, Any]], *, final_pid: str, entity_id: str,
                      route_id: str = "") -> Dict[str, Any]:
    """SPK makloon — identitas artikel (O11-1/O11-2) + ikut rute terdaftar (O11-3) + data belum lengkap (O11-4).

    `steps` = langkah SPK yang sudah dibangun `create_makloon_order` (atau dinormalkan pratinjau): `seq`, `stage_code`,
    `stage_label`, `input_product_id`, `output_product_id`, `makloon_id`, `makloon_name`. → `{findings, info, route,
    artikel}`; `findings` = temuan data (`DATA`) dan penyimpangan (`MENYIMPANG`); `info` = keterangan (`INFO`)."""
    pids = [final_pid] + [x for s in steps for x in (s.get("input_product_id"), s.get("output_product_id"))]
    prods = await produk(pids)
    final = prods.get(final_pid) or {}
    tpl_id = final.get("template_id") or ""
    tpl = (await _induk([tpl_id])).get(tpl_id) or {}
    artikel = tpl.get("name") or label(final)
    last_seq = int((steps[-1] if steps else {}).get("seq") or len(steps))
    items = [(s.get("seq"), "bahan masuk", s.get("input_product_id")) for s in steps] + \
        [(s.get("seq"), "hasil", s.get("output_product_id")) for s in steps[:-1]] + [(last_seq, "hasil", final_pid)]
    findings: List[Dict[str, Any]] = []
    info: List[Dict[str, Any]] = []
    matched: Optional[Dict[str, Any]] = None
    if tpl_id:
        findings += await cek_keluarga(tpl_id, final, items, prods, artikel=artikel, ketat=True)
        routes = await rute_artikel(final, entity_id)
        if not routes:
            findings.append(temuan("tanpa_rute", 0, f"{artikel} belum punya rute di PT ini — buat di Master Produk › "
                                                    "Rute supaya SPK bisa diperiksa.", final_pid))
        else:
            spk_codes = [s.get("stage_code") or "" for s in steps]
            cocok = [r for r in routes if _ekor([x.get("stage_code") or "" for x in urutan_tahap(r)], spk_codes)]
            if not cocok:
                daftar = "; ".join(f"{r.get('name')}: {_teks_tahap(urutan_tahap(r)) or 'tanpa langkah makloon'}"
                                   for r in routes[:3])
                findings.append(temuan("beda_rute", 0, f"Urutan tahap SPK ({_teks_tahap(steps)}) tidak sama dengan "
                                                       f"rute terdaftar {artikel} ({daftar}).", final_pid))
            else:
                matched = next((r for r in cocok if route_id and r["id"] == route_id), None) or cocok[0]
                rs = urutan_tahap(matched)
                for s, r_s in zip(steps, rs[len(rs) - len(steps):]):
                    if r_s.get("partner_id") and s.get("makloon_id") and r_s["partner_id"] != s["makloon_id"]:
                        info.append(temuan("mitra_beda", s.get("seq"),
                                           f"Langkah {s.get('seq')}: mitra {s.get('makloon_name') or s['makloon_id']}, "
                                           f"rute menyebut {r_s.get('partner_name') or r_s['partner_id']}."))
    else:
        findings.append(temuan("tanpa_induk", last_seq, f"Hasil {label(final)} belum tertaut artikel (induk) — "
                                                        "keluarga dan rutenya tidak bisa diperiksa.", final_pid))
    return {"findings": findings, "info": info, "artikel": artikel,
            "route": ({"id": matched["id"], "name": matched.get("name", ""), "is_primary": bool(matched.get("is_primary"))}
                      if matched else None)}


def ringkas(msgs: List[str], n: int = 3) -> str:
    head = " ".join(msgs[:n])
    return head + (f" (+{len(msgs) - n} temuan lain)" if len(msgs) > n else "")


# ─── O11-4 — daftar "Data rantai artikel" untuk MD (Master Produk › Alat data master) ─────────────────────────────
GAPS = {"tanpa_tahap": "Produk tanpa tahap", "tanpa_kain_dasar": "Artikel makloon tanpa kain dasar",
        "tanpa_rute": "Artikel makloon tanpa rute", "rute_tidak_sesuai": "Rute tidak sesuai kain dasar"}
_TAHAP_LANJUT = ("grey", "pfd", "pfp", "finished")
_AKTIF = {"status": {"$nin": ["archived", "inactive"]}}


def _cari(q: str, fields: Iterable[str]) -> Dict[str, Any]:
    import re
    if not (q or "").strip():
        return {}
    rx = {"$regex": re.escape(q.strip()), "$options": "i"}
    return {"$or": [{f: rx} for f in fields]}


async def _artikel_makloon(entity_id: str) -> Dict[str, List[str]]:
    """Induk yang dibuat lewat makloon di PT ini → alasan: rute makloon aktif, SPK (hasil akhir), sumber restock."""
    out: Dict[str, List[str]] = {}
    async for r in db.product_routes.find({"entity_id": entity_id, "status": "active", "steps.kind": "makloon"},
                                          {"_id": 0, "template_id": 1}):
        out.setdefault(r["template_id"], []).append("rute makloon")
    pids = [p for p in await db.makloon_orders.distinct("final_output_product_id", {"entity_id": entity_id}) if p]
    if pids:
        async for p in db.products.find({"id": {"$in": pids}}, {"_id": 0, "template_id": 1}):
            if p.get("template_id"):
                out.setdefault(p["template_id"], []).append("SPK makloon")
    async for t in db.product_templates.find({"restock_source.mode": {"$in": ["makloon", "both"]}},
                                             {"_id": 0, "id": 1}):
        out.setdefault(t["id"], []).append("sumber restock makloon")
    return {k: sorted(set(v)) for k, v in out.items()}


async def _dengan_leluhur(makloon: Dict[str, List[str]]) -> Dict[str, List[str]]:
    """G2-fix (tinjauan akhir makloon Minor 1) — artikel makloon + induk-induk kain dasarnya (tingkat antara: greige yang
    hanya lahir di dalam SPK berlangkah bukan "artikel makloon", tetapi kain dasarnya yang kosong memutus rantai artikel
    di atasnya). Alasan induk antara = "kain dasar <artikel>"."""
    out = {k: list(v) for k, v in makloon.items()}
    induk = await _induk(makloon)
    for tid in sorted(makloon):
        nama = (induk.get(tid) or {}).get("name") or tid
        for anc in sorted((await leluhur(tid))["ids"]):
            if anc not in makloon:
                out.setdefault(anc, []).append(f"kain dasar {nama}")
    return {k: sorted(set(v)) for k, v in out.items()}


async def _baris_gap(kind: str, entity_id: str, q: str) -> List[Dict[str, Any]]:
    if kind == "tanpa_tahap":
        flt = {"$and": [_AKTIF, {"$or": [{"stage": {"$exists": False}}, {"stage": {"$in": ["", None]}}]}]
               + ([_cari(q, ("sku", "name"))] if q else [])}
        rows = await db.products.find(flt, {"_id": 0, "id": 1, "sku": 1, "name": 1, "template_id": 1}) \
            .sort("sku", 1).to_list(None)
        tpls = await _induk(r.get("template_id") for r in rows)
        return [{"product_id": r["id"], "sku": r.get("sku", ""), "name": r.get("name", ""),
                 "template_id": r.get("template_id", ""),
                 "template_name": (tpls.get(r.get("template_id") or "") or {}).get("name", "")} for r in rows]
    makloon = await _artikel_makloon(entity_id)
    if kind == "tanpa_kain_dasar":
        makloon = await _dengan_leluhur(makloon)
    if kind in ("tanpa_kain_dasar", "tanpa_rute"):
        syarat: List[Dict[str, Any]] = [_AKTIF, {"id": {"$in": sorted(makloon)}},
                                        {"stage": {"$in": list(_TAHAP_LANJUT)}}] + ([_cari(q, ("name", "sku_prefix"))]
                                                                                    if q else [])
        if kind == "tanpa_kain_dasar":
            syarat += [{"$or": [{"base_fabric_template_id": {"$exists": False}},
                                {"base_fabric_template_id": {"$in": ["", None]}}]},
                       {"$or": [{"base_fabric_alt_template_ids": {"$exists": False}},
                                {"base_fabric_alt_template_ids": {"$size": 0}}]}]
        else:
            punya = await db.product_routes.distinct("template_id", {"entity_id": entity_id, "status": "active"})
            syarat.append({"id": {"$nin": punya}})
        rows = await db.product_templates.find({"$and": syarat}, {"_id": 0, "id": 1, "name": 1, "sku_prefix": 1,
                                                                  "stage": 1}).sort("name", 1).to_list(None)
        return [{"template_id": r["id"], "name": r.get("name", ""), "sku_prefix": r.get("sku_prefix", ""),
                 "stage": r.get("stage", ""), "alasan": ", ".join(makloon.get(r["id"]) or [])} for r in rows]
    # rute_tidak_sesuai — aturan rute R11–R13 dijalankan ulang pada rute yang tersimpan (mis. dibuat saat mode `off`).
    routes = await db.product_routes.find({"entity_id": entity_id, "status": "active"}, {"_id": 0}).to_list(None)
    tpls = await _induk(r.get("template_id") for r in routes)
    out = []
    for r in routes:
        tpl = tpls.get(r.get("template_id") or "")
        if not tpl:
            continue
        if q and q.strip().lower() not in f"{tpl.get('name', '')} {r.get('name', '')}".lower():
            continue
        msgs = [t["message"] for t in await periksa_rute(tpl, r.get("product_id") or "", r.get("steps") or [])]
        if msgs:
            out.append({"route_id": r["id"], "route_name": r.get("name", ""), "template_id": tpl["id"],
                        "name": tpl.get("name", ""), "is_primary": bool(r.get("is_primary")), "messages": msgs})
    return sorted(out, key=lambda x: (x["name"], x["route_name"]))


async def data_belum_lengkap(entity_id: str, *, kind: str = "tanpa_tahap", q: str = "", limit: int = 50,
                             offset: int = 0) -> Dict[str, Any]:
    """Empat daftar data rantai yang belum lengkap di PT ini (O11-4); satu daftar dikembalikan berhalaman, jumlah
    keempatnya untuk saringan. Tanpa nominal."""
    if kind not in GAPS:
        raise ValueError("Jenis daftar tidak dikenal. Pilih: " + ", ".join(GAPS.values()) + ".")
    counts = {k: len(await _baris_gap(k, entity_id, "")) for k in GAPS}
    rows = await _baris_gap(kind, entity_id, q)
    limit = max(1, min(int(limit or 50), 500))
    offset = max(0, int(offset or 0))
    return {"kinds": [{"kind": k, "label": v, "count": counts[k]} for k, v in GAPS.items()], "kind": kind,
            "label": GAPS[kind], "total": len(rows), "offset": offset, "limit": limit,
            "items": rows[offset:offset + limit], "mode": await mode(entity_id)}
