import { useEffect, useMemo, useState } from "react";
import axios, { API } from "../../services/apiClient";
import KNSelect from "../../components/KNSelect";
import { useEntityScope } from "../../context/EntityScopeContext";
import { entityOptions } from "../../utils/entityLabel";
import { apiErrorText } from "../../utils/apiError";
import { salesTujuanOptions } from "./customerReassign";

/**
 * SalesTujuanFields — SATU logika "pilih tujuan": (opsional) PT tujuan + sales di PT itu (`GET /sales-users?entity_id=`).
 * Dipakai `DormancyDecisionDialog` (Pindah sales / Pindah PT) dan `AssignSalesDialog` (Task 7).
 *
 * Props:
 *  · `asalEntityId`   — PT sekarang; daftar sales memakai PT ini selama PT tujuan belum dipilih.
 *  · `pilihPt`        — tampilkan pilihan PT (PT yang bisa diakses pengguna = konteks PT, selain PT asal).
 *  · `ptWajib`        — PT harus dipilih dulu (daftar sales baru dimuat sesudahnya); bila false, kosong = PT asal.
 *  · `value`          — `{ entityId, salesId }` (terkendali) · `onChange({ entityId, salesId, salesName })`.
 *  · `excludeSalesId` — sales yang tidak ditawarkan (pemegang sekarang).
 *  · `entities`       — daftar PT (bawaan: konteks PT header).
 *  · `testId`         — awalan test id: `<testId>-pt`, `<testId>-sales`; `salesTestId` menimpa id pilihan sales.
 * `onError(pesan)` dipanggil bila daftar sales gagal dimuat.
 */
export default function SalesTujuanFields({ asalEntityId = "", pilihPt = false, ptWajib = false, value, onChange,
  excludeSalesId = "", entities, testId = "tujuan", salesTestId, onError }) {
  const ctx = useEntityScope();
  const daftarPt = entities || ctx.entities;
  const { entityId = "", salesId = "" } = value || {};
  const ptEfektif = pilihPt && entityId ? entityId : (pilihPt && ptWajib ? "" : asalEntityId);
  const [users, setUsers] = useState([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    // PT wajib tetapi belum dipilih → belum ada daftar. Toko lama tanpa `entity_id` (tanpa PT wajib) → `/sales-users` tanpa
    // parameter (perilaku `AssignSalesDialog` sebelum dipindah ke komponen ini).
    if (!ptEfektif && ptWajib) { setUsers([]); return undefined; }
    let aktif = true;
    setLoading(true);
    const params = ptEfektif ? { entity_id: ptEfektif } : undefined;
    axios.get(`${API}/sales-users`, params ? { params } : undefined)
      .then((r) => { if (aktif) setUsers(Array.isArray(r?.data) ? r.data : []); })
      .catch((e) => { if (aktif) { setUsers([]); onError?.(apiErrorText(e, "Daftar sales tidak bisa dimuat.")); } })
      .finally(() => { if (aktif) setLoading(false); });
    return () => { aktif = false; };
  }, [ptEfektif, ptWajib, asalEntityId]);   // eslint-disable-line react-hooks/exhaustive-deps

  const opsiPt = useMemo(
    () => entityOptions((daftarPt || []).filter((e) => e && e.id !== asalEntityId), { short: true }), [daftarPt, asalEntityId]);
  const ubahPt = (id) => onChange?.({ entityId: id, salesId: "", salesName: "" });
  const ubahSales = (id) => onChange?.({ entityId, salesId: id, salesName: users.find((u) => u.id === id)?.name || "" });
  const perluPt = pilihPt && ptWajib && !entityId;

  return (
    <div className="space-y-3">
      {pilihPt && (
        <div>
          <label className="mb-1 block text-fs-12 font-medium text-kn-text-2">PT tujuan</label>
          <KNSelect value={entityId} onValueChange={ubahPt} className="field" data-testid={`${testId}-pt`}
            placeholder={ptWajib ? "Pilih PT tujuan" : "PT sekarang"} options={opsiPt} />
        </div>
      )}
      <div>
        <label className="mb-1 block text-fs-12 font-medium text-kn-text-2">Sales tujuan</label>
        <KNSelect value={salesId} onValueChange={ubahSales} className="field" data-testid={salesTestId || `${testId}-sales`}
          disabled={perluPt}
          placeholder={perluPt ? "Pilih PT tujuan dulu" : loading ? "Memuat sales…" : "Pilih sales tujuan"}
          options={salesTujuanOptions(users, excludeSalesId)} />
      </div>
    </div>
  );
}
