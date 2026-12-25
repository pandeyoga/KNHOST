/** IkutTersimpan — isian hasil yang tidak punya kotak di layar ini (mis. yard per grade di HP) tetapi ikut tersimpan bersama hasilnya.
 *  Ditulis terang-terangan supaya yang tersimpan sama dengan yang dilihat, dan bisa dikosongkan. */
import Button from "../../components/Button";
import { ikutTersimpan } from "./isianHasil";

export default function IkutTersimpan({ part, isi, kunci, onKosongkan, testId = "ikut-tersimpan" }) {
  const teks = ikutTersimpan(part, isi, kunci);
  return teks ? <p className="notice-bar info justify-between gap-2" data-testid={testId}><span className="min-w-0 break-words">Ikut tersimpan: {teks}.</span>
    <Button jenis="teks" className="btn-touch shrink-0" onClick={onKosongkan} testId={`${testId}-kosongkan`}>Kosongkan</Button></p> : null;
}
