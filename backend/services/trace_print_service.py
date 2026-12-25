"""Cetak Jejak Dokumen — seluruh rantai dokumen satu jangkar sebagai satu PDF audit."""
from typing import Any, Dict, List, Optional

from core_utils import now_iso
from services import cetak_pdf
from services import doc_refs_service as refs
from services import nama_pemasok
from services import pdf_service as svc
from services.pdf_engine import fmt_rp, render_html
from services.pdf_resolvers import fmt_date


def _col(key: str, label: str, align: str = "") -> Dict[str, str]:
    return {"key": key, "label": label, "align": align}


#: PK-17 — teks kolom nilai untuk simpul yang nominalnya disembunyikan (glosarium KN_32).
NILAI_DISEMBUNYIKAN = "Nilai disembunyikan"


def _nilai(n: Dict[str, Any]) -> str:
    import nominal_registry as nreg
    if n.get("amount") == nreg.MASK:   # tinjauan akhir G3 — nominal tersamar untuk pencetak (kelompok nominal jenisnya)
        return nreg.MASK_RP
    if n.get("amount_hidden"):
        return NILAI_DISEMBUNYIKAN
    return fmt_rp(n["amount"]) if n.get("amount") else "-"


async def build_trace_doc(doc_type: str, doc_id: str, depth: Optional[int], printed_by: str,
                          viewer_perms: Optional[Dict[str, List[str]]] = None,
                          pembaca: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    tr = await refs.trace(doc_type, doc_id, depth=depth, viewer_perms=viewer_perms, pembaca=pembaca)
    from services import nominal
    from services.lingkup_gudang import bekerja_per_gudang
    if pembaca and bekerja_per_gudang(pembaca):   # G2-D — cetakan mengikuti layar jejaknya (`redaksi_respons`)
        tr = nominal.samarkan_gudang(tr, "/api/documents/trace")
    a = tr["anchor"] or {}
    num = {n["key"]: n["number"] for n in tr["nodes"]}
    items = [{"no": i, "stage": n["label"], "number": n["number"] + (" ★" if n.get("is_anchor") else ""),
              "title": n.get("title") or "-", "date": fmt_date(n.get("date")) if n.get("date") else "-",
              "status": n.get("status") or "-", "amount": _nilai(n),
              "level": str(n.get("level", 0))}
             for i, n in enumerate(tr["nodes"], 1)]
    edges = [{"from": num.get(e["from"], e["from"]), "rel": e.get("rel_label") or e.get("rel", ""),
              "to": num.get(e["to"], e["to"]), "note": e.get("note") or "-",
              "kind": "Otomatis (jurnal/kas)" if e.get("derived") else "Tersimpan"}
             for e in tr["edges"]]
    notes = "★ = dokumen jangkar. Kolom 'Lvl' = jarak dari jangkar."
    if tr.get("truncated"):
        notes += f" Masih ada {tr['truncated']} tautan di luar kedalaman {tr['depth']} — naikkan kedalaman untuk jejak lengkap."
    return {
        "title": "Jejak Dokumen (Audit Trail)", "number": a.get("number", doc_id),
        "date": fmt_date(now_iso()), "status": a.get("status") or "",
        "meta": [{"label": "Jangkar", "value": f"{a.get('label', doc_type)} — {a.get('title') or '-'}"},
                 {"label": "Nilai jangkar", "value": _nilai(a)},
                 {"label": "Dokumen terkait", "value": str(tr["node_count"])},
                 {"label": "Relasi", "value": str(tr["edge_count"])},
                 {"label": "Kedalaman", "value": str(tr["depth"])},
                 {"label": "Dicetak oleh", "value": f"{printed_by} · {fmt_date(now_iso())}"}],
        "columns": [_col("no", "No", "num"), _col("stage", "Jenis Dokumen"), _col("number", "Nomor"),
                    _col("title", "Pihak / Keterangan"), _col("date", "Tanggal"), _col("status", "Status"),
                    _col("amount", "Nilai", "num"), _col("level", "Lvl", "num")],
        "items": items,
        "extra_tables": [{"title": "Relasi Antar Dokumen", "note": "",
                          "columns": [_col("from", "Dokumen"), _col("rel", "Relasi"), _col("to", "Dokumen Tujuan"),
                                      _col("note", "Catatan"), _col("kind", "Jenis Tautan")],
                          "items": edges}] if edges else [],
        "notes": notes,
        "signatures": [{"label": "Dicetak", "role": "", "name": printed_by},
                       {"label": "Diperiksa", "role": "Auditor", "name": ""}],
        "entity_id": a.get("entity_id") or "",
    }


async def render_trace(doc_type: str, doc_id: str, depth: Optional[int], printed_by: str, fmt: str = "pdf",
                       viewer_perms: Optional[Dict[str, List[str]]] = None,
                       pembaca: Optional[Dict[str, Any]] = None):
    """PK-17 — `viewer_perms` = izin peran pencetak (`None` = sistem): nominal disaring seperti layar jejak. G1-E —
    `pembaca` = akun pencetak: simpul di luar cakupan pemiliknya terkunci."""
    doc = await build_trace_doc(doc_type, doc_id, depth, printed_by, viewer_perms, pembaca)
    if nama_pemasok.tersembunyi(viewer_perms):   # sama dengan layarnya (judul simpul sudah diganti `redact_node`)
        doc = nama_pemasok.samarkan(doc, await nama_pemasok.pola())
    cfg = await svc.get_template_cfg(svc.DEFAULT_CODE)
    branding = await svc.get_branding(doc.pop("entity_id") or None)
    html = render_html(cfg, branding, doc)
    if fmt == "html":
        return html, "text/html", doc
    return await cetak_pdf.buat(html), "application/pdf", doc
