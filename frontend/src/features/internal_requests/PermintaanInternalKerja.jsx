/** Permintaan internal di panel Meja Admin Sales: dokumennya dimuat, lalu diputus lewat `PermintaanInternalRincian` yang sama dengan layarnya. */
import { useEffect, useState } from "react";
import EmptyState from "../../components/EmptyState";
import PermintaanInternalRincian from "./PermintaanInternalRincian";
import { getInternalRequest } from "./internalRequestsApi";

export default function PermintaanInternalKerja({ id, canDecide, currentUser, onDone, onGagal }) {
  const [doc, setDoc] = useState(null);
  const [galat, setGalat] = useState(null);
  const [ulang, setUlang] = useState(0);
  useEffect(() => {
    let hidup = true;
    getInternalRequest(id).then((d) => { if (hidup) { setDoc(d); setGalat(null); } }).catch((e) => { if (hidup) setGalat(e); });
    return () => { hidup = false; };
  }, [id, ulang]);
  if (galat) return <EmptyState kind="error" what="permintaan" error={galat} onRetry={() => setUlang((n) => n + 1)} />;
  if (!doc) return <EmptyState kind="loading" what="permintaan" />;
  return <PermintaanInternalRincian req={doc} canDecide={canDecide} currentUser={currentUser} onClose={() => {}} onChanged={(pesan) => onDone(pesan)} onGagal={onGagal} />;
}
