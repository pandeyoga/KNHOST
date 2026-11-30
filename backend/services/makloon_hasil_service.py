"""G5-D (MK-5) — Aturan Hasil makloon: susut, sisa, dan yield per tahap, per artikel, per mitra, bertanggal.

Permintaan pemilik 29 Nov (tambahan 3): "soal maklon produksi pastikan rumus itu bisa di set dan bisa saja beda per
artikel dan supplier juga bisa beda". Keputusan O12-1: tabel per tahap sebagai dasar, kontrak mitra menimpa, hasil nyata
(rata-rata N bulan) tampil sebagai pembanding.

Bentuk data (`makloon_yield_rules`): SATU dokumen = SATU VERSI aturan untuk kunci (PT, tahap, artikel, mitra); artikel
dan mitra boleh kosong (= semua). Versi tidak pernah diubah sesudah dibuat — perubahan = versi baru dengan tanggal mulai
(`berlaku_dari`, tanggal buku WIB) yang tidak boleh mundur, jadi SPK yang sudah dibuat dan riwayat tidak bergeser. Versi
`aktif: false` mengakhiri aturan sejak tanggalnya. Versi yang belum berlaku boleh dibatalkan (beralasan). Pola sama
dengan nilai bertanggal Pusat Pengaturan (`config_resolver.nilai_pada`); koleksi sendiri karena lapisan registri tidak
mengenal mitra × artikel.

Pemakai: `makloon_order_service.resolve_hasil` (SPK baru, rencana mundur rute, pratinjau Wizard, perkiraan hasil jadi)
— satu penyelesai, urutan tingkat = pengaturan `makloon.urutan_sumber_hasil`.
"""
from __future__ import annotations

import datetime
from typing import Any, Dict, List, Optional

import domain_registry as dr
from core_utils import new_id, now_iso, parse_decimal
from db import db
from services import master_registry as mreg

COLL = "makloon_yield_rules"
#: Tingkat tabel, dari paling spesifik. Kontrak (`kontrak_artikel`, `kontrak`) dan `resep` disisipkan penyelesai.
TINGKAT_TABEL = ("mitra_artikel", "mitra_tahap", "artikel_tahap", "tahap")
LABEL_TINGKAT = {
    "kontrak_artikel": "kontrak mitra untuk artikel ini",
    "mitra_artikel": "aturan hasil mitra × artikel",
    "kontrak": "kontrak mitra",
    "mitra_tahap": "aturan hasil mitra",
    "artikel_tahap": "aturan hasil artikel",
    "tahap": "aturan hasil tahap",
    "resep": "resep proses",
}
_VISIBLE = ("", "all", None)
STAGE_SHORT = {"yarn": "Benang", "grey": "Greige", "pfd": "PFD", "pfp": "PFP", "finished": "Jadi"}


class AturanError(ValueError):
    """Pesan siap tampil — router memetakan ke 400."""


class AturanKonflik(ValueError):
    """Pesan siap tampil — router memetakan ke 409."""


def tingkat_dari(row: Dict[str, Any]) -> str:
    mitra, artikel = bool(row.get("makloon_id")), bool(row.get("artikel_id"))
    if mitra and artikel:
        return "mitra_artikel"
    if mitra:
        return "mitra_tahap"
    return "artikel_tahap" if artikel else "tahap"


def hari_ini() -> str:
    from services.book_date import tanggal_buku
    return tanggal_buku()


def _tanggal(v: Any) -> str:
    teks = str(v or "").strip()[:10]
    if not teks:
        return hari_ini()
    try:
        return datetime.date.fromisoformat(teks).isoformat()
    except ValueError as exc:
        raise AturanError("Tanggal mulai berlaku harus berbentuk TTTT-BB-HH.") from exc


def _persen(v: Any, nama: str, wajib: bool = False) -> Optional[float]:
    if v in (None, ""):
        if wajib:
            raise AturanError(f"{nama} wajib diisi (0 sampai 100 persen).")
        return None
    try:
        n = parse_decimal(v, 4)
    except ValueError as exc:
        raise AturanError(f"{nama} harus angka 0 sampai 100 persen.") from exc
    if n < 0 or n > 100:
        raise AturanError(f"{nama} harus 0 sampai 100 persen.")
    return n


async def _tahap(code: str, entity_id: str) -> Dict[str, Any]:
    meta = await mreg.stage_meta(code, entity_id) if code else {}
    if not meta or meta.get("kind") != "makloon" or meta.get("active") is False:
        raise AturanError(f"Tahap '{code or '-'}' tidak ada atau bukan tahap makloon di Master Tahapan Proses.")
    if meta.get("changes_stage") is False:
        raise AturanError(f"Tahap {meta.get('label') or code} tidak mengubah kain (qty keluar = qty masuk), jadi tidak "
                          "punya susut.")
    return meta


async def simpan_versi(payload: Dict[str, Any], *, entity_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Versi baru satu aturan. PT = PT sesi (bukan isi permintaan). Versi yang dibuat kemudian dengan tanggal mulai sama
    menggantikan versi sebelumnya pada tanggal itu (salah ketik bisa dibetulkan hari itu juga)."""
    if not entity_id or entity_id == "all":
        raise AturanError("Pilih satu PT di bilah atas sebelum mengatur aturan hasil.")
    meta = await _tahap(str(payload.get("stage_code") or "").strip().lower(), entity_id)
    artikel_id = str(payload.get("artikel_id") or "").strip()
    makloon_id = str(payload.get("makloon_id") or "").strip()
    artikel, mitra = {}, {}
    if artikel_id:
        artikel = await db.product_templates.find_one({"id": artikel_id}, {"_id": 0, "id": 1, "name": 1, "stage": 1})
        if not artikel:
            raise AturanError("Artikel tidak ditemukan di Master Produk.")
        hasil = dr.normalize_stage(meta.get("to_stage")) or ""
        tahap_art = dr.normalize_stage(artikel.get("stage")) or ""
        if hasil and tahap_art and tahap_art != hasil:
            raise AturanError(f"Artikel {artikel.get('name')} bertahap {STAGE_SHORT.get(tahap_art, tahap_art)}, padahal "
                              f"tahap {meta.get('label')} menghasilkan {STAGE_SHORT.get(hasil, hasil)}. Pilih artikel "
                              "hasil tahap ini.")
    if makloon_id:
        mitra = await db.makloons.find_one({"id": makloon_id, "entity_id": {"$in": [entity_id, *_VISIBLE]}},
                                           {"_id": 0, "id": 1, "name": 1, "process_types": 1})
        if not mitra:
            raise AturanError("Mitra makloon tidak ditemukan di PT ini.")
        pt = meta.get("process_type") or ""
        if pt and pt not in (mitra.get("process_types") or []):
            raise AturanError(f"{mitra.get('name')} tidak mengerjakan "
                              f"{dr.label_of('process_type', pt) or pt}. Pilih mitra yang mengerjakan tahap ini.")
    aktif = payload.get("aktif") is not False
    susut = _persen(payload.get("susut_pct"), "Susut", wajib=aktif)
    sisa = _persen(payload.get("sisa_pct"), "Barang sisa")
    yf = payload.get("yield_factor")
    yf = None if yf in (None, "", 0) else parse_decimal(yf, 6)
    alasan = str(payload.get("alasan") or "").strip()[:300]
    if yf is not None and (yf <= 0 or yf > 1000):
        raise AturanError("Hasil per satuan bahan harus lebih dari 0.")
    if yf is not None and len(alasan) < 5:
        raise AturanError("Hasil per satuan bahan menimpa rumus gramasi × lebar — tulis alasannya (paling sedikit 5 "
                          "huruf).")
    mulai = _tanggal(payload.get("berlaku_dari"))
    if mulai < hari_ini():
        raise AturanError("Aturan tidak bisa berlaku mundur: tanggal mulai paling cepat hari ini. SPK yang sudah dibuat "
                          "tetap memakai aturan pada tanggalnya.")
    who = (actor or {}).get("name", "")
    doc = {"id": new_id("myr"), "entity_id": entity_id, "stage_code": meta["value"],
           "stage_label": meta.get("label", ""), "process_type": meta.get("process_type", "") or "",
           "artikel_id": artikel_id, "artikel_nama": (artikel or {}).get("name", ""),
           "makloon_id": makloon_id, "makloon_name": (mitra or {}).get("name", ""),
           "susut_pct": susut if aktif else None, "sisa_pct": sisa if aktif else None,
           "yield_factor": yf if aktif else None, "alasan": alasan, "aktif": aktif, "berlaku_dari": mulai,
           "status": "active", "created_by": who, "created_by_id": (actor or {}).get("id", ""),
           "created_at": now_iso()}
    doc["tingkat"] = tingkat_dari(doc)
    await db[COLL].insert_one(dict(doc))
    return _publik(doc)


async def batalkan(rule_id: str, *, entity_ids: List[str], actor: Dict[str, Any], alasan: str) -> Dict[str, Any]:
    row = await db[COLL].find_one({"id": rule_id, "entity_id": {"$in": entity_ids}}, {"_id": 0})
    if not row:
        raise LookupError("Aturan hasil tidak ditemukan")
    alasan = str(alasan or "").strip()
    if len(alasan) < 5:
        raise AturanError("Tulis alasan pembatalan (paling sedikit 5 huruf).")
    if row.get("status") != "active":
        raise AturanKonflik("Versi aturan ini sudah dibatalkan.")
    if row["berlaku_dari"] <= hari_ini():
        raise AturanKonflik("Versi ini sudah berlaku dan mungkin sudah dipakai SPK. Untuk mengubah, buat versi baru "
                            "dengan tanggal mulai hari ini atau sesudahnya; untuk berhenti memakai, buat versi "
                            "'akhiri aturan'.")
    upd = {"status": "cancelled", "cancelled_by": (actor or {}).get("name", ""), "cancelled_at": now_iso(),
           "cancel_reason": alasan}
    res = await db[COLL].update_one({"id": rule_id, "status": "active"}, {"$set": upd})
    if not res.modified_count:
        raise AturanKonflik("Versi aturan ini sudah dibatalkan.")
    return _publik({**row, **upd})


def _publik(row: Dict[str, Any]) -> Dict[str, Any]:
    out = {k: v for k, v in row.items() if k != "_id"}
    out["tingkat"] = tingkat_dari(row)
    out["tingkat_label"] = LABEL_TINGKAT[out["tingkat"]]
    return out


def _terbaru(rows: List[Dict[str, Any]]) -> Dict[tuple, Dict[str, Any]]:
    """{(artikel, mitra): versi terbaru} — tanggal mulai, lalu waktu dibuat (versi kemudian pada tanggal sama menang)."""
    best: Dict[tuple, Dict[str, Any]] = {}
    for r in rows:
        k = (r.get("artikel_id") or "", r.get("makloon_id") or "")
        cur = best.get(k)
        if cur is None or (r["berlaku_dari"], r.get("created_at") or "") > (cur["berlaku_dari"],
                                                                             cur.get("created_at") or ""):
            best[k] = r
    return best


async def aturan_berlaku(entity_id: str, stage_code: str, artikel_id: str, makloon_id: str,
                         tanggal: str = "") -> Dict[str, Dict[str, Any]]:
    """{tingkat: versi} yang berlaku pada `tanggal` (kosong = hari ini) untuk satu langkah: tahap × artikel hasil ×
    mitra. Tingkat yang versi terbarunya `aktif: false` (diakhiri) tidak dikembalikan. Satu kueri."""
    if not entity_id or not stage_code:
        return {}
    day = _tanggal(tanggal)
    q = {"entity_id": entity_id, "stage_code": stage_code, "status": "active", "berlaku_dari": {"$lte": day},
         "artikel_id": {"$in": sorted({artikel_id or "", ""})}, "makloon_id": {"$in": sorted({makloon_id or "", ""})}}
    rows = [r async for r in db[COLL].find(q, {"_id": 0})]
    return {tingkat_dari(r): _publik(r) for r in _terbaru(rows).values() if r.get("aktif") is not False}


def _status_berlaku(r: Dict[str, Any], berlaku_ids: set, day: str) -> str:
    if r.get("status") == "cancelled":
        return "dibatalkan"
    if r["berlaku_dari"] > day:
        return "mendatang"
    if r["id"] in berlaku_ids:
        return "berlaku" if r.get("aktif") is not False else "diakhiri"
    return "digantikan"


async def daftar(query: Dict[str, Any], *, tanggal: str = "", stage_code: str = "", artikel_id: str = "",
                 makloon_id: str = "", q: str = "", semua_versi: bool = False, page: int = 1,
                 page_size: int = 50) -> Dict[str, Any]:
    """Daftar aturan dalam cakupan `query` (saringan PT dari router). Bawaan: versi yang berlaku pada `tanggal` + versi
    mendatang; `semua_versi` = juga yang digantikan/dibatalkan. Berhalaman dengan jumlah total."""
    day = _tanggal(tanggal)
    flt = dict(query or {})
    if stage_code:
        flt["stage_code"] = stage_code
    if artikel_id:
        flt["artikel_id"] = artikel_id
    if makloon_id:
        flt["makloon_id"] = makloon_id
    rows = [r async for r in db[COLL].find(flt, {"_id": 0})]
    per_kunci: Dict[tuple, List[Dict[str, Any]]] = {}
    for r in rows:
        per_kunci.setdefault((r["entity_id"], r["stage_code"], r.get("artikel_id") or "", r.get("makloon_id") or ""),
                             []).append(r)
    berlaku_ids = set()
    for vs in per_kunci.values():
        aktif = [v for v in vs if v.get("status") == "active" and v["berlaku_dari"] <= day]
        best = _terbaru(aktif)
        berlaku_ids |= {v["id"] for v in best.values()}
    out = []
    teks = (q or "").strip().lower()
    for r in rows:
        st = _status_berlaku(r, berlaku_ids, day)
        if not semua_versi and st not in ("berlaku", "mendatang"):
            continue
        if teks and not any(teks in str(r.get(k) or "").lower()
                            for k in ("stage_label", "artikel_nama", "makloon_name", "alasan")):
            continue
        out.append({**_publik(r), "status_berlaku": st})
    urut_tingkat = {t: i for i, t in enumerate(TINGKAT_TABEL)}
    out.sort(key=lambda r: (r.get("stage_label") or "", urut_tingkat[r["tingkat"]], r.get("artikel_nama") or "",
                            r.get("makloon_name") or "", r["berlaku_dari"], r.get("created_at") or ""))
    size = max(1, min(int(page_size or 50), 200))
    pg = max(1, int(page or 1))
    halaman = out[(pg - 1) * size: pg * size]
    await pasang_pembanding(halaman)
    return {"items": halaman, "total": len(out), "page": pg, "page_size": size,
            "hari_ini": hari_ini(), "tanggal": day}


async def pasang_pembanding(rows: List[Dict[str, Any]]) -> None:
    """Pasang `pembanding` (hasil nyata N bulan, O12-1) ke tiap baris aturan — satu hitungan realisasi per PT."""
    per_pt: Dict[str, List[Dict[str, Any]]] = {}
    for eid in sorted({r["entity_id"] for r in rows}):
        per_pt[eid] = (await realisasi([eid]))["items"]
    for r in rows:
        r["pembanding"] = pembanding(r, per_pt.get(r["entity_id"], []))


async def riwayat(entity_id: str, stage_code: str, artikel_id: str = "", makloon_id: str = "") -> Dict[str, Any]:
    """Semua versi satu kunci aturan, terbaru dulu."""
    rows = [r async for r in db[COLL].find({"entity_id": entity_id, "stage_code": stage_code,
                                            "artikel_id": artikel_id or "", "makloon_id": makloon_id or ""},
                                           {"_id": 0})]
    day = hari_ini()
    aktif = [v for v in rows if v.get("status") == "active" and v["berlaku_dari"] <= day]
    berlaku_ids = {v["id"] for v in _terbaru(aktif).values()}
    rows.sort(key=lambda r: (r["berlaku_dari"], r.get("created_at") or ""), reverse=True)
    return {"items": [{**_publik(r), "status_berlaku": _status_berlaku(r, berlaku_ids, day)} for r in rows]}


# ─── Hasil nyata (pembanding O12-1; N12-05 / N10-07 per satuan) ───────────────────────────────────────────────────────

K_JENDELA = "makloon.realisasi_jendela_bulan"
#: Metode estimasi yang berbentuk hasil = dasar × (1 − susut) — hanya ini yang bisa dibalik menjadi "susut nyata".
METODE_BERSUSUT = ("gsm", "yard_per_kg", "same_unit", "yield_override")


async def jendela_bulan(entity_id: str) -> int:
    """Jendela hasil nyata (bulan) PT. Galat baca → bawaan registri (KF-06)."""
    from services import config_resolver
    import config_registry
    try:
        v = await config_resolver.value_of(K_JENDELA, {"entity_id": entity_id or ""})
    except Exception:  # noqa: BLE001
        v = config_registry.require(K_JENDELA)["default"]
    try:
        return max(1, int(v))
    except (TypeError, ValueError):
        return int(config_registry.require(K_JENDELA)["default"])


def mundur_bulan(day: str, n: int) -> str:
    d = datetime.date.fromisoformat(day)
    y, m = divmod(d.month - 1 - int(n), 12)
    y, m = d.year + y, m + 1
    import calendar
    return datetime.date(y, m, min(d.day, calendar.monthrange(y, m)[1])).isoformat()


def susut_nyata_langkah(s: Dict[str, Any]) -> Optional[Dict[str, float]]:
    """Satu langkah diterima → {bahan, hasil, kotor, estimasi} atau None bila tidak bisa dibandingkan. `kotor` = hasil
    tanpa susut = estimasi ÷ (1 − susut rencana); susut nyata = 1 − hasil ÷ kotor."""
    if s.get("status") != "received" or s.get("changes_stage") is False:
        return None
    est = s.get("estimate") or {}
    if est.get("method") not in METODE_BERSUSUT:
        return None
    hasil, exp = parse_decimal(s.get("actual_output_qty")), parse_decimal(s.get("expected_output_qty"))
    susut = parse_decimal(s.get("shrinkage_pct", s.get("waste_pct")))
    if hasil <= 0 or exp <= 0 or susut >= 100:
        return None
    return {"bahan": parse_decimal(s.get("input_qty")), "hasil": hasil, "kotor": exp / (1 - susut / 100.0),
            "estimasi": exp}


async def realisasi(entity_ids: List[str], *, bulan: Optional[int] = None, stage_code: str = "", artikel_id: str = "",
                    makloon_id: str = "", sampai: str = "") -> Dict[str, Any]:
    """Hasil nyata langkah makloon yang DITERIMA dalam `bulan` terakhir (bawaan pengaturan PT pertama), per (PT, tahap,
    artikel barang hasil, mitra, satuan hasil): jumlah langkah, Σ bahan, Σ hasil, susut rencana & nyata berbobot.
    Satuan tidak pernah dicampur (N12-05)."""
    from services.book_date import tanggal_buku
    ids = [e for e in dict.fromkeys(entity_ids or []) if e]
    if not ids:
        return {"items": [], "bulan": 0, "dari": "", "sampai": ""}
    n = bulan if bulan else await jendela_bulan(ids[0])
    akhir = sampai or hari_ini()
    awal = mundur_bulan(akhir, n)
    q: Dict[str, Any] = {"entity_id": {"$in": ids}, "steps.status": "received"}
    calon: List[tuple] = []
    async for o in db.makloon_orders.find(q, {"_id": 0, "entity_id": 1, "steps": 1}):
        for s in o.get("steps") or []:
            if stage_code and s.get("stage_code") != stage_code:
                continue
            if makloon_id and s.get("makloon_id") != makloon_id:
                continue
            try:
                tgl = tanggal_buku(s.get("received_at")) if s.get("received_at") else ""
            except ValueError:
                tgl = ""
            if not tgl or tgl < awal or tgl > akhir:
                continue
            nilai = susut_nyata_langkah(s)
            if nilai:
                calon.append((o["entity_id"], s, nilai))
    pids = sorted({s.get("output_product_id") for _e, s, _n in calon if s.get("output_product_id")})
    tpl = {p["id"]: p.get("template_id") or "" async for p in db.products.find(
        {"id": {"$in": pids}}, {"_id": 0, "id": 1, "template_id": 1})} if pids else {}
    per: Dict[tuple, Dict[str, Any]] = {}
    for eid, s, nilai in calon:
        art = tpl.get(s.get("output_product_id") or "", "")
        if artikel_id and art != artikel_id:
            continue
        k = (eid, s.get("stage_code") or "", art, s.get("makloon_id") or "", s.get("output_unit") or "")
        g = per.setdefault(k, {"entity_id": eid, "stage_code": k[1], "stage_label": s.get("stage_label") or "",
                               "artikel_id": art, "makloon_id": k[3], "makloon_name": s.get("makloon_name") or "",
                               "satuan_bahan": s.get("input_unit") or "", "satuan": k[4], "langkah": 0,
                               "bahan": 0.0, "hasil": 0.0, "kotor": 0.0, "estimasi": 0.0})
        g["langkah"] += 1
        for f in ("bahan", "hasil", "kotor", "estimasi"):
            g[f] += nilai[f]
    nama = {}
    arts = sorted({g["artikel_id"] for g in per.values() if g["artikel_id"]})
    if arts:
        nama = {t["id"]: t.get("name") or "" async for t in db.product_templates.find(
            {"id": {"$in": arts}}, {"_id": 0, "id": 1, "name": 1})}
    out = []
    for g in per.values():
        g["artikel_nama"] = nama.get(g["artikel_id"], "")
        g["susut_rencana_pct"] = round((1 - g["estimasi"] / g["kotor"]) * 100, 2) if g["kotor"] else None
        g["susut_nyata_pct"] = round((1 - g["hasil"] / g["kotor"]) * 100, 2) if g["kotor"] else None
        for f in ("bahan", "hasil", "kotor", "estimasi"):
            g[f] = round(g[f], 3)
        out.append(g)
    out.sort(key=lambda g: (g["stage_label"], g["artikel_nama"], g["makloon_name"], g["satuan"]))
    return {"items": out, "bulan": n, "dari": awal, "sampai": akhir}


def pembanding(rule: Dict[str, Any], rows: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Hasil nyata yang cocok dengan satu aturan (tahap sama; artikel/mitra aturan kosong = semua) — gabungan berbobot
    per satuan hasil. None bila belum ada langkah diterima; `per_satuan` bila satuannya lebih dari satu."""
    cocok = [g for g in rows if g["stage_code"] == rule.get("stage_code")
             and (not rule.get("artikel_id") or g["artikel_id"] == rule["artikel_id"])
             and (not rule.get("makloon_id") or g["makloon_id"] == rule["makloon_id"])
             and g["entity_id"] == rule.get("entity_id", g["entity_id"])]
    if not cocok:
        return None
    per: Dict[str, Dict[str, float]] = {}
    for g in cocok:
        a = per.setdefault(g["satuan"], {"langkah": 0, "hasil": 0.0, "kotor": 0.0})
        a["langkah"] += g["langkah"]
        a["hasil"] += g["hasil"]
        a["kotor"] += g["kotor"]
    satuan = [{"satuan": u, "langkah": a["langkah"],
               "susut_nyata_pct": round((1 - a["hasil"] / a["kotor"]) * 100, 2) if a["kotor"] else None}
              for u, a in sorted(per.items())]
    utama = satuan[0] if len(satuan) == 1 else None
    return {"langkah": sum(x["langkah"] for x in satuan), "susut_nyata_pct": (utama or {}).get("susut_nyata_pct"),
            "satuan": (utama or {}).get("satuan", ""), "per_satuan": satuan}
