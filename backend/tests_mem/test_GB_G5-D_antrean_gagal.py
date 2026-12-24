"""G5-D — lencana jurnal gagal dan pita "belum punya HPP" tampil di hampir setiap layar; pencariannya (yang hampir selalu nol)
tidak boleh memindai koleksi yang tumbuh setiap hari. Kebijakan R&D dibaca sekali muat dengan isi yang sama."""
TUMBUH = {"cash_transactions", "ar_receipts", "shipments", "wms_tasks", "vendor_bills", "inventory_movements", "purchase_orders",
          "interco_transactions", "interco_returns", "purchase_returns", "contra_bons", "credit_notes", "fin_depreciation_entries"}


def _kolom(q):
    """Kolom yang disaring sebuah saringan, per cabang `$or` (tiap cabang butuh indeksnya sendiri)."""
    if "$or" in q:
        sisa = {k: v for k, v in q.items() if k != "$or"}
        return [k for c in q["$or"] for k in _kolom({**sisa, **c})]
    return [{c for c in q if c != "status"}]   # `status` dokumen terlalu umum untuk menyaring


def test_antrean_jurnal_gagal_berindeks():
    """Termasuk cabang "prosesnya terhenti" (G7-T): dibaca lencana yang sama, di layar yang sama."""
    from indexes import INDEX_SPECS
    from services import posting_registry as reg
    kurang = []
    for nama, spec in reg.KINDS.items():
        if spec["collection"] not in TUMBUH:
            continue
        awal = {ix[0][0] for ix in INDEX_SPECS.get(spec["collection"], [])}
        gagal = [] if spec["failed_query"] is reg._TANPA_GAGAL else _kolom(spec["failed_query"])   # {"id": …} memakai indeks id
        henti = _kolom(spec.get("terhenti") or spec["failed_query"])
        kurang += [(nama, spec["collection"], sorted(k)) for k in gagal + henti if not k & awal]
    assert kurang == []


def test_roll_tanpa_hpp_berindeks():
    from indexes import INDEX_SPECS
    awal = {ix[0][0] for ix in INDEX_SPECS["inventory_rolls"]}
    assert {"unit_cost", "cost_missing"} <= awal


async def test_kebijakan_rnd_sekali_muat_isinya_sama(aplikasi, monkeypatch):
    from services import config_resolver as cr, rnd_gate
    asli, n = cr._stored_rows, []

    async def hitung(*a, **k):
        n.append(1)
        return await asli(*a, **k)
    for pt in ("", "ent_ksc"):
        satu = {k.split(".", 1)[1]: await cr.value_of(k, {"entity_id": pt}) for k in rnd_gate.POLICY_KEYS}
        n.clear()
        with monkeypatch.context() as m:
            m.setattr(cr, "_stored_rows", hitung)
            assert await rnd_gate.policy(pt) == satu
        assert len(n) == 1, pt
