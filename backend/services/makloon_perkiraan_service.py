"""G5-D (MK-5, N12-01 / N12-04; keputusan O12-2, O12-4) — Perkiraan Hasil Jadi: "saya punya benang A / greige A, berapa
perkiraan jadi A?".

Tidak ada rumus kedua dan tidak ada hitungan stok kedua:
* rantai = rute utama artikel jadi (`product_route_service.rantai_rute`, sama dengan rencana SPK dari rute);
* faktor tiap langkah = mesin maju SPK (`makloon_order_service.step_forward_estimate` → `resolve_hasil` → Aturan Hasil
  yang berlaku hari ini, GSM/yard per kg) — perkiraan = qty bahan × Π faktor langkah tersisa;
* stok tersedia = `stock_figures.available_by_owner` (definisi Tersedia tunggal, cadangan makloon sudah dikurangi);
* PO bahan belum datang & SPK berjalan = `stock_figures.incoming_rows` (sumber `po` dan `makloon`, "barang akan datang");
* posisi di mitra = `makloon_wip_service.langkah_di_mitra` + `agregat_posisi` (G4-D).
Ketiga sumber ditampilkan TERPISAH (O12-2). HPP per satuan jadi (O12-4) selalu dihitung; redaktor nominal menyamarkannya
bagi peran tanpa `nominal.harga_pokok` (jenis `perkiraan_hasil`, jalur `/api/makloon-perkiraan`).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from db import db

SUMBER = {"stok": "Stok tersedia", "di_mitra": "Di mitra / SPK berjalan", "po": "PO bahan belum datang"}
TAHAP = {"yarn": "Benang", "grey": "Greige", "pfd": "PFD", "pfp": "PFP", "finished": "Jadi"}


def _r(v: Optional[float], n: int = 2) -> Optional[float]:
    return None if v is None else round(float(v), n)


async def _rantai(product_id: str, entity_id: str, kontrak_pilihan: str = "") -> Dict[str, Any]:
    """Rantai + faktor maju tiap langkah. Simpul k = bahan langkah k+1 (k < n) atau barang jadi (k = n); faktor simpul =
    Π faktor langkah k+1…n (None bila ada langkah yang tidak bisa dihitung)."""
    from services import product_route_service as prs
    from fastapi import HTTPException
    rr = await prs.rantai_rute(product_id, entity_id, kontrak_pilihan)
    if rr["reason"]:
        return {"reason": rr["reason"], **rr}
    steps = rr["out_steps"]
    mesin = await prs._mesin(entity_id)
    try:
        maju = await prs._faktor_maju(steps, entity_id, mesin)
    except HTTPException as exc:
        return {**rr, "reason": f"{exc.detail} Perbaiki di Master Produk › Rute."}
    pids = [steps[0]["input_product_id"]] + [s["output_product_id"] for s in steps]
    prods = {p["id"]: p async for p in db.products.find({"id": {"$in": sorted(set(pids))}},
                                                         {"_id": 0, "id": 1, "sku": 1, "name": 1, "stage": 1,
                                                          "base_unit": 1})}
    simpul: List[Dict[str, Any]] = []
    seen = set()
    for k, pid in enumerate(pids):
        if pid in seen:   # tahap tanpa ubah kain (screen): bahan = hasil — simpul pertama dipakai (faktor sama)
            continue
        seen.add(pid)
        f: Optional[float] = 1.0
        for fx in maju[k:]:
            v = float(fx["est"].get("factor") or 0)
            f = None if (f is None or v <= 0) else f * v
        p = prods.get(pid) or {}
        simpul.append({"k": k, "product_id": pid, "sku": p.get("sku", ""), "name": p.get("name", ""),
                       "tahap": TAHAP.get(p.get("stage") or "", p.get("stage") or ""), "satuan": p.get("base_unit", ""),
                       "faktor": _r(f, 6), "_f": f})
    langkah = []
    for n, (st, fx) in enumerate(zip(steps, maju), start=1):
        est, par = fx["est"], fx.get("par") or {}
        langkah.append({"seq": n, "tahap": fx["stage"].get("label") or st.get("stage_code"),
                        "stage_code": fx["stage"].get("code") or st.get("stage_code"),
                        "mitra": st.get("makloon_name") or "", "makloon_id": st.get("makloon_id") or "",
                        "bahan": (fx["in_prod"] or {}).get("name", ""), "hasil": (fx["out_prod"] or {}).get("name", ""),
                        "artikel_hasil": (fx["out_prod"] or {}).get("template_id", ""),
                        "satuan_bahan": est.get("input_unit"), "satuan_hasil": est.get("output_unit"),
                        "metode": est.get("method"), "faktor": _r(est.get("factor"), 6),
                        "susut_pct": est.get("shrinkage_pct"), "sumber_susut": est.get("shrinkage_source"),
                        "hasil_sumber": par.get("sumber"), "_fx": fx, "_st": st})
    return {**rr, "simpul": simpul, "langkah": langkah, "maju": maju}


async def _jasa_sisa(langkah: List[Dict[str, Any]], k: int, qty: float, entity_id: str) -> Optional[float]:
    """Jasa langkah k+1…n untuk `qty` bahan simpul k — tarif kontrak langkah lewat mesin tarif SPK (`compute_tariff`).
    None bila tarif tidak bisa dihitung."""
    from services import contract_service as cs
    from services import uom_rules_service as uomr
    engine = await uomr.load_engine(entity_id or "")
    total, q, borongan = 0.0, float(qty), set()
    for lg in langkah[k:]:
        fx = lg["_fx"]
        out_q = q * float(fx["est"].get("factor") or 0)
        contract = fx.get("contract")
        sumber = (contract or {}).get("tariff_qty_source") or "output"
        try:
            plan = await cs.compute_tariff(product=fx["out_prod"] if sumber == "output" else fx["in_prod"],
                                           qty_base=out_q if sumber == "output" else q, contract=contract,
                                           override={}, engine=engine, label="perkiraan")
        except (cs.ContractError, uomr.UomRuleError):
            return None
        q = out_q
        if (contract or {}).get("tariff_basis") == "lot":   # K-81 — kontrak borongan ditagih sekali untuk semua langkahnya
            if contract["id"] in borongan:
                continue
            borongan.add(contract["id"])
        total += float(plan.get("amount") or 0)
    return total


async def biaya_per_satuan(product_id: str, qty: float, *, entity_id: str, kontrak_pilihan: str = "") -> Dict[str, Any]:
    """G1-H (X1-04) — perkiraan biaya makloon per satuan jadi untuk `qty` hasil: bahan (qty bahan rencana order × biaya
    bahan menurut `hpp_perkiraan.biaya`) dan jasa (tarif kontrak tiap langkah; borongan dibagi `qty`).
    `kurang` = bagian yang belum bisa dihitung beserta alasannya; bagian itu None, tidak pernah nol diam-diam.
    `perkiraan` = harga bahannya dari HPP perkiraan; `tanpa_harga` = id bahan yang belum punya harga."""
    from services import hpp_perkiraan as hpp
    from services import product_route_service as prs
    plan = await prs.plan_makloon(product_id, qty, entity_id, kontrak_pilihan)
    if not plan.get("ready"):
        return {"bahan": None, "jasa": None, "kurang": [str(plan.get("reason") or "rute makloon belum ada").rstrip(".")]}
    if not plan.get("qty_ready"):
        return {"bahan": None, "jasa": None, "kurang": [w.rstrip(".") for w in plan.get("warnings") or []]
                or ["jumlah bahan belum bisa dihitung dari rute"]}
    p, kurang = plan["payload"], []
    r = await _rantai(product_id, entity_id, kontrak_pilihan)
    jasa = await _jasa_sisa(r["langkah"], 0, float(p["material_qty"]), entity_id)
    tanpa = [str(lg["tahap"] or lg["seq"]) for lg in r["langkah"] if not lg["_fx"].get("contract")]
    if jasa is None or tanpa:
        kurang.append(f"tarif {', '.join(tanpa)} belum ada di kontrak" if tanpa else "tarif kontrak belum bisa dihitung")
    bahan = await hpp.biaya(p["material_product_id"], entity_id)
    sebutan = p.get("material_sku") or p.get("material_name") or ""
    if bahan["harga"] <= 0:
        kurang.append(f"harga pokok bahan {sebutan} belum ada, isi HPP perkiraannya di Master Produk".replace("  ", " "))
    return {"bahan": _r(bahan["harga"] * float(p["material_qty"]) / qty) if bahan["harga"] > 0 else None,
            "jasa": _r(jasa / qty) if jasa is not None and not (tanpa and jasa <= 0) else None, "kurang": kurang,
            "perkiraan": sebutan if bahan["sumber"] == "perkiraan" else "", "tanpa_harga": "" if bahan["harga"] > 0 else p["material_product_id"]}


async def _harga_po(rows: List[Dict[str, Any]]) -> Dict[tuple, float]:
    """{(po_id, product_id): harga per satuan dasar} baris PO terbuka (harga neto dokumen × qty dokumen ÷ qty dasar; `po_pricing`)."""
    from services.po_pricing import KOLOM, po_line_net_unit_price
    ids = sorted({r["doc_id"] for r in rows if r.get("doc_id")})
    out: Dict[tuple, float] = {}
    if not ids:
        return out
    async for po in db.purchase_orders.find({"id": {"$in": ids}}, {**KOLOM, "id": 1}):
        for it in po.get("items") or []:
            q_doc = float(it.get("quantity", it.get("qty", 0)) or 0)
            base = float(it.get("quantity_base") or it.get("base_quantity") or 0) or q_doc
            harga = po_line_net_unit_price(po, product_id=it.get("product_id") or "") or float(it.get("unit_price") or 0)
            if base > 0 and it.get("product_id"):
                out[(po["id"], it["product_id"])] = harga * q_doc / base
    return out


async def perkiraan_jadi(product_id: str, *, entity_id: str) -> Dict[str, Any]:
    """Perkiraan qty barang jadi dari tiga sumber TERPISAH (O12-2): stok tersedia tiap simpul rantai (termasuk jadi itu
    sendiri), kain di mitra / SPK berjalan yang hasil akhirnya simpul rantai, dan PO bahan yang belum datang. Tiap baris:
    qty × faktor = perkiraan jadi; HPP per satuan jadi = (nilai bahan + jasa langkah tersisa) ÷ perkiraan jadi."""
    from services import costing_service as cost
    from services import makloon_hasil_service as mh
    from services import makloon_wip_service as wip
    from services import stock_figures as sf
    from services.book_date import tanggal_buku
    r = await _rantai(product_id, entity_id)
    prod = r.get("prod") or {}
    kepala = {"product_id": product_id, "sku": prod.get("sku", ""), "name": prod.get("name", ""),
              "satuan": prod.get("base_unit", ""), "entity_id": entity_id, "tanggal": tanggal_buku()}
    if r["reason"]:
        return {"ready": False, "reason": r["reason"], "produk": kepala, "sumber": {k: [] for k in SUMBER}}
    simpul = {s["product_id"]: s for s in r["simpul"]}
    pids = list(simpul)
    sumber: Dict[str, List[Dict[str, Any]]] = {k: [] for k in SUMBER}

    # (1) Stok tersedia milik PT.
    tersedia = await sf.available_by_owner(pids, semua_mutu=True)
    for pid in pids:
        a = tersedia.get((pid, entity_id)) or {}
        qty = float(a.get("qty") or 0)
        if qty <= 0:
            continue
        s = simpul[pid]
        wac = await cost.wac_for_product(pid, entity_id)
        nilai = qty * float(wac.get("wac") or 0)
        jasa = await _jasa_sisa(r["langkah"], s["k"], qty, entity_id) if s["_f"] else None
        sumber["stok"].append(_baris(s, qty, nilai, jasa, roll=int(a.get("rolls") or 0)))

    # (2) SPK berjalan yang hasil akhirnya simpul rantai (`incoming_rows` makloon) + posisi di mitra (G4-D).
    datang = await sf.incoming_rows(pids, sources=("makloon", "po"))
    mko_rows = [x for x in datang if x["source"] == "makloon" and x.get("owner_entity_id") == entity_id]
    orders = [o async for o in db.makloon_orders.find({"id": {"$in": sorted({x["doc_id"] for x in mko_rows})}},
                                                      {"_id": 0, "timeline": 0})] if mko_rows else []
    posisi = wip.agregat_posisi(await wip.langkah_di_mitra(orders), "spk") if orders else []
    per_spk = {p["kunci_id"]: p for p in posisi}
    by_id = {o["id"]: o for o in orders}
    for x in mko_rows:
        s = simpul.get(x["product_id"])
        if not s:
            continue
        o = by_id.get(x["doc_id"]) or {}
        pos = per_spk.get(x["doc_id"]) or {}
        jasa_spk = sum(float(st.get("tariff") or 0) for st in o.get("steps") or [] if st.get("status") != "received")
        nilai_mitra = pos.get("nilai_di_mitra")
        jasa = (jasa_spk + (await _jasa_sisa(r["langkah"], s["k"], x["qty"], entity_id) or 0.0)) if s["_f"] else None
        b = _baris(s, float(x["qty"]), nilai_mitra if nilai_mitra else None, jasa)
        b.update({"doc_id": x["doc_id"], "number": x.get("number", ""), "eta": x.get("eta", ""),
                  "eta_basis": x.get("eta_basis", ""), "status_spk": x.get("status", ""),
                  "posisi": wip.posisi_label(o, tanggal_buku()) if o else "",
                  "di_mitra": pos.get("sisa") or [], "roll_di_mitra": int(pos.get("sisa_roll") or 0),
                  "catatan": "qty = estimasi hasil akhir SPK yang belum diterima"})
        sumber["di_mitra"].append(b)

    # (3) PO bahan belum datang milik PT.
    po_rows = [x for x in datang if x["source"] == "po" and x.get("owner_entity_id") == entity_id]
    harga = await _harga_po(po_rows)
    for x in po_rows:
        s = simpul.get(x["product_id"])
        if not s:
            continue
        hp = harga.get((x["doc_id"], x["product_id"]))
        jasa = await _jasa_sisa(r["langkah"], s["k"], float(x["qty"]), entity_id) if s["_f"] else None
        b = _baris(s, float(x["qty"]), (hp * float(x["qty"])) if hp is not None else None, jasa)
        b.update({"doc_id": x["doc_id"], "number": x.get("number", ""), "eta": x.get("eta", "")})
        sumber["po"].append(b)

    total = {k: _r(sum(b["estimasi_jadi"] or 0 for b in v)) for k, v in sumber.items()}
    total["semua"] = _r(sum(total.values()))
    hpp = {}
    for k, v in list(sumber.items()) + [("semua", [b for vs in sumber.values() for b in vs])]:
        dinilai = [b for b in v if b.get("hpp_total") is not None and b["estimasi_jadi"]]
        qty = sum(b["estimasi_jadi"] for b in dinilai)
        hpp[k] = {"hpp_rata": _r(sum(b["hpp_total"] for b in dinilai) / qty) if qty else None,
                  "estimasi_dinilai": _r(qty)}
    # Pembanding hasil nyata (O12-1) per langkah: aturan setara tahap × artikel hasil × mitra langkah itu.
    nyata = (await mh.realisasi([entity_id]))["items"]
    langkah_publik = []
    for lg in r["langkah"]:
        ref = {"entity_id": entity_id, "stage_code": lg["stage_code"], "artikel_id": lg.get("artikel_hasil") or "",
               "makloon_id": lg.get("makloon_id") or ""}
        langkah_publik.append({**{k: v for k, v in lg.items() if not k.startswith("_")},
                               "pembanding": mh.pembanding(ref, nyata)})
    return {"ready": True, "reason": "", "produk": kepala,
            "rute": {"id": r["route"]["id"], "name": r["route"]["name"]},
            "langkah": langkah_publik,
            "simpul": [{k: v for k, v in s.items() if not k.startswith("_")} for s in r["simpul"]],
            "sumber": sumber, "label_sumber": SUMBER, "total": total, "hpp": hpp, "explain": r["explain"]}


def _baris(s: Dict[str, Any], qty: float, nilai: Optional[float], jasa: Optional[float], *, roll: int = 0
           ) -> Dict[str, Any]:
    f = s["_f"]
    est = _r(qty * f) if f is not None else None
    hpp_total = (nilai + (jasa or 0.0)) if (nilai is not None and est) else None
    return {"product_id": s["product_id"], "sku": s["sku"], "name": s["name"], "tahap": s["tahap"],
            "qty": _r(qty, 3), "satuan": s["satuan"], "roll": roll or None, "faktor": s["faktor"],
            "estimasi_jadi": est,
            "catatan_faktor": "" if f is not None else "Ada langkah yang tidak bisa dihitung (gramasi/lebar kosong).",
            "nilai_bahan": _r(nilai), "biaya_jasa": _r(jasa), "hpp_total": _r(hpp_total),
            "hpp_per_unit": _r(hpp_total / est) if (hpp_total is not None and est) else None}


async def dari_bahan(product_id: str, *, entity_id: str, qty: Optional[float] = None) -> Dict[str, Any]:
    """Arah sebaliknya: bahan (benang A / greige A / PFD A) → artikel jadi yang rute utamanya di PT ini memakai bahan itu
    (bahan langkah atau barang beli langkah pertama), beserta faktor dan perkiraan jadi untuk `qty` (bawaan: stok
    tersedia bahan itu di PT)."""
    from services import stock_figures as sf
    bahan = await db.products.find_one({"id": product_id}, {"_id": 0, "id": 1, "sku": 1, "name": 1, "base_unit": 1,
                                                            "stage": 1}) or {}
    if not bahan:
        return {"items": [], "reason": "Produk bahan tidak ditemukan."}
    if qty is None:
        qty = float(((await sf.available_by_owner([product_id], semua_mutu=True)).get((product_id, entity_id)) or {}).get("qty") or 0)
    q = {"entity_id": entity_id, "status": "active", "is_primary": True,
         "$or": [{"steps.input_product_id": product_id}, {"steps.output_product_id": product_id}]}
    calon: List[str] = []
    async for rt in db.product_routes.find(q, {"_id": 0, "id": 1, "template_id": 1, "product_id": 1}):
        if rt.get("product_id"):
            calon.append(rt["product_id"])
            continue
        tpl = await db.product_templates.find_one({"id": rt["template_id"]}, {"_id": 0, "stage": 1}) or {}
        async for p in db.products.find({"template_id": rt["template_id"], "status": {"$ne": "archived"},
                                         **({"stage": tpl["stage"]} if tpl.get("stage") else {})},
                                        {"_id": 0, "id": 1}).limit(20):
            calon.append(p["id"])
    items = []
    for pid in dict.fromkeys(calon):
        r = await _rantai(pid, entity_id)
        if r["reason"]:
            continue
        s = next((x for x in r["simpul"] if x["product_id"] == product_id), None)
        if not s or s["product_id"] == pid:
            continue
        prod = r.get("prod") or {}
        items.append({"product_id": pid, "sku": prod.get("sku", ""), "name": prod.get("name", ""),
                      "satuan": prod.get("base_unit", ""), "rute": r["route"]["name"], "faktor": s["faktor"],
                      "qty_bahan": _r(qty, 3), "estimasi_jadi": _r(qty * s["_f"]) if s["_f"] is not None else None,
                      "langkah": len(r["langkah"]) - s["k"]})
    items.sort(key=lambda x: (x["name"] or "", x["sku"] or ""))
    return {"bahan": {**bahan, "tahap": TAHAP.get(bahan.get("stage") or "", bahan.get("stage") or "")},
            "qty_bahan": _r(qty, 3), "items": items, "reason": "" if items else
            "Belum ada artikel jadi yang rute utamanya di PT ini memakai bahan ini."}
