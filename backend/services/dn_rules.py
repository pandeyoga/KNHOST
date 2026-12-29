"""GRN Fase 4 — aturan murni pembacaan surat jalan (§4.8): angka, qty declared, nomor PO, pencocokan baris, total.

Semua fungsi di sini MURNI (tanpa DB/IO) supaya bisa diuji unit dengan JSON `read` dari Lampiran C.
"""
import itertools
import re
from difflib import SequenceMatcher
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

UNIT_OF = {"m": "meter", "yd": "yard", "kg": "kg", "roll": "roll", "pcs": "pcs", "bal": "bal"}
COUNT_UNITS = {"roll", "pcs", "bal"}


def parse_doc_number(text: Optional[str], locale_hint: str = "unknown") -> Dict[str, Any]:
    """"1.250" → ambigu [1250, 1.25]; "2,186.00" → 2186; "19,00" → 19. locale_hint: id (koma desimal) | en | unknown.

    KN-E12 — hanya TOKEN angka yang dibaca (titik di "Yds." bukan pemisah), ",-" rupiah = bilangan bulat,
    rentang/lebih dari satu angka ("20-25") → ambigu, dan fungsi ini TIDAK PERNAH melempar galat."""
    tokens = re.findall(r"(?<![\d.,])-?\d(?:[\d.,]*\d)?(?:[.,]-+)?", str(text or ""))
    if not tokens:
        return {"value": None, "candidates": [], "ambiguous": False}
    if len(tokens) > 1:
        cands = [c for t in tokens for c in parse_doc_number(t.lstrip("-"), locale_hint)["candidates"]]
        return {"value": None, "candidates": cands, "ambiguous": True}
    s = tokens[0]
    if re.search(r"[.,]-+$", s):   # "1.000,-" → 1000 (penanda rupiah tanpa sen)
        s = re.sub(r"[.,]-+$", "", s).replace(".", "").replace(",", "")

    def f(x: str) -> float:
        try:
            return float(x) if x not in ("", "-") else 0.0
        except ValueError:
            return 0.0
    if "." in s and "," in s:
        dec = "." if s.rfind(".") > s.rfind(",") else ","
        th = "," if dec == "." else "."
        v = f(s.replace(th, "").replace(dec, "."))
        return {"value": v, "candidates": [v], "ambiguous": False}
    sep = "." if "." in s else "," if "," in s else ""
    if not sep:
        v = f(s)
        return {"value": v, "candidates": [v], "ambiguous": False}
    if s.count(sep) > 1:
        v = f(s.replace(sep, ""))
        return {"value": v, "candidates": [v], "ambiguous": False}
    head, tail = s.split(sep)
    if len(tail) == 3 and head.strip("-"):
        thousands, decimal = f(head + tail), f(f"{head}.{tail}")
        if locale_hint in ("id", "en"):
            dec_sep = "," if locale_hint == "id" else "."
            v = decimal if sep == dec_sep else thousands
            return {"value": v, "candidates": [thousands, decimal], "ambiguous": False}
        return {"value": None, "candidates": [thousands, decimal], "ambiguous": True}
    v = f(f"{head}.{tail}")
    return {"value": v, "candidates": [v], "ambiguous": False}


def resolve_by_total(candidate_lists: Sequence[Sequence[float]], total: Optional[float],
                     tol: float = 0.01) -> Optional[List[float]]:
    """Pilih satu kandidat per baris yang jumlahnya = total tercetak. Tepat satu kombinasi → itu; selain itu None."""
    if total is None or not candidate_lists or any(not c for c in candidate_lists):
        return None
    combos = 1
    for c in candidate_lists:
        combos *= len(set(c))
    if combos > 4096:
        return None
    hits = {tuple(p) for p in itertools.product(*[sorted(set(c)) for c in candidate_lists]) if abs(sum(p) - total) <= tol}
    return list(next(iter(hits))) if len(hits) == 1 else None


def qty_status(q: Dict[str, Any], parsed: Dict[str, Any]) -> str:
    if q.get("role") == "unclear":
        return "unclear"
    if parsed["ambiguous"]:
        return "ambiguous"
    if parsed["value"] is None:
        return "empty"
    if q.get("qty") is not None and abs(float(q["qty"]) - parsed["value"]) > 0.005:
        return "mismatch"
    return "ok"


def _row_total(qs: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """SJ yang merinci panjang per roll dalam satu baris (116 · 123 · … · Tot 2131): pilih angka yang = jumlah sisanya."""
    if len(qs) < 3:
        return None
    for q in qs:
        rest = sum(float(x["value"]) for x in qs if x is not q)
        if abs(rest - float(q["value"])) <= max(0.05, 0.005 * float(q["value"])):
            return q
    return None


def pick_declared(quantities: Iterable[Dict[str, Any]], target_unit: str = "") -> Dict[str, Any]:
    """Qty declared dari `read.quantities[]` (tiap item sudah punya `value` & `status`). Greige & unclear tak pernah dipilih."""
    out: Dict[str, Any] = {"qty": None, "unit": "", "rolls": None, "weight_kg": None, "weight_basis": None,
                           "qty_parse": "ok", "alt_lengths": []}
    usable = [q for q in quantities if q.get("role") not in ("greige_length", "greige_weight", "unclear")]
    if any(q.get("status") in ("ambiguous", "mismatch") for q in usable):
        out["qty_parse"] = next(q["status"] for q in usable if q.get("status") in ("ambiguous", "mismatch"))
    ok = [q for q in usable if q.get("status") == "ok" and q.get("value") is not None]
    for q in ok:
        unit = UNIT_OF.get(q.get("unit") or "", q.get("unit") or "")
        if q["role"] == "delivered_count" and (unit in COUNT_UNITS or not unit):
            out["rolls"] = int(round(q["value"]))
        elif q["role"] == "delivered_weight" and out["weight_kg"] is None:
            out["weight_kg"], out["weight_basis"] = q["value"], q.get("weight_basis") or "unknown"
    lengths = [q for q in ok if q["role"] == "delivered_length"]
    weights = [q for q in ok if q["role"] == "delivered_weight"]
    same = [q for q in lengths + weights if UNIT_OF.get(q.get("unit") or "", "") == target_unit]
    cands = same or lengths or []
    pick = [_row_total(cands) or cands[0]] if cands else []
    if pick:
        out["qty"], out["unit"] = pick[0]["value"], UNIT_OF.get(pick[0].get("unit") or "", pick[0].get("unit") or "")
        out["alt_lengths"] = [{"qty": q["value"], "unit": UNIT_OF.get(q.get("unit") or "", "")} for q in lengths + weights
                              if q is not pick[0]]
    elif not target_unit and weights:
        out["qty"], out["unit"] = weights[0]["value"], "kg"
    return out


DEFAULT_PO_PATTERNS = [r"(?P<core>\d{3,5})/(CST|SCB)/\d{4}", r"[A-Z]+/PO-(?P<core>\d+)"]


def valid_pattern(p: Any) -> bool:
    """FIX-3a (B3b FRM-19) — pola regex dari setelan bisa rusak (data lama): dicek sebelum dipakai."""
    try:
        re.compile(str(p))
        return bool(str(p).strip())
    except re.error:
        return False


def po_cores(texts: Iterable[Optional[str]], patterns: Sequence[str]) -> List[str]:
    """Inti nomor PO klien dari teks bebas (grup bernama `core`); nomor milik supplier tidak cocok pola → diabaikan."""
    out: List[str] = []
    for t in texts:
        for p in patterns:
            if not valid_pattern(p):   # FIX-3a — pola rusak dilewati, bukan galat 500
                continue
            for m in re.finditer(p, str(t or ""), flags=re.I):
                core = (m.groupdict().get("core") or "").lstrip("0")
                if core and core not in out:
                    out.append(core)
    return out


def match_po(texts: Sequence[Optional[str]], open_pos: Sequence[Dict[str, Any]], patterns: Sequence[str]) -> Dict[str, Any]:
    """po_number persis → legacy_number persis → core unik → none. Tidak pernah memilih bila kandidat > 1."""
    norm = lambda s: re.sub(r"\s+", "", str(s or "")).upper()  # noqa: E731
    # Dua bentuk teks: tanpa spasi ("PO - 12" → "PO-12") dan spasi → pemisah ("PO-12 kirim" → "PO-12|KIRIM").
    raw = [norm(t) for t in texts if t] + [re.sub(r"\s+", "|", str(t).strip()).upper() for t in texts if t]
    for field, method in (("po_number", "exact"), ("legacy_number", "legacy")):
        # KN-E28 — cocok "pasti" hanya bila nomor berdiri sebagai TOKEN utuh (PO-1 ≠ PO-12; 123 ≠ …/1230).
        def _tok(val: str) -> "re.Pattern[str]":
            return re.compile(r"(?<![A-Z0-9])" + re.escape(norm(val)) + r"(?![A-Z0-9])")
        hits = [p for p in open_pos if p.get(field) and any(_tok(p[field]).search(r) for r in raw)]
        if len(hits) == 1:
            return {"status": method, "po_id": hits[0]["id"], "candidates": [hits[0]["id"]]}
        if len(hits) > 1:
            return {"status": "ambiguous", "po_id": "", "candidates": [p["id"] for p in hits]}
    cores = po_cores(texts, patterns)
    hits = []
    for p in open_pos:
        pc = po_cores([p.get("po_number"), p.get("legacy_number")], patterns)
        if set(pc) & set(cores):
            hits.append(p)
    if len(hits) == 1:
        return {"status": "core", "po_id": hits[0]["id"], "candidates": [hits[0]["id"]]}
    return {"status": "ambiguous" if hits else "none", "po_id": "", "candidates": [p["id"] for p in hits]}


def similarity(a: Optional[str], b: Optional[str]) -> float:
    na = " ".join(re.sub(r"[^a-z0-9 ]", " ", str(a or "").lower()).split())
    nb = " ".join(re.sub(r"[^a-z0-9 ]", " ", str(b or "").lower()).split())
    if not na or not nb:
        return 0.0
    if na in nb or nb in na:
        return max(0.9, SequenceMatcher(None, na, nb).ratio())
    return SequenceMatcher(None, na, nb).ratio()


def desc_key(read: Dict[str, Any]) -> str:
    """Kunci pemetaan profil: kode barang + warna, atau deskripsi + warna yang dinormalkan. Warnanya ikut karena satu kode pemasok bisa dipakai
    beberapa warna (BM-1); kunci lama yang hanya berisi kode tetap dibaca `_dari_kamus`."""
    code = re.sub(r"[.$|]", "_", str(read.get("item_code") or "").strip().upper())
    if code:
        warna = re.sub(r"[^a-z0-9]", "", str(read.get("color") or "").lower())
        return f"code:{code}|{warna}" if warna else f"code:{code}"
    text = _kata(f"{read.get('description') or ''} {read.get('color') or ''}")
    return f"desc:{text}" if text else ""


def _kata(s: Any) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", str(s or "").lower()).split())


def _kode_tertulis(kode: Any, color: Any) -> bool:
    """Kode warna berdiri sendiri di teks warnanya: 12 ada di "NAVY 12", tidak di "RED 112"."""
    kata, cari = _kata(color).split(), _kata(kode).replace(" ", "")
    return bool(cari) and any("".join(kata[i:j]) == cari for i in range(len(kata)) for j in range(i + 1, len(kata) + 1))


def infer_locale(qty_text: Optional[str]) -> str:
    """Format angka yang TERBUKTI dari satu teks: id (1.250,00 · 19,00) | en (2,186.00 · 12.5) | '' (tak bisa ditentukan)."""
    s = re.sub(r"[^\d.,]", "", str(qty_text or ""))
    if "." in s and "," in s:
        return "id" if s.rfind(",") > s.rfind(".") else "en"
    for sep, loc in ((",", "id"), (".", "en")):
        if s.count(sep) == 1:
            tail = s.split(sep)[1]
            if 1 <= len(tail) <= 2:
                return loc
    return ""


def _norm_code(s: Optional[str]) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def _color_score(color: str, t: Dict[str, Any]) -> Tuple[Optional[float], str]:
    """Warna di SJ = warna VERSI SUPPLIER; dibandingkan dengan nama/kode warna supplier yang tersinkron ke produk KN,
    lalu nama warna internal sebagai cadangan. None = tidak ada data warna untuk dibandingkan."""
    cands = [(v.get("supplier_color_code"), "supplier_color_code") for v in t.get("supplier_colors") or []]
    cands += [(v.get("supplier_color_name"), "supplier_color") for v in t.get("supplier_colors") or []]
    cands += [(t.get("internal_color"), "internal_color")]
    cands = [(c, k) for c, k in cands if c]
    if not color or not cands:
        return None, ""
    for c, k in cands:
        if k == "supplier_color_code" and _kode_tertulis(c, color):
            return 1.0, k
    return max(((similarity(color, c), k) for c, k in cands if k != "supplier_color_code"), key=lambda x: x[0], default=(None, ""))


def _line_score(read: Dict[str, Any], t: Dict[str, Any]) -> Tuple[float, Dict[str, Any]]:
    desc, color = str(read.get("description") or ""), str(read.get("color") or "")
    names = [(n, "supplier_name") for n in t.get("supplier_names") or [] if n] + [(t.get("product_name"), "internal_name")]
    full = f"{desc} {color}".strip()
    name_best = max(((max(similarity(desc, n), similarity(full, n)), k, n) for n, k in names if n),
                    key=lambda x: x[0], default=(0.0, "", ""))
    cs, ck = _color_score(color, t)
    score = name_best[0] if cs is None else 0.6 * name_best[0] + 0.4 * cs
    return score, {"name_via": name_best[1], "name": name_best[2], "color_via": ck, "color_score": cs}


def _warna_sama(color: Any, t: Dict[str, Any], internal: bool = False) -> Optional[bool]:
    """Warna di surat jalan = warna barang ini menurut pemasoknya, dibandingkan UTUH (nama, kode, atau nama beserta kodenya)? None = warnanya belum pernah
    dicatat. BLUE bukan LIGHT BLUE, 12 bukan 112. `internal` = warna versi kita ikut membenarkan; tidak pernah menyalahkan, karena bahasanya sering beda."""
    def rata(*x: Any) -> str:
        return _kata(" ".join(str(y or "") for y in x)).replace(" ", "")
    baca, tahu = rata(color), False
    for v in t.get("supplier_colors") or []:
        nama, kode = v.get("supplier_color_name"), v.get("supplier_color_code")
        tahu = tahu or bool(rata(nama, kode))
        if baca and baca in {x for x in (rata(nama), rata(kode), rata(nama, kode), rata(kode, nama)) if x}:
            return True
    if internal and baca and baca == rata(t.get("internal_color")):
        return True
    return False if tahu else None


def _ada_warna_lain(t: Dict[str, Any], tasks: Sequence[Dict[str, Any]]) -> bool:
    """PO ini juga berisi barang lain dari artikel yang sama, atau yang artikelnya belum tercatat: tanpa warnanya, keduanya tidak bisa dibedakan."""
    return any(x.get("product_id") != t.get("product_id") and (not x.get("artikel") or not t.get("artikel") or x["artikel"] == t["artikel"]) for x in tasks)


def _sekunci(kunci: str, isi: Dict[str, Any], polos: str) -> bool:
    """Catatan kamus ini kode atau nama yang sama, apa pun warnanya."""
    if kunci == polos:
        return True
    if polos.startswith("code:"):
        return kunci.startswith(polos + "|")
    nama = isi.get("nama") or isi.get("text")        # nama tanpa warnanya; catatan lama menulisnya di `text`
    return kunci.startswith(polos + " ") and (not nama or f"desc:{_kata(nama)}" == polos)


def _dari_kamus(read: Dict[str, Any], tasks: Sequence[Dict[str, Any]], item_map: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], str]:
    """BM-1 — barang menurut surat jalan yang sudah dicek → (hasil cocok | None, alasan ragu). "Pasti" hanya bila kode atau namanya pernah dipastikan BESERTA
    warnanya, atau memang tidak ada warna lain yang mungkin. Alasan yang terisi tanpa hasil = tidak boleh dianggap pasti di langkah berikutnya juga."""
    kode, warna = str(read.get("item_code") or "").strip(), str(read.get("color") or "").strip()
    tepat, polos = item_map.get(desc_key(read)) or {}, desc_key({**read, "color": ""})
    sekode = {k: v for k, v in item_map.items() if polos and v.get("product_id") and _sekunci(k, v, polos)}
    barang = {v["product_id"] for v in sekode.values()}
    sebutan = f"Kode {kode}" if kode else str(read.get("description") or "Barang ini").strip()
    tengah = f"kode {kode}" if kode else sebutan

    def hasil(pid: str, status: str, alasan: str = "") -> Optional[Dict[str, Any]]:
        hits = [t for t in tasks if t.get("product_id") == pid]
        if len(hits) == 1 and status == "exact" and not warna and _ada_warna_lain(hits[0], tasks):
            status, alasan = "probable", f"Warna {tengah} tidak terbaca, padahal PO ini berisi beberapa warna. Cek barangnya."
        return {"status": status, "method": "profile", "score": 1.0, "task_id": hits[0]["id"], "candidates": [hits[0]["id"]],
                "via": {"name_via": "profile"}, "alasan": alasan} if len(hits) == 1 else None
    if tepat.get("product_id") and not tepat.get("ragu") and (warna or len(barang) <= 1):
        return hasil(tepat["product_id"], "exact"), ""
    if tepat.get("ragu"):
        alasan = f"{sebutan} pernah dicatat sebagai barang yang berbeda. Cek barangnya."
        return hasil(tepat["product_id"], "probable", alasan), alasan
    if not barang:
        return None, ""
    if not warna:
        if len(barang) == 1:
            alasan = f"Warna {tengah} tidak terbaca. Cek barangnya."
            return hasil(next(iter(barang)), "probable", alasan), alasan
        alasan = f"{sebutan} dipakai untuk beberapa warna, dan warnanya tidak terbaca. Pilih barangnya."
        hits = [t for t in tasks if t.get("product_id") in barang]
        if len(hits) == 1:
            return hasil(hits[0]["product_id"], "probable", alasan), alasan
        return ({"status": "ambiguous", "method": "", "score": 0.0, "task_id": "", "candidates": [t["id"] for t in hits], "via": {}, "alasan": alasan}
                if hits else None), alasan
    alasan = f"{sebutan} belum pernah dicatat dengan warna {warna}. Cek barangnya."
    lama = (sekode.get(polos) or {}).get("product_id")          # diajari sebelum warnanya ikut diingat
    cocok = next((t for t in tasks if t.get("product_id") == lama and _warna_sama(warna, t, internal=True)), None) if lama else None
    return hasil(cocok["product_id"], "probable", alasan) if cocok else None, alasan


def match_line(read: Dict[str, Any], tasks: Sequence[Dict[str, Any]], supplier_items: Sequence[Dict[str, Any]],
               item_map: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Baris SJ (nama & warna VERSI SUPPLIER) → tugas PO (produk KN). Urutan: pemetaan profil (riwayat SJ yang dicek)
    → kode supplier (`supplier_items.supplier_sku`) → kode warna supplier (unik) → kemiripan nama barang supplier
    (`supplier_item_name`) + warna supplier (`products.supplier_colors`), nama/warna internal hanya cadangan
    → satu-satunya baris PO. Skor ≥ 0,85 & unggul ≥ 0,10 = probable; selain itu ambiguous (manusia memilih).
    BM-1 — kode yang warnanya beda atau belum dikenal tidak pernah "exact"; `alasan` = yang perlu dicek orang."""
    dikenal, alasan = _dari_kamus(read, tasks, item_map or {})
    m = dikenal or _tanpa_kamus(read, tasks, supplier_items, alasan)
    return {**m, "alasan": m.get("alasan") or ("" if m["status"] == "exact" else alasan)}


def _tanpa_kamus(read: Dict[str, Any], tasks: Sequence[Dict[str, Any]], supplier_items: Sequence[Dict[str, Any]], ragu: str) -> Dict[str, Any]:
    """Langkah sesudah kamus. `ragu` = kodenya dikenal dengan warna lain, jadi kodenya saja tidak cukup."""
    alasan = ""
    code = _norm_code(read.get("item_code"))
    if code:
        prods = {s["product_id"] for s in supplier_items if _norm_code(s.get("supplier_sku")) == code}
        hits = [t for t in tasks if t["product_id"] in prods]
        if len(hits) == 1 and not ragu:
            warna, sebutan, tengah = read.get("color"), f"Kode {read['item_code']}", f"kode {read['item_code']}"
            sama = _warna_sama(warna, hits[0]) if warna else None
            if sama is False:
                alasan = f"{sebutan} di Barang Pemasok bukan warna {warna}. Cek barangnya."
            elif sama is None and warna:
                alasan = f"{sebutan} belum punya catatan warna di Barang Pemasok. Cek barangnya."
            elif sama is None and _ada_warna_lain(hits[0], tasks):
                alasan = f"Warna {tengah} tidak terbaca, padahal PO ini berisi beberapa warna. Cek barangnya."
            if sama is not False:
                sname = next((s.get("supplier_item_name") for s in supplier_items if _norm_code(s.get("supplier_sku")) == code
                              and s["product_id"] == hits[0]["product_id"]), "")
                return {"status": "probable" if alasan else "exact", "method": "item_code", "score": 1.0, "task_id": hits[0]["id"],
                        "candidates": [hits[0]["id"]], "via": {"name_via": "supplier_sku", "name": sname}, "alasan": alasan}
        hits = [t for t in tasks if any(_norm_code(v.get("supplier_color_code")) == code
                                        for v in t.get("supplier_colors") or [] if v.get("supplier_color_code"))]
        if len(hits) == 1:
            return {"status": "exact", "method": "supplier_color_code", "score": 1.0, "task_id": hits[0]["id"],
                    "candidates": [hits[0]["id"]], "via": {"color_via": "supplier_color_code"}}
    scored = sorted(((*_line_score(read, t), t) for t in tasks), key=lambda x: -x[0])
    if scored and scored[0][0] >= 0.85 and (len(scored) == 1 or scored[0][0] - scored[1][0] >= 0.10):
        return {"status": "probable", "method": "similarity", "score": round(scored[0][0], 3), "via": scored[0][1],
                "task_id": scored[0][2]["id"], "candidates": [t["id"] for _, _, t in scored[:3]], "alasan": alasan}
    if len(tasks) == 1:
        return {"status": "probable", "method": "single_line", "score": round(scored[0][0], 3) if scored else 0.0,
                "task_id": tasks[0]["id"], "candidates": [tasks[0]["id"]], "via": scored[0][1] if scored else {}, "alasan": alasan}
    return {"status": "ambiguous" if tasks else "none", "method": "", "score": round(scored[0][0], 3) if scored else 0.0,
            "task_id": "", "candidates": [t["id"] for _, _, t in scored[:3]], "via": {}, "alasan": alasan}


def assign_packing_groups(lines: Sequence[Dict[str, Any]], groups: Sequence[Dict[str, Any]]) -> Tuple[Dict[int, List[Dict[str, Any]]], List[int]]:
    """Fase 6 — kelompok packing list → baris SJ (stok). Lot sama → kemiripan item_hint ≥ 0,6 & unggul → (tanpa
    item_hint) satu-satunya baris stok / urutan bila jumlah kelompok = jumlah baris. Return ({line_no: [roll...]}, [indeks kelompok tak terpetakan])."""
    stock = [ln for ln in lines if not ln.get("is_non_stock")]
    out: Dict[int, List[Dict[str, Any]]] = {}
    lost: List[int] = []
    for gi, g in enumerate(groups):
        target = None
        if g.get("lot"):
            hit = [ln for ln in stock if str((ln.get("read") or {}).get("lot") or "").strip().upper() == str(g["lot"]).strip().upper()]
            target = hit[0] if len(hit) == 1 else None
        if target is None and g.get("item_hint"):
            sc = sorted(((similarity(g["item_hint"], " ".join(str((ln.get("read") or {}).get(k) or "")
                                                              for k in ("description", "color"))), ln) for ln in stock),
                        key=lambda x: -x[0])
            if sc and sc[0][0] >= 0.6 and (len(sc) == 1 or sc[0][0] - sc[1][0] >= 0.1):
                target = sc[0][1]
        elif target is None and stock:   # tanpa petunjuk barang: satu-satunya baris / urutan bila jumlah sama
            target = stock[0] if len(stock) == 1 else (stock[gi] if len(groups) == len(stock) else None)
        if target is None:
            lost.append(gi)
            continue
        bucket = out.setdefault(target["line_no"], [])
        for r in g.get("rolls") or []:
            ln_, txt = r.get("length"), str(r.get("length_text") or "").strip()
            # P03 IMP-21 — bukti dokumen per roll disimpan TERPISAH dari nilai review (`doc_*` tidak pernah ditimpa).
            bucket.append({"seq": len(bucket) + 1, "length": ln_, "length_unit": r.get("length_unit") or "",
                           "length_text": txt, "weight_kg": r.get("weight_kg"),
                           "lot": g.get("lot") or "", "grade": g.get("grade") or "", "group": g.get("group_label") or "",
                           "doc_length": ln_, "doc_length_text": txt, "doc_weight_kg": r.get("weight_kg"),
                           "doc_status": "ok" if ln_ is not None or r.get("weight_kg") is not None
                           else ("unclear" if txt else "missing")})
    return out, lost


def pl_summary(line: Dict[str, Any]) -> Dict[str, Any]:
    """P03 IMP-21 — validasi kelompok: jumlah roll & subtotal dokumen per roll vs jumlah/total baris SJ.
    `basis=total_only` → SJ hanya total: ukuran per roll TIDAK diketahui (tidak dibagi rata), wajib diukur."""
    rolls = line.get("expected_rolls") or []
    d = line.get("declared") or {}
    if not rolls:
        return {"basis": "total_only" if d.get("rolls") or d.get("qty") else "none", "doc_rolls": 0,
                "declared_rolls": d.get("rolls"), "declared_qty": d.get("qty"), "uncertain": 0, "corrected": 0}
    known = [r for r in rolls if r.get("length") is not None]
    sub = round(sum(float(r["length"]) for r in known), 2)
    rc = d.get("rolls")
    qty = d.get("qty")
    return {"basis": "document", "doc_rolls": len(rolls), "subtotal": sub,
            "subtotal_unit": next((r.get("length_unit") for r in known if r.get("length_unit")), ""),
            "declared_rolls": rc, "declared_qty": qty,
            "rolls_match": None if rc in (None, "") else int(rc) == len(rolls),
            "subtotal_match": None if qty in (None, "") or len(known) < len(rolls) else abs(sub - float(qty)) <= 0.05,
            "uncertain": sum(1 for r in rolls if r.get("doc_status") in ("unclear", "missing") or r.get("length") is None),
            "corrected": sum(1 for r in rolls if r.get("corrected"))}


def check_totals(lines: Sequence[Dict[str, Any]], totals: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Bandingkan jumlah baris (angka `value` terpilih) dengan total tercetak per satuan. Return daftar ketidakcocokan."""
    out = []
    for t in totals:
        unit = t.get("unit")
        tv = parse_doc_number(t.get("qty_text")).get("value") if t.get("qty") is None else t["qty"]
        if tv is None or not unit or unit == "other":
            continue
        vals = [q["value"] for ln in lines for q in ln.get("quantities", [])
                if q.get("unit") == unit and q.get("role", "").startswith("delivered") and q.get("value") is not None]
        if vals and abs(sum(vals) - float(tv)) > 0.01:
            out.append({"unit": unit, "printed": float(tv), "sum": round(sum(vals), 3)})
    return out


def name_mismatch(printed: Optional[str], names: Sequence[str], threshold: float = 0.6) -> bool:
    """True bila nama tercetak ada tetapi tidak mirip nama/alias mana pun (abaikan PT/CV/TBK/titik)."""
    strip = lambda s: re.sub(r"\b(pt|cv|tbk|ud)\b|[.,]", " ", str(s or "").lower())  # noqa: E731
    if not (printed or "").strip():
        return False
    return max([similarity(strip(printed), strip(n)) for n in names if n] or [0.0]) < threshold
