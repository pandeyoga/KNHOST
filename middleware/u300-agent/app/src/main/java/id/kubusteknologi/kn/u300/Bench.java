package id.kubusteknologi.kn.u300;

import android.content.Context;
import android.database.sqlite.SQLiteDatabase;
import android.os.Build;
import android.os.SystemClock;
import android.provider.Settings;
import android.util.Log;
import com.rscja.deviceapi.RFIDWithUHFA4;
import com.rscja.deviceapi.entity.AntennaConnectState;
import com.rscja.deviceapi.entity.AntennaPowerEntity;
import com.rscja.deviceapi.entity.AntennaState;
import com.rscja.deviceapi.entity.FastInventoryEntity;
import com.rscja.deviceapi.entity.GPIStateEntity;
import com.rscja.deviceapi.entity.Gen2Entity;
import com.rscja.deviceapi.entity.InventoryParameter;
import com.rscja.deviceapi.enums.AntennaEnum;
import org.json.*;
import java.io.BufferedReader;
import java.io.File;
import java.io.FileOutputStream;
import java.io.FileReader;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.atomic.AtomicLong;
import id.kubusteknologi.kn.u300.core.*;

/**
 * Mode diagnostik UJI MEJA K-RFID-03 (audit §7, 9 butir; audit pra-perangkat 10 Des RB-01…RB-11). Dijalankan operator
 * ber-PIN saat layanan agent BERHENTI (modul UHF dipakai eksklusif). Pengaman perangkat: butir pemancar hanya memakai
 * port yang dipilih operator (port tanpa antena ditolak, port lain dimatikan, baca-balik wajib), pada daya uji yang
 * dibaca balik (di atas isian → tidak memancar), dan HANYA pada region yang terbukti 920–923 MHz oleh butir 5 di mode +
 * sesi + boot ini ({@link BenchRegion}, B1 audit 18 Des; bukti pita butir 5 = satu-satunya pancaran sebelum bukti);
 * Gen2, daya dan status antena asal dikembalikan di finally, region juga — kecuali region yang baru terbukti di butir 5
 * (dibiarkan terpasang).
 * Berhenti inventory dibuktikan dengan callback sunyi (stopInventory() SDK selalu true). Setiap butir mencatat data
 * mentah + ringkasan otomatis ke tabel {@code bench}, satu baris logcat {@code KNBench}, dan berkas hasil sesi di
 * penyimpanan eksternal aplikasi. Tidak ada butir yang menyatakan "lulus" sendiri — kesimpulan = keputusan tim
 * (K-RFID-03 tetap terbuka). Mode SIMULASI menghasilkan data tiruan hanya untuk menguji alur layar & ekspor.
 */
final class Bench {
    interface Progress {void update(String text);}
    static final String TAG="KNBench";
    static final String[] TITLES={
        "1. Format nomor antena getAnt()",
        "2. Format RSSI getRssi() pada locale perangkat",
        "3. Arti getCount(), phase & frequency point, cap waktu SDK",
        "4. Nilai bawaan Gen2 (session/target/Q), TagFocus, FastID; persistensi (tidak memancar)",
        "5. Region kandidat 63 (0x3F): bukti pita 920–923 MHz & versi firmware UHF",
        "6. Rentang & langkah daya per port + baca-balik (tidak memancar)",
        "7. Laju callback (port terpilih, session 0; ≥ 20 tag agar representatif)",
        "8. GPI/GPO: pemetaan terminal, level idle, latensi polling, tepi sinar",
        "9. Layanan UHF bawaan U300 — WAJIB pertama setelah reboot"};
    static final String[] INSTRUCTIONS={
        "HANYA centang port yang terpasang antena atau terminator 50 Ω (port tanpa antena tidak boleh memancar). Taruh tag di depan antena port terpilih. Uji mengaktifkan HANYA port terpilih pada daya uji (baca-balik), membaca 5 dtk, mencatat string mentah getAnt() + hasil parse agent, lalu mengembalikan status antena & daya asal. Pemetaan port: pindahkan antena antar-port HANYA saat uji tidak berjalan, lalu ulangi butir ini per port.",
        "Pakai locale perangkat yang akan dipakai operasional (Pengaturan › Bahasa). Uji membaca 5 dtk pada port terpilih (daya uji) dan mencatat string RSSI mentah, jumlah \"N/A\", desimal koma, dan hasil parse; min/maks hanya dari bacaan sah (tanpa bacaan sah = kosong).",
        "Taruh tag di depan antena port terpilih. Session 0 / target A disetel + dibaca balik (dikembalikan sesudahnya). Uji membaca 5 dtk (bawaan) lalu 5 dtk dengan InventoryParameter phase+frequency, menunggu callback sunyi di antaranya. Dicatat sebaran getCount() (SDK tidak mengisinya: selalu 1), phase/frekuensi min–maks per putaran, dan selisih getTimestamp() (jam Android saat parse SDK, BUKAN jam reader) vs jam callback.",
        "Tidak memancar. Jalankan SEBELUM dan SESUDAH aplikasi demo vendor dipakai. Uji membaca getGen2/getTagFocus/getFastId/getRFLink/region, lalu free()+init() dan membaca ulang. Centang 'terapkan profil' untuk menguji set + baca-balik setelan radio profil tersimpan (TIDAK dikembalikan; butuh profil dari ERP).",
        "Selalu: getVersion/getHardwareVersion/getFrequencyMode (tidak memancar) — jalankan dulu TANPA izin (baca saja). Bila 'izinkan set region' dicentang: kode region isian hanya kandidat tercatat ("+BenchRegion.candidatesText()+"; kode lain hanya dengan centang 'kode di luar daftar kandidat' + alasan ≥ "+BenchRegion.MIN_OVERRIDE_REASON+" huruf, tercatat) diset + baca-balik, daya & antena aktif dibaca ULANG (berubah karena ganti region → tidak memancar), lalu inventory "+BenchRegion.PROOF_MS/1000+" dtk di SATU port terpilih (port terkecil) pada daya uji dengan frequency point. TERBUKTI hanya bila ≥ "+BenchRegion.MIN_READS+" bacaan berfrekuensi, ≥ "+BenchRegion.MIN_DISTINCT+" frekuensi berbeda, sebaran ≥ "+BenchRegion.MIN_SPAN_KHZ/1000.0+" MHz, DAN semuanya 920–923 MHz → region DIBIARKAN terpasang dan tercatat terbukti untuk mode + sesi + boot ini (syarat butir pemancar 1/2/3/7/8). Cakupan kurang (ulangi dengan tag tepat di depan antena) atau ada frekuensi di luar 920–923 → region asal DIKEMBALIKAN, STOP (jangan lanjut butir pemancar; catat di KEPUTUSAN K-RFID-05). 'accepted' saja tidak membuktikan pita; kesimpulan pita = keputusan tim. Butuh tag di depan antena.",
        "Tidak memancar. Hanya port terpilih yang daya asalnya terbaca: set 5/10/15/16/20/25/26/30/33 dBm per langkah + baca-balik, lalu nilai asal dikembalikan (juga bila gagal di tengah). Port yang dayanya tidak terbaca dilewati.",
        "HANYA port yang terpasang antena atau terminator 50 Ω. Isi jumlah tag di depan antena: < 20 = uji asap saja (ditandai tidak representatif). Session 0 / target A disetel + dibaca balik lalu dikembalikan. Tiga putaran 10 dtk — (a) callback kosong, (b) callback menulis SQLite per bacaan (pola 0.4), (c) callback → antrean RAM agent 0.5 — dengan jeda sampai callback sunyi di antaranya. Dicatat bacaan/s, tag unik, bacaan terbuang.",
        "Sambungkan photo-eye/relay sesuai wiring (input GPI maks 12 V / 50 mA). Uji: level idle GPI1–4, lama panggilan inputStatus() saat inventory mati, lalu saat inventory menyala HANYA bila ada port terpilih (tanpa port = dilewati, tidak memancar), lalu 15 dtk merekam tepi — potong sinar A lalu B. Centang 'uji GPO' untuk menyalakan output 1–4 bergantian (1,5 dtk).",
        "WAJIB pertama setelah reboot, SEBELUM butir lain dan sebelum layanan agent dimulai: setiap init() (butir lain, agent) ikut mematikan layanan bawaan dan mengotori hasil. Dicatat sys.uhf.service.enable, paket cn.cw.uhf.tcpserver, port 9160/9260/8080 sebelum init(), sesaat, 1 dtk dan 5 dtk sesudah init(), lama init(), status koneksi SDK, dan jumlah init() uji meja sejak boot."};
    static final String TIMESTAMP_SOURCE="Android System.currentTimeMillis() saat SDK mem-parse bacaan (bukan jam reader)";
    static final String COUNT_NOTE="SDK tidak mengisi count di jalur UART ini (bawaan 1) — bukan jumlah bacaan per tag";
    /** Penolakan pengaman: tidak ada inventory yang dijalankan oleh langkah yang ditolak. */
    static final class Refused extends Exception{Refused(String m){super(m);}}

    private final Context ctx;private final Journal db;private final boolean sim;final String run;
    private int item;
    // Status asal untuk restore() — satu objek Bench per butir.
    private List<AntennaState> antsBefore;private boolean antennaTouched;
    private final Map<Integer,Integer> powerBefore=new TreeMap<>();private final Set<Integer> powerTouched=new TreeSet<>();
    private Map<String,Integer> gen2Before;private boolean gen2Touched;
    private int regionBefore=-1;private boolean regionTouched;
    /** B1: region yang baru terbukti 920–923 MHz di butir 5 → TIDAK dikembalikan di {@link #restore} (-1 = tidak ada). */
    private int regionKept=-1;
    /** B1: region terbukti untuk mode + sesi + boot ini (opsi {@link BenchRegion#OPTION}; -1 = belum ada). */
    private int provenRegion=-1;
    private boolean freed;
    /** startInventoryTag pernah dipanggil → modul di-free() sebelum setelan asal dipulihkan (review I-2). */
    private boolean inventoryStarted;
    Bench(Context ctx,Journal db,boolean sim,String run){this.ctx=ctx;this.db=db;this.sim=sim;this.run=run;}

    static String mode(boolean sim){return sim?"SIMULASI":"PERANGKAT";}
    static JSONObject device(){return Json.obj("model",Build.MODEL,"manufacturer",Build.MANUFACTURER,"android",Build.VERSION.RELEASE,"sdk_int",Build.VERSION.SDK_INT,"fingerprint",Build.FINGERPRINT,"locale",Locale.getDefault().toLanguageTag(),"app_build",BuildConfig.VERSION_NAME);}
    private static void put(JSONObject o,String k,Object v){try{o.put(k,v==null?JSONObject.NULL:v);}catch(JSONException e){throw new IllegalStateException(e);}}
    private static String err(Throwable e){return e.getClass().getSimpleName()+": "+e.getMessage();}
    private static Set<Integer> selection(JSONObject o){return BenchPorts.selection(o.optJSONArray("ports"));}
    private static boolean ignore(JSONObject o){return o.optBoolean("ignore_connect_state");}
    /** Operator sudah mencocokkan status "terdeteksi" dengan kabel nyata di sesi ini (review I-1). */
    private static boolean confirmed(JSONObject o){return o.optBoolean("connect_state_confirmed");}
    private static int cap(JSONObject o){return BenchPower.sanitize(o.optInt("bench_power_dbm",BenchPower.DEFAULT_DBM));}

    JSONObject runItem(int item,JSONObject options,Progress progress){
        this.item=item;this.provenRegion=options.optInt(BenchRegion.OPTION,-1);
        JSONObject row=Json.obj("kind","hasil_otomatis","run",run,"item",item,"step",BenchPlan.step(item),"title",TITLES[item-1],"mode",mode(sim),"instructions",INSTRUCTIONS[item-1],"options",options,"started_at",Json.now(),"device",device(),"source",sim?"SIMULASI — bukan hasil perangkat":"PERANGKAT");
        JSONObject data=new JSONObject();
        try{
            if(sim)simulated(item,options,data);else real(item,options,progress,data);
            put(row,"status",data.optBoolean("needs_operator",true)?"butuh_pengamatan_operator":"selesai_otomatis");
        }catch(Refused e){
            put(row,"status","ditolak");put(row,"error",e.getMessage());
        }catch(Throwable e){
            put(row,"status","gagal");put(row,"error",err(e));
        }
        put(row,"data",data);
        if(data.has("restore_ok"))put(row,"restore_ok",data.optBoolean("restore_ok"));
        put(row,"finished_at",Json.now());
        db.addBench(run,item,row);
        Log.i(TAG,summary(row));
        return row;
    }
    void note(int item,String verdict,String note){
        db.addBench(run,item,Json.obj("kind","catatan_operator","run",run,"item",item,"title",TITLES[item-1],"mode",mode(sim),"at",Json.now(),"verdict",verdict,"note",Parse.clip(note,2000)));
        Log.i(TAG,"run="+run+" butir="+item+" mode="+mode(sim)+" catatan_operator verdict="+verdict);
    }
    /** Satu baris logcat per butir (RL-03): {@code adb logcat -s KNBench}. */
    static String summary(JSONObject row){
        JSONObject d=row.optJSONObject("data");
        return "run="+row.optString("run")+" butir="+row.optInt("item")+" mode="+row.optString("mode")+" status="+row.optString("status")
            +(row.has("error")?" error="+Parse.clip(row.optString("error"),300):"")+(row.has("restore_ok")?" restore_ok="+row.optBoolean("restore_ok"):"")
            +" data="+Parse.clip(d==null?"-":d.toString(),700);
    }
    static JSONObject export(Journal db,String run,boolean sim){
        JSONArray rows=new JSONArray();
        List<JSONObject> list=run==null?db.rows("SELECT body FROM bench ORDER BY id"):db.rows("SELECT body FROM bench WHERE run=? ORDER BY id",run);
        for(JSONObject r:list)rows.put(Json.parse(r.optString("body")));
        JSONArray order=new JSONArray();for(int i:BenchPlan.ORDER)order.put(i);
        return Json.obj("kind","kn_u300_uji_meja","schema_version",2,"mode",mode(sim),"run",run==null?"semua":run,"recommended_order",order,
            "decision","K-RFID-03 (terbuka — hasil ini bahan keputusan tim, bukan kelulusan otomatis)","generated_at",Json.now(),"device",device(),"rows",rows);
    }
    /** Folder berkas hasil: /sdcard/Android/data/&lt;paket&gt;/files/bench (adb pull, tanpa pemilih berkas). */
    static String folder(Context ctx){File base=ctx.getExternalFilesDir(null);return base==null?null:new File(base,"bench").getAbsolutePath();}
    /** RL-03: hasil sesi ini (semua butir + catatan) ditulis ulang setiap selesai butir/catatan. */
    String writeRunFile(){return write(BenchPlan.fileName(run,sim),export(db,run,sim));}
    String writeAllFile(){return write(BenchPlan.allFileName(sim),export(db,null,sim));}
    private String write(String name,JSONObject body){
        try{
            String path=folder(ctx);if(path==null)throw new IOException("penyimpanan eksternal aplikasi tidak tersedia");
            File dir=new File(path);if(!dir.isDirectory()&&!dir.mkdirs())throw new IOException("folder tidak bisa dibuat");
            File tmp=new File(dir,name+".tmp"),out=new File(dir,name);
            try(FileOutputStream f=new FileOutputStream(tmp)){f.write(body.toString(2).getBytes(StandardCharsets.UTF_8));f.getFD().sync();}
            if(!tmp.renameTo(out))throw new IOException("rename gagal");
            return out.getAbsolutePath();
        }catch(Throwable e){Log.w(TAG,"Berkas hasil gagal ditulis ("+name+"): "+e);return null;}
    }

    // ------------------------------------------------------------------ boot & init() (RB-05)
    /** Identitas boot: /proc boot_id; cadangan Settings.Global.BOOT_COUNT; terakhir jam mulai boot (menit). */
    static String bootId(Context ctx){
        try(BufferedReader r=new BufferedReader(new FileReader("/proc/sys/kernel/random/boot_id"))){String v=r.readLine();if(v!=null&&!v.trim().isEmpty())return v.trim();}catch(Throwable ignored){/* tidak terbaca */}
        try{return "boot_count:"+Settings.Global.getInt(ctx.getContentResolver(),Settings.Global.BOOT_COUNT);}catch(Throwable ignored){/* tidak tersedia */}
        return BenchPlan.WALL_BOOT_PREFIX+(System.currentTimeMillis()-SystemClock.elapsedRealtime())/60000;
    }
    private long initsSinceBoot(String boot){return BenchPlan.initsBefore(db.state("bench_boot",""),db.state("bench_inits","0"),boot);}
    /** init() SDK mematikan layanan UHF bawaan sebagai efek samping → hitung init() per boot (uji meja di sini; layanan
     *  agent mode nyata menambah penghitung yang sama, AgentService). */
    private void countInit(){String boot=bootId(ctx);long n=initsSinceBoot(boot);db.setState("bench_boot",boot);db.setState("bench_inits",String.valueOf(n+1));}

    // ------------------------------------------------------------------ perangkat
    private RFIDWithUHFA4 open() throws Exception{RFIDWithUHFA4 s=RFIDWithUHFA4.getInstance();countInit();if(!s.init(ctx))throw new Exception("init() gagal — modul UHF mungkin dipegang layanan bawaan (lihat butir 9)");return s;}
    private static AntennaEnum ant(int port){AntennaEnum a=AntennaEnum.getValue(port);if(a==null)throw new IllegalArgumentException("Port "+port+" di luar 1..16");return a;}
    private static Map<Integer,Boolean> connectState(RFIDWithUHFA4 s,JSONObject data){
        Map<Integer,Boolean> m=new TreeMap<>();
        try{List<AntennaConnectState> l=s.getAntennaConnectState();
            if(l==null)put(data,"connect_state_error","getAntennaConnectState() null");
            else for(AntennaConnectState c:l)if(c!=null&&c.getAntennaName()!=null)m.put(c.getAntennaName().getValue(),c.isConnected());
        }catch(Throwable e){put(data,"connect_state_error",err(e));}
        return m;
    }
    private static Map<Integer,Boolean> enabledMap(List<AntennaState> l){Map<Integer,Boolean> m=new TreeMap<>();if(l!=null)for(AntennaState a:l)if(a!=null&&a.getAntennaName()!=null)m.put(a.getAntennaName().getValue(),a.isEnable());return m;}
    private static List<AntennaState> copy(List<AntennaState> l){List<AntennaState> c=new ArrayList<>();for(AntennaState a:l)c.add(new AntennaState(a.getAntennaName(),a.isEnable()));return c;}
    private static Map<Integer,Integer> powerList(RFIDWithUHFA4 s,JSONObject data){
        Map<Integer,Integer> m=new TreeMap<>();
        try{List<AntennaPowerEntity> l=s.getAntennaPower();if(l==null)put(data,"power_list_error","getAntennaPower() null");else for(AntennaPowerEntity e:l)if(e!=null&&e.getAnt()!=null)m.put(e.getAnt().getValue(),e.getPower());}
        catch(Throwable e){put(data,"power_list_error",err(e));}
        return m;
    }

    /** Status port untuk dialog butir (TIDAK memancar): init → status sambungan, enable, daftar daya, region → free. */
    JSONObject probe(){
        JSONObject out=new JSONObject();
        if(sim){
            Map<Integer,Integer> power=new TreeMap<>();for(int p=1;p<=4;p++)power.put(p,30);
            Map<Integer,Boolean> enabled=new TreeMap<>();for(int p=1;p<=BenchPorts.SDK_PORTS;p++)enabled.put(p,true);
            put(out,"connected",BenchPorts.json(simConnected()));put(out,"enabled",BenchPorts.json(enabled));put(out,"power",BenchPorts.json(power));put(out,"region",2);put(out,"simulated",true);
        }else{
            RFIDWithUHFA4 s=null;
            try{s=open();put(out,"connected",BenchPorts.json(connectState(s,out)));put(out,"enabled",BenchPorts.json(enabledMap(s.getANT())));put(out,"power",BenchPorts.json(powerList(s,out)));put(out,"region",s.getFrequencyMode());}
            catch(Throwable e){put(out,"error",err(e));}
            finally{if(s!=null)try{s.free();}catch(Throwable ignored){/* bebaskan modul */}}
        }
        put(out,"at",Json.now());
        return out;
    }

    private void real(int item,JSONObject o,Progress p,JSONObject data) throws Exception{
        if(item==9){builtin(data,p);return;}
        p.update("init() SDK…");
        RFIDWithUHFA4 s=open();
        try{
            switch(item){
                case 1:case 2:portFormat(s,item,o,p,data);break;
                case 3:countPhase(s,o,p,data);break;
                case 4:s=gen2Defaults(s,o,p,data);break;
                case 5:region(s,o,p,data);break;
                case 6:powerSweep(s,o,p,data);break;
                case 7:rate(s,o,p,data);break;
                case 8:gpio(s,o,p,data);break;
                default:throw new IllegalArgumentException("Butir 1..9");
            }
        }finally{
            // Review I-2: setelan asal (bisa 30 dBm / semua port) tidak boleh ditulis saat RF mungkin masih menyala →
            // free() dulu bila inventory pernah dimulai, init ulang hanya untuk memulihkan, lalu free().
            boolean reinitFailed=false;
            for(BenchTeardown.Step step:BenchTeardown.plan(inventoryStarted,freed,touched())){
                switch(step){
                    case FREE_RF:try{s.free();}catch(Throwable ignored){/* RF mati */}freed=true;put(data,"rf_off_before_restore",true);break;
                    case REINIT:{boolean again;try{countInit();again=s.init(ctx);}catch(Throwable e){again=false;}put(data,"reinit_for_restore",again);reinitFailed=!again;break;}
                    case RESTORE:if(reinitFailed)restoreImpossible(data);else restore(s,data,p);break;
                    default:try{s.free();}catch(Throwable ignored){/* bebaskan modul */}break;
                }
            }
        }
    }
    private boolean touched(){return antennaTouched||!powerTouched.isEmpty()||gen2Touched||regionTouched;}
    /** Region asal dikembalikan hanya bila butir ini menyetel region DAN region itu tidak terbukti (B1). */
    private boolean regionRestore(){return regionTouched&&regionKept<0;}
    private void restoreImpossible(JSONObject data){
        put(data,"restore",Json.obj("error","init ulang gagal — setelan asal TIDAK dikembalikan; pulihkan manual dari radio_at_start/antennas_before/gen2_before (juga di logcat KNBench)."));
        put(data,"restore_ok",false);Log.w(TAG,"pulih butir "+item+" run="+run+" GAGAL: init ulang gagal");
    }
    /** Mulai inventory; ditandai SEBELUM panggilan SDK agar penutupan mem-free() modul walau start melempar. */
    private boolean tryStart(RFIDWithUHFA4 s,InventoryParameter param){inventoryStarted=true;return param==null?s.startInventoryTag():s.startInventoryTag(param);}
    private void start(RFIDWithUHFA4 s,InventoryParameter param) throws Exception{if(!tryStart(s,param))throw new Exception("startInventoryTag gagal");}

    /**
     * RB-01/RB-02: status asal dicatat (juga satu baris logcat untuk pemulihan manual), pilihan diperiksa ulang
     * terhadap status sambungan TERBARU, lalu — untuk butir pemancar — region aktif wajib = region terbukti butir 5
     * (B1; dilewati hanya untuk bukti pita butir 5 sendiri), HANYA port terpilih aktif (setANT + baca-balik) dan daya uji
     * diterapkan + dibaca balik. Semua perubahan dikembalikan di {@link #restore}.
     */
    private Set<Integer> prepare(RFIDWithUHFA4 s,Set<Integer> selected,boolean ignoreConnect,int cap,boolean transmitting,boolean confirmedSession,JSONObject data,Progress p) throws Exception{
        p.update("Membaca status sambungan, antena, daya & region asal…");
        Map<Integer,Boolean> connected=connectState(s,data);
        List<AntennaState> before=s.getANT();
        antsBefore=before==null?null:copy(before);
        Map<Integer,Boolean> enabledBefore=enabledMap(before);
        int region=s.getFrequencyMode();
        for(int port:selected)if(port>=1&&port<=BenchPorts.SDK_PORTS)powerBefore.put(port,s.getAntennaPower(ant(port)));
        put(data,"connect_state",BenchPorts.json(connected));put(data,"antennas_before",BenchPorts.json(enabledBefore));
        put(data,"radio_at_start",Json.obj("region",region,"power_dbm",BenchPorts.json(powerBefore)));
        put(data,"ports_selected",BenchPorts.array(selected));put(data,"ignore_connect_state",ignoreConnect);put(data,"connect_state_confirmed",confirmedSession);
        Log.i(TAG,"asal butir "+item+" run="+run+": region="+region+" daya="+powerBefore+" antena_aktif="+BenchPorts.join(BenchPorts.enabled(enabledBefore))+" (pulihkan manual bila aplikasi dihentikan paksa)");
        String refusal=BenchPorts.refusal(selected,connected,ignoreConnect,transmitting,confirmedSession);
        if(refusal!=null)throw new Refused(refusal);
        if(!transmitting)return selected;
        if(item!=5){
            // B1: sebelum setANT/daya/inventory apa pun — region aktif (baca SDK di atas) wajib = region terbukti butir 5.
            String regionRefusal=BenchRegion.refusal(provenRegion,region);
            put(data,"region_check",Json.obj("current",region,"proven",provenRegion<0?null:provenRegion,"ok",regionRefusal==null));
            if(regionRefusal!=null)throw new Refused(regionRefusal);
        }
        if(before==null||before.isEmpty())throw new Refused("getANT() kosong — status antena tidak bisa dipastikan, tidak memancar.");
        p.update("Mengaktifkan HANYA port "+BenchPorts.join(selected)+" (port lain dimatikan) + baca-balik…");
        List<Integer> sdkPorts=new ArrayList<>();for(AntennaState a:before)sdkPorts.add(a.getAntennaName().getValue());
        Map<Integer,Boolean> mask=BenchPorts.enableOnly(sdkPorts,selected);
        List<AntennaState> want=new ArrayList<>();
        for(AntennaState a:before)want.add(new AntennaState(a.getAntennaName(),Boolean.TRUE.equals(mask.get(a.getAntennaName().getValue()))));
        antennaTouched=true;
        boolean setOk=s.setANT(want);
        Map<Integer,Boolean> readback=enabledMap(s.getANT());
        put(data,"antennas_set_ok",setOk);put(data,"antennas_readback",BenchPorts.json(readback));
        if(!setOk||!BenchPorts.readbackMatches(readback,selected))throw new Refused("setANT/baca-balik antena tidak cocok dengan port terpilih "+BenchPorts.join(selected)+" — tidak memancar.");
        p.update("Menyetel daya uji "+cap+" dBm ke port "+BenchPorts.join(selected)+" + baca-balik…");
        Map<Integer,Integer> rb=new TreeMap<>();JSONArray steps=new JSONArray();
        for(int port:selected){powerTouched.add(port);boolean ok=s.setAntennaPower(ant(port),cap);int r=s.getAntennaPower(ant(port));rb.put(port,r);steps.put(Json.obj("port",port,"set",cap,"ok",ok,"readback",r));}
        put(data,"bench_power_dbm",cap);put(data,"bench_power_set",steps);
        String powerRefusal=BenchPower.refusal(BenchPower.violations(rb,selected,cap),cap);
        if(powerRefusal!=null)throw new Refused(powerRefusal);
        put(data,"radio_active",Json.obj("region",s.getFrequencyMode(),"ports",BenchPorts.array(selected),"power_dbm",BenchPorts.json(rb)));
        return selected;
    }

    /** RB-07/RB-08: session 0 / target A + baca-balik sebelum putaran; dikembalikan di {@link #restore}. */
    private void session0(RFIDWithUHFA4 s,JSONObject data,Progress p) throws Exception{
        p.update("Menyetel session 0 / target A + baca-balik…");
        Gen2Entity g=s.getGen2();Map<String,Integer> before=Reader.gen2Map(g);
        if(g==null||before==null)throw new Refused("getGen2() null — session tidak bisa dipastikan, tidak memancar.");
        put(data,"gen2_before",new JSONObject(before));
        if(BenchPlan.session0(before)){put(data,"gen2_session","sudah session 0 / target A");return;}
        Log.i(TAG,"asal gen2 butir "+item+" run="+run+": query_session="+before.get("query_session")+" query_target="+before.get("query_target")+" gen2="+before+" (pulihkan manual bila aplikasi dihentikan paksa)");
        gen2Before=before;gen2Touched=true;
        g.setQuerySession(0);g.setQueryTarget(0);
        boolean ok=s.setGen2(g);Map<String,Integer> after=Reader.gen2Map(s.getGen2());
        put(data,"gen2_set_ok",ok);put(data,"gen2_after",after==null?null:new JSONObject(after));
        if(!ok||!BenchPlan.session0(after))throw new Refused("Session 0 / target A tidak terbaca-balik — tidak memancar.");
        put(data,"gen2_session","session 0 / target A disetel (dikembalikan sesudah uji)");
    }

    /**
     * Kembalikan semua yang diubah butir ini (region, Gen2, daya, status antena) — dari penutupan {@link BenchTeardown},
     * tidak melempar. B1: region yang baru terbukti 920–923 MHz di butir 5 TIDAK dikembalikan (hanya dibaca ulang).
     */
    private void restore(RFIDWithUHFA4 s,JSONObject data,Progress p){
        if(!touched())return;
        JSONObject r=new JSONObject();boolean ok=true;
        try{p.update(regionKept>=0?"Mengembalikan setelan asal (Gen2/daya/antena; region terbukti dibiarkan)…":"Mengembalikan setelan asal (region/Gen2/daya/antena)…");}catch(Throwable ignored){/* progres opsional */}
        if(regionRestore()){try{boolean set=s.setFrequencyMode(regionBefore);int rb=s.getFrequencyMode();ok&=set&&rb==regionBefore;put(r,"region",Json.obj("to",regionBefore,"ok",set,"readback",rb));}catch(Throwable e){ok=false;put(r,"region_error",err(e));}}
        else if(regionTouched){
            // Region terbukti dibiarkan: bukan kegagalan pemulihan. Baca ulang sesudah free()+init() = bukti region bertahan.
            int rb;try{rb=s.getFrequencyMode();}catch(Throwable e){rb=-1;}
            boolean persisted=rb==regionKept;
            put(r,"region",Json.obj("kept",regionKept,"not_restored_to",regionBefore,"readback",rb,"persisted",persisted,"note","terbukti 920–923 MHz di butir 5 — dibiarkan terpasang, tidak dikembalikan"));
            put(data,"region_persisted_after_reinit",persisted);
            if(!persisted)put(data,"region_message",data.optString("region_message")+" PERHATIAN: sesudah free()+init() region terbaca "+rb+" (bukan "+regionKept+") — butir pemancar berikutnya akan DITOLAK; catat di pengamatan butir 5.");
        }
        if(gen2Touched&&gen2Before!=null){
            try{Gen2Entity g=s.getGen2();boolean set=false;
                if(g!=null){g.setQuerySession(gen2Before.get("query_session"));g.setQueryTarget(gen2Before.get("query_target"));set=s.setGen2(g);}
                Map<String,Integer> rb=Reader.gen2Map(s.getGen2());
                boolean good=set&&rb!=null&&Objects.equals(rb.get("query_session"),gen2Before.get("query_session"))&&Objects.equals(rb.get("query_target"),gen2Before.get("query_target"));ok&=good;
                put(r,"gen2",Json.obj("to",Json.obj("query_session",gen2Before.get("query_session"),"query_target",gen2Before.get("query_target")),"ok",set,"readback",rb==null?null:new JSONObject(rb)));
            }catch(Throwable e){ok=false;put(r,"gen2_error",err(e));}
        }
        JSONObject pw=new JSONObject();
        for(int port:powerTouched){
            Integer orig=powerBefore.get(port);
            try{if(orig==null||orig<0){ok=false;put(pw,String.valueOf(port),Json.obj("to",orig,"note","daya asal tidak terbaca — tidak dikembalikan"));continue;}
                boolean set=s.setAntennaPower(ant(port),orig);int rb=s.getAntennaPower(ant(port));ok&=set&&rb==orig;put(pw,String.valueOf(port),Json.obj("to",orig,"ok",set,"readback",rb));
            }catch(Throwable e){ok=false;put(pw,String.valueOf(port),Json.obj("error",err(e)));}
        }
        if(pw.length()>0)put(r,"power_dbm",pw);
        if(antennaTouched&&antsBefore!=null&&!antsBefore.isEmpty()){
            try{boolean set=s.setANT(copy(antsBefore));Map<Integer,Boolean> rb=enabledMap(s.getANT());boolean good=set&&rb.equals(enabledMap(antsBefore));ok&=good;put(r,"antennas",Json.obj("ok",set,"match",good,"readback",BenchPorts.json(rb)));}
            catch(Throwable e){ok=false;put(r,"antennas_error",err(e));}
        }
        put(data,"restore",r);put(data,"restore_ok",ok);
        Log.i(TAG,"pulih butir "+item+" run="+run+" ok="+ok+": "+Parse.clip(r.toString(),800));
    }

    /** Jejak callback satu putaran: waktu callback terakhir & jumlah callback sesudah stop (sisa buffer SDK). */
    private static final class Tap{final AtomicLong last=new AtomicLong(),late=new AtomicLong(),hits=new AtomicLong();volatile long stopAt=Long.MAX_VALUE;void hit(){long now=SystemClock.elapsedRealtime();last.set(now);hits.incrementAndGet();if(now>=stopAt)late.incrementAndGet();}}
    private static final class Read{String epc,ant,rssi;int count,phase;float freq;long ts,wall;}
    /**
     * RB-07/RL-01: stopInventory() selalu true (SDK) → tunggu callback sunyi ≥ 1 dtk (maks 3 dtk); lewat → free() (RF mati),
     * butir gagal. Sunyi tanpa callback sama sekali BUKAN bukti berhenti (tanpa tag) — dicatat "tidak terbukti".
     */
    private void stopAndWait(RFIDWithUHFA4 s,Tap tap,JSONObject round) throws Exception{
        tap.stopAt=SystemClock.elapsedRealtime();
        s.stopInventory();
        CallbackSilence quiet=CallbackSilence.standard();
        while(true){
            long now=SystemClock.elapsedRealtime();
            CallbackSilence.State st=quiet.state(tap.stopAt,tap.last.get(),now);
            if(st==CallbackSilence.State.WAIT){SystemClock.sleep(50);continue;}
            long last=tap.last.get();
            put(round,"stop_to_quiet_ms",now-tap.stopAt);put(round,"callbacks_after_stop",tap.late.get());put(round,"last_callback_after_stop_ms",last>tap.stopAt?last-tap.stopAt:0);
            put(round,"callbacks_in_round",tap.hits.get());
            if(st==CallbackSilence.State.QUIET){put(round,"stop_confirmed",CallbackSilence.stopProven(st,tap.hits.get())?"terbukti: callback berhenti "+quiet.quietMs+" ms":"tidak terbukti (tanpa tag/callback di putaran ini; modul di-free sebelum pemulihan)");return;}
            try{s.free();}catch(Throwable ignored){/* RF mati */}
            freed=true;put(round,"stop_confirmed",false);
            throw new Exception("Callback masih datang "+quiet.maxMs+" ms setelah stopInventory() — modul di-free (RF mati), butir gagal.");
        }
    }
    private List<Read> inventory(RFIDWithUHFA4 s,long ms,InventoryParameter param,JSONObject round) throws Exception{
        List<Read> out=Collections.synchronizedList(new ArrayList<>());Tap tap=new Tap();
        s.setInventoryCallback(t->{try{tap.hit();if(t!=null&&out.size()<20000){Read r=new Read();r.epc=t.getEPC();r.ant=t.getAnt();r.rssi=t.getRssi();r.count=t.getCount();r.phase=t.getPhase();r.freq=t.getFrequencyPoint();r.ts=t.getTimestamp();r.wall=System.currentTimeMillis();out.add(r);}}catch(Throwable ignored){/* jangan lempar ke thread SDK */}});
        start(s,param);
        SystemClock.sleep(ms);
        stopAndWait(s,tap,round);
        synchronized(out){return new ArrayList<>(out);}
    }

    // ------------------------------------------------------------------ butir
    private void portFormat(RFIDWithUHFA4 s,int item,JSONObject o,Progress p,JSONObject data) throws Exception{
        Set<Integer> ports=prepare(s,selection(o),ignore(o),cap(o),true,confirmed(o),data,p);
        p.update("Membaca 5 dtk pada port "+BenchPorts.join(ports)+" ("+cap(o)+" dBm)…");
        JSONObject round=new JSONObject();List<Read> reads=inventory(s,5000,null,round);
        put(data,"round",round);put(data,"reads",reads.size());put(data,"no_reads",reads.isEmpty());
        Map<String,Integer> raw=new TreeMap<>();for(Read r:reads)raw.merge(item==1?String.valueOf(r.ant):String.valueOf(r.rssi),1,Integer::sum);
        JSONArray rows=new JSONArray();int n=0;
        for(Map.Entry<String,Integer> e:raw.entrySet()){if(n++>=40)break;rows.put(Json.obj("raw",e.getKey(),"count",e.getValue(),"parsed",item==1?Parse.antenna(e.getKey()):Parse.rssi(e.getKey())));}
        put(data,"distinct",rows);put(data,"distinct_total",raw.size());
        if(item==2){List<String> rs=new ArrayList<>();for(Read r:reads)rs.add(r.rssi);JSONObject sum=BenchStats.rssi(rs);for(Iterator<String> it=sum.keys();it.hasNext();){String k=it.next();put(data,k,sum.opt(k));}put(data,"locale",Locale.getDefault().toLanguageTag());}
        put(data,"needs_operator",true);
        put(data,"question",item==1?"Apakah port fisik "+BenchPorts.join(ports)+" sesuai string? 1-based? (pindahkan antena antar-port HANYA saat uji berhenti; ulangi per port)":"Apakah RSSI selalu negatif dBm? Seberapa sering N/A?");
    }
    private void countPhase(RFIDWithUHFA4 s,JSONObject o,Progress p,JSONObject data) throws Exception{
        prepare(s,selection(o),ignore(o),cap(o),true,confirmed(o),data,p);
        if(BenchPlan.needsSession0(item))session0(s,data,p);
        p.update("Putaran 1/2: 5 dtk bawaan…");
        JSONObject r1=new JSONObject();put(data,"default",stats(inventory(s,5000,null,r1),r1));
        p.update("Putaran 2/2: 5 dtk phase + frequency point…");
        InventoryParameter param=new InventoryParameter();param.setResultData(new InventoryParameter.ResultData().setNeedPhase(true).setNeedFrequencyPoint(true));
        JSONObject r2=new JSONObject();put(data,"with_phase_frequency",stats(inventory(s,5000,param,r2),r2));
        put(data,"timestamp_source",TIMESTAMP_SOURCE);put(data,"count_note",COUNT_NOTE);put(data,"needs_operator",true);
        put(data,"question","Phase/frekuensi terisi hanya dengan InventoryParameter? Cap waktu = jam Android saat parse, bukan jam reader — jangan dicatat sebagai 'waktu reader' di K-RFID-03.");
    }
    private static JSONObject stats(List<Read> reads,JSONObject round){
        int n=reads.size();int[] counts=new int[n],phase=new int[n];float[] freq=new float[n];long[] dt=new long[n];
        for(int i=0;i<n;i++){Read r=reads.get(i);counts[i]=r.count;phase[i]=r.phase;freq[i]=r.freq;dt[i]=r.wall-r.ts;}
        JSONObject o=BenchStats.phaseFrequency(phase,freq);
        for(JSONObject part:new JSONObject[]{BenchStats.counts(counts),BenchStats.latency(dt)})for(Iterator<String> it=part.keys();it.hasNext();){String k=it.next();put(o,k,part.opt(k));}
        put(o,"no_reads",n==0);put(o,"round",round);
        return o;
    }
    private RFIDWithUHFA4 gen2Defaults(RFIDWithUHFA4 s,JSONObject o,Progress p,JSONObject data) throws Exception{
        p.update("Membaca Gen2/TagFocus/FastID/RF link/region (sebelum)…");
        put(data,"before",radioState(s));
        if(o.optBoolean("apply_profile")){
            p.update("Menerapkan setelan radio profil tersimpan + baca-balik (TIDAK dikembalikan)…");
            String cfg=db.state("config","");if(cfg.isEmpty())throw new Exception("Belum ada profil tersimpan (mulai layanan sekali dengan ERP).");
            JSONObject parameters=Json.parse(cfg).getJSONObject("hardware_profile").getJSONObject("parameters");JSONObject radio=parameters.optJSONObject("radio");
            if(radio==null)throw new Exception("Profil tersimpan tidak punya setelan radio.");
            Reader adapter=new Reader(false);adapter.attach(s);
            List<String> ants=new ArrayList<>();JSONObject power=radio.optJSONObject("antenna_power_dbm");if(power!=null)for(Iterator<String> it=power.keys();it.hasNext();)ants.add(it.next());
            try{put(data,"apply_report",RadioSetup.apply(adapter,radio,ants));}catch(RadioSetup.Failure f){put(data,"apply_report",f.report);put(data,"apply_failed",f.getMessage());}
            put(data,"after_apply",radioState(s));
        }
        p.update("free() lalu init() ulang…");
        s.free();SystemClock.sleep(500);RFIDWithUHFA4 again=open();
        p.update("Membaca ulang sesudah free()+init()…");
        put(data,"after_free_init",radioState(again));put(data,"needs_operator",true);
        put(data,"question","Apakah setGen2/TagFocus persisten setelah free+init? Bandingkan dengan sesudah aplikasi demo vendor.");
        return again;
    }
    private void region(RFIDWithUHFA4 s,JSONObject o,Progress p,JSONObject data) throws Exception{
        p.update("Membaca versi firmware & region (tidak memancar)…");
        put(data,"version",s.getVersion());put(data,"hardware_version",s.getHardwareVersion());
        int before=s.getFrequencyMode();put(data,"region_before",before);
        int want=o.optInt("region_code",BenchPlan.DEFAULT_REGION);
        if(o.optBoolean("allow_region")){
            put(data,"region_wanted",want);
            // B1: bawaan = tidak terbukti (juga bila butir ditolak/gagal di tengah) — ditimpa hanya oleh Outcome di bawah.
            put(data,"region_proven",false);put(data,"region_kept",false);
            regionCode(o,want,data);   // M15: kandidat tercatat atau sakelar sadar + alasan — sebelum apa pun disetel
            if(before<0){put(data,"region_set_skipped","region asal tidak terbaca ("+before+") — set dilewati agar pemulihan tidak menulis nilai rusak; tidak memancar");BenchRegion.Outcome.skipped(before,want).write(data);}
            else{
                int port=BenchPorts.first(selection(o));
                Set<Integer> one=new TreeSet<>();if(port>0)one.add(port);
                put(data,"band_port",port);
                prepare(s,one,ignore(o),cap(o),true,confirmed(o),data,p);
                p.update("Set region "+want+" + baca-balik…");
                regionBefore=before;regionTouched=true;
                boolean set=s.setFrequencyMode(want);int after=s.getFrequencyMode();boolean accepted=set&&after==want;
                put(data,"set_ok",set);put(data,"region_after",after);put(data,"accepted",accepted);
                JSONObject active=data.optJSONObject("radio_active");
                if(active!=null&&accepted){put(active,"region_before_set",active.opt("region"));put(active,"region",after);put(active,"region_note","region selama bukti pita = region_after (set butir 5)");}
                if(accepted){
                    // Review akhir M-7: region berganti bisa mengatur ulang daya/antena di firmware → baca ULANG sebelum memancar.
                    p.update("Baca ulang daya & antena sesudah set region…");
                    Map<Integer,Integer> pw=new TreeMap<>();for(int sp:one)pw.put(sp,s.getAntennaPower(ant(sp)));
                    Map<Integer,Boolean> mask=enabledMap(s.getANT());
                    JSONObject rr=Json.obj("power_dbm",BenchPorts.json(pw),"antennas",BenchPorts.json(mask),"cap_dbm",cap(o));
                    if(active!=null){put(active,"power_dbm_after_region",rr.opt("power_dbm"));put(active,"antennas_after_region",rr.opt("antennas"));}
                    else put(data,"readback_after_region",rr);
                    String refusal=BenchPower.afterRegionChange(pw,mask,one,cap(o));
                    if(refusal!=null)throw new Refused(refusal);
                    p.update("Bukti pita: inventory "+BenchRegion.PROOF_MS/1000+" dtk di port "+port+" ("+cap(o)+" dBm) dengan frequency point…");
                    InventoryParameter param=new InventoryParameter();param.setResultData(new InventoryParameter.ResultData().setNeedFrequencyPoint(true));
                    JSONObject round=new JSONObject();List<Read> reads=inventory(s,BenchRegion.PROOF_MS,param,round);
                    float[] f=new float[reads.size()];for(int i=0;i<f.length;i++)f[i]=reads.get(i).freq;
                    JSONObject band=BenchStats.phaseFrequency(null,f);put(band,"round",round);
                    regionOutcome(bandProof(before,want,f,band,data),data);
                }else{put(data,"band_skipped","region "+want+" tidak diterima (baca-balik "+after+") — inventory tidak dijalankan");regionOutcome(BenchRegion.Outcome.of(before,want,false,null),data);}
            }
        }
        put(data,"needs_operator",true);
        put(data,"question","Region "+want+": frekuensi terukur seluruhnya di 920–923 MHz? ('accepted' saja tidak membuktikan pita.) Bukan 0x02 China2 920–925.");
    }
    /**
     * C1: penilaian cakupan bukti pita ({@link BenchRegion.BandProof}) — dicatat di {@code band_proof} (jumlah bacaan,
     * frekuensi berbeda, min/maks, daftar frekuensi, frekuensi di luar pita, kekurangan cakupan, ambang). Dipakai PERANGKAT
     * dan SIMULASI. {@code band_within_920_923} = vonis bukti (true = terbukti; null = cakupan kurang; false = di luar pita).
     */
    private static BenchRegion.Outcome bandProof(int before,int want,float[] f,JSONObject band,JSONObject data){
        BenchRegion.BandProof proof=BenchRegion.BandProof.of(f);
        put(data,"band",band);put(data,"band_reference_mhz",new JSONArray().put((Object)BenchStats.BAND_LOW_MHZ).put((Object)BenchStats.BAND_HIGH_MHZ));
        put(data,"band_proof",proof.json());put(data,"band_within_920_923",proof.verdict);
        if(proof.verdict==null)put(data,"band_note","Cakupan bukti pita belum cukup ("+String.join(", ",proof.shortfalls)+") — region "+want+" BELUM terbukti; ulangi dengan tag tepat di depan antena.");
        return BenchRegion.Outcome.of(before,want,true,proof);
    }
    /** M15: kode region di luar kandidat tercatat → ditolak (tidak memancar) kecuali sakelar sadar + alasan; dicatat di hasil. */
    private static void regionCode(JSONObject o,int want,JSONObject data) throws Refused{
        boolean override=o.optBoolean(BenchRegion.OPTION_OVERRIDE);String reason=o.optString(BenchRegion.OPTION_OVERRIDE_REASON,"").trim();
        put(data,"region_candidate",BenchRegion.candidate(want));put(data,"region_candidates",BenchRegion.candidatesText());
        if(!BenchRegion.candidate(want))put(data,"region_code_override",Json.obj("override",override,"reason",reason.isEmpty()?null:Parse.clip(reason,500)));
        String refusal=BenchRegion.codeRefusal(want,override,reason);
        if(refusal!=null)throw new Refused(refusal);
    }
    /** B1: terbukti → region dibiarkan (tidak dikembalikan) + cakupan bukti dicatat; tidak terbukti → dikembalikan, STOP. */
    private void regionOutcome(BenchRegion.Outcome out,JSONObject data){
        out.write(data);
        if(out.proven){regionKept=out.wanted;put(data,"region_proof_scope",Json.obj("mode",mode(sim),"run",run,"boot_id",bootId(ctx)));}
        Log.i(TAG,"butir 5 run="+run+": "+out.message);
    }
    private void powerSweep(RFIDWithUHFA4 s,JSONObject o,Progress p,JSONObject data) throws Exception{
        Set<Integer> sel=prepare(s,selection(o),false,BenchPower.DEFAULT_DBM,false,confirmed(o),data,p);
        List<Integer> ports=BenchPorts.sweepPorts(powerBefore,sel);
        JSONArray skipped=new JSONArray();for(int port:sel)if(!ports.contains(port))skipped.put(Json.obj("antenna",port,"original",powerBefore.get(port),"note","daya asal tidak terbaca — dilewati (tidak di-set)"));
        int[] steps={5,10,15,16,20,25,26,30,33};int total=ports.size()*steps.length,k=0;
        JSONArray rows=new JSONArray();
        for(int port:ports){
            powerTouched.add(port);JSONArray st=new JSONArray();
            for(int v:steps){k++;p.update("Port "+port+": set "+v+" dBm + baca-balik ("+k+"/"+total+") — tidak memancar");boolean ok=s.setAntennaPower(ant(port),v);st.put(Json.obj("set",v,"ok",ok,"readback",s.getAntennaPower(ant(port))));}
            rows.put(Json.obj("antenna",port,"original",powerBefore.get(port),"steps",st));
        }
        put(data,"antennas",rows);put(data,"skipped",skipped);put(data,"needs_operator",false);
        put(data,"note","Nilai asal dikembalikan di bagian 'restore' (juga bila gagal di tengah).");
    }
    private static JSONObject radioState(RFIDWithUHFA4 s){
        FastInventoryEntity fi=null;try{fi=s.getFastInventoryMode();}catch(Throwable ignored){/* tidak didukung */}
        Map<String,Integer> g=Reader.gen2Map(s.getGen2());
        return Json.obj("gen2",g==null?null:new JSONObject(g),"tag_focus",s.getTagFocus(),"fast_id",s.getFastId(),"rf_link",s.getRFLink(),"fast_inventory_cr",fi==null?null:fi.getCr(),"region",s.getFrequencyMode());
    }
    private void rate(RFIDWithUHFA4 s,JSONObject o,Progress p,JSONObject data) throws Exception{
        int present=o.optInt("tags_present",-1);boolean representative=BenchStats.representative(present);
        put(data,"tags_present",present<0?null:present);put(data,"representative",representative);
        if(!representative)put(data,"representative_note","Tag di depan antena < "+BenchStats.REPRESENTATIVE_TAGS+" (atau tidak diisi) — hasil hanya uji asap, BUKAN laju muatan 50–100 roll.");
        Set<Integer> ports=prepare(s,selection(o),ignore(o),cap(o),true,confirmed(o),data,p);
        if(BenchPlan.needsSession0(item))session0(s,data,p);
        // (a) callback kosong
        AtomicLong a=new AtomicLong();Set<String> seen=Collections.synchronizedSet(new HashSet<>());Tap ta=new Tap();
        s.setInventoryCallback(t->{try{ta.hit();if(t!=null){a.incrementAndGet();if(seen.size()<5000)seen.add(t.getEPC());}}catch(Throwable ignored){/* jangan lempar ke thread SDK */}});
        p.update("Putaran (a) callback kosong 10 dtk (port "+BenchPorts.join(ports)+")…");start(s,null);SystemClock.sleep(10000);
        JSONObject ra=new JSONObject();stopAndWait(s,ta,ra);
        put(data,"a_empty_callback",Json.obj("reads",a.get(),"reads_per_s",a.get()/10.0,"distinct_tags",seen.size(),"round",ra));
        // (b) SQLite per bacaan (pola 0.4) di DB sementara
        String name="bench-callback-"+UUID.randomUUID()+".db";
        SQLiteDatabase d=ctx.openOrCreateDatabase(name,0,null);
        try{
            d.execSQL("CREATE TABLE r(epc TEXT,ant TEXT,rssi TEXT)");
            AtomicLong b=new AtomicLong(),nanos=new AtomicLong(),maxNanos=new AtomicLong();Tap tb=new Tap();
            s.setInventoryCallback(t->{try{tb.hit();if(t!=null){long t0=System.nanoTime();synchronized(d){if(d.isOpen())d.execSQL("INSERT INTO r VALUES(?,?,?)",new Object[]{t.getEPC(),t.getAnt(),t.getRssi()});}long dt=System.nanoTime()-t0;b.incrementAndGet();nanos.addAndGet(dt);maxNanos.accumulateAndGet(dt,Math::max);}}catch(Throwable ignored){/* jangan lempar ke thread SDK */}});
            p.update("Putaran (b) SQLite per bacaan 10 dtk…");start(s,null);SystemClock.sleep(10000);
            JSONObject rb=new JSONObject();stopAndWait(s,tb,rb);
            put(data,"b_sqlite_per_read",Json.obj("reads",b.get(),"reads_per_s",b.get()/10.0,"insert_avg_us",b.get()==0?0:nanos.get()/b.get()/1000,"insert_max_us",maxNanos.get()/1000,"round",rb));
        }finally{synchronized(d){d.close();}ctx.deleteDatabase(name);}
        // (c) antrean RAM agent 0.5
        ReadQueue<RawRead> q=new ReadQueue<>(20000);Tap tc=new Tap();
        s.setInventoryCallback(t->{try{tc.hit();if(t!=null)q.offer(new RawRead(t.getEPC(),t.getTid(),t.getAnt(),t.getRssi(),SystemClock.elapsedRealtimeNanos(),System.currentTimeMillis()));}catch(Throwable ignored){/* jangan lempar ke thread SDK */}});
        p.update("Putaran (c) antrean RAM 0.5 10 dtk…");start(s,null);
        long drained=0;long end=SystemClock.elapsedRealtime()+10000;List<RawRead> buf=new ArrayList<>();
        while(SystemClock.elapsedRealtime()<end){buf.clear();drained+=q.drainTo(buf,20000);SystemClock.sleep(20);}
        JSONObject rc=new JSONObject();stopAndWait(s,tc,rc);buf.clear();drained+=q.drainTo(buf,20000);
        put(data,"c_ram_queue",Json.obj("offered",q.offered(),"drained",drained,"dropped",q.dropped(),"reads_per_s",q.offered()/10.0,"round",rc));
        Map<String,Integer> g=Reader.gen2Map(s.getGen2());put(data,"gen2_during",g==null?null:new JSONObject(g));
        put(data,"needs_operator",true);put(data,"question","Ada selisih laju (a) vs (b)? Bacaan terbuang di (c)?"+(representative?"":" (TIDAK representatif: tag < "+BenchStats.REPRESENTATIVE_TAGS+")"));
    }
    private static long pct(List<Long> v,double q){if(v.isEmpty())return 0;List<Long> s=new ArrayList<>(v);Collections.sort(s);return s.get(Math.min(s.size()-1,(int)Math.floor(q*(s.size()-1))));}
    private static JSONObject timing(RFIDWithUHFA4 s,int n){List<Long> us=new ArrayList<>();int nulls=0;for(int i=0;i<n;i++){long t0=System.nanoTime();List<GPIStateEntity> v=s.inputStatus();us.add((System.nanoTime()-t0)/1000);if(v==null)nulls++;SystemClock.sleep(5);}
        return Json.obj("calls",n,"null_results",nulls,"p50_us",pct(us,0.5),"p95_us",pct(us,0.95),"max_us",pct(us,1.0));}
    private void gpio(RFIDWithUHFA4 s,JSONObject o,Progress p,JSONObject data) throws Exception{
        p.update("Level idle GPI1–4 (2 dtk)…");
        Map<String,int[]> idle=new TreeMap<>();
        for(int i=0;i<100;i++){List<GPIStateEntity> v=s.inputStatus();if(v!=null)for(GPIStateEntity e:v){int[] c=idle.get(e.getGpiName());if(c==null){c=new int[2];idle.put(e.getGpiName(),c);}c[e.getGpiState()==0?0:1]++;}SystemClock.sleep(20);}
        JSONObject levels=new JSONObject();for(Map.Entry<String,int[]> e:idle.entrySet())levels.put(e.getKey(),Json.obj("level0",e.getValue()[0],"level1",e.getValue()[1]));
        put(data,"idle_levels",levels);
        p.update("Mengukur inputStatus() — inventory mati…");put(data,"timing_inventory_off",timing(s,200));
        Set<Integer> sel=selection(o);
        if(sel.isEmpty())put(data,"timing_inventory_on_skipped","Tidak ada port terpilih — pengukuran saat inventory menyala dilewati (tidak memancar).");
        else{
            boolean ready;
            try{prepare(s,sel,ignore(o),cap(o),true,confirmed(o),data,p);ready=true;}catch(Refused r){put(data,"timing_inventory_on_skipped",r.getMessage());ready=false;}
            if(ready){
                Tap tap=new Tap();s.setInventoryCallback(t->tap.hit());
                if(tryStart(s,null)){p.update("Mengukur inputStatus() — inventory menyala (port "+BenchPorts.join(sel)+")…");put(data,"timing_inventory_on",timing(s,200));JSONObject round=new JSONObject();stopAndWait(s,tap,round);put(data,"timing_inventory_on_round",round);}
                else put(data,"timing_inventory_on_skipped","startInventoryTag gagal");
            }
        }
        p.update("15 dtk: potong sinar A lalu B…");
        JSONArray edges=new JSONArray();Map<String,Integer> last=new HashMap<>();long end=SystemClock.elapsedRealtime()+15000;
        while(SystemClock.elapsedRealtime()<end){List<GPIStateEntity> v=s.inputStatus();long t=SystemClock.elapsedRealtime();if(v!=null)for(GPIStateEntity e:v){Integer old=last.put(e.getGpiName(),e.getGpiState());if(old!=null&&old!=e.getGpiState()&&edges.length()<500)edges.put(Json.obj("gpi",e.getGpiName(),"from",old,"to",e.getGpiState(),"t_mono",t));}SystemClock.sleep(10);}
        put(data,"edges_15s",edges);
        if(o.optBoolean("cycle_gpo")){JSONArray outs=new JSONArray();for(int n=1;n<=4;n++){p.update("GPO "+n+" menyala 1,5 dtk…");boolean on=out(s,n,true);SystemClock.sleep(1500);boolean off=out(s,n,false);SystemClock.sleep(500);outs.put(Json.obj("output",n,"on_ok",on,"off_ok",off));}put(data,"gpo_cycle",outs);}
        put(data,"needs_operator",true);put(data,"question","Terminal mana = GPI1..4 / GPO1..4? Level saat sinar terhalang? Latensi p95 cukup untuk polling ≤ 20 ms?");
    }
    private static boolean out(RFIDWithUHFA4 s,int n,boolean on){switch(n){case 1:return on?s.output1On():s.output1Off();case 2:return on?s.output2On():s.output2Off();case 3:return on?s.output3On():s.output3Off();default:return on?s.output4On():s.output4Off();}}
    private static void sleepUntil(long at){long wait=at-SystemClock.elapsedRealtime();if(wait>0)SystemClock.sleep(wait);}
    private void builtin(JSONObject data,Progress p) throws Exception{
        int[] ports={9160,9260,8080};
        p.update("Memeriksa layanan bawaan sebelum init() (properti, paket, port)…");
        put(data,"before",new Reader(false).builtinCheck(ctx,ports));
        String boot=bootId(ctx);long inits=initsSinceBoot(boot);
        boolean reliable=BenchPlan.reliableBootId(boot);Boolean contaminated=BenchPlan.contaminated(inits,reliable);
        put(data,"boot",Json.obj("boot_id",boot,"boot_id_reliable",reliable,"uptime_s",SystemClock.elapsedRealtime()/1000));put(data,"bench_inits_since_boot",inits);put(data,"contaminated",contaminated);
        put(data,"contamination_note",contaminated==null?"Identitas boot tidak andal (cadangan jam dinding) — jumlah init() sejak boot TIDAK diketahui; anggap tercemar kecuali U300 baru di-reboot dan butir 9 dijalankan pertama."
            :contaminated?"init() (uji meja/layanan agent) sudah dipanggil "+inits+"× sejak boot ini — layanan bawaan mungkin sudah dimatikan efek samping init(). Reboot lalu jalankan butir 9 PERTAMA."
            :"Belum ada init() uji meja maupun layanan agent (mode nyata) sejak boot ini. Aplikasi lain (demo vendor) tidak terhitung — jangan dibuka sebelum butir 9.");
        p.update("init() SDK (bisa ±2 dtk bila layanan bawaan aktif)…");
        RFIDWithUHFA4 s=RFIDWithUHFA4.getInstance();countInit();
        long t0=SystemClock.elapsedRealtime();
        try{
            boolean ok=s.init(ctx);long done=SystemClock.elapsedRealtime();
            put(data,"init_ok",ok);put(data,"init_ms",done-t0);put(data,"sys_uhf_service_enable_after",s.readTcpServiceState());
            put(data,"open_ports_after_init",new JSONArray(PortProbe.open("127.0.0.1",ports,200)));
            try{put(data,"connect_status",String.valueOf(s.getConnectStatus()));put(data,"power_on",s.isPowerOn());}catch(Throwable e){put(data,"connect_status_error",err(e));}
            p.update("Probe port 1 dtk sesudah init()…");sleepUntil(done+1000);put(data,"open_ports_after_1s",new JSONArray(PortProbe.open("127.0.0.1",ports,200)));
            p.update("Probe port 5 dtk sesudah init()…");sleepUntil(done+5000);put(data,"open_ports_after_5s",new JSONArray(PortProbe.open("127.0.0.1",ports,200)));
        }finally{try{s.free();}catch(Throwable ignored){/* bebaskan */}}
        put(data,"needs_operator",true);
        put(data,"question","Setelah reboot, apakah layanan bawaan mulai sendiri dan merebut modul sebelum agent? Port tertutup 1–5 dtk sesudah init()? Cara mematikan permanen? Sandi web 8080 diganti?");
    }

    // ------------------------------------------------------------------ simulasi (alur layar & ekspor saja)
    private static Map<Integer,Boolean> simConnected(){Map<Integer,Boolean> m=new TreeMap<>();for(int p=1;p<=BenchPorts.SDK_PORTS;p++)m.put(p,p==1);return m;}
    private void simulated(int item,JSONObject o,JSONObject d) throws Exception{
        put(d,"simulated",true);
        Set<Integer> sel=selection(o);boolean allowRegion=o.optBoolean("allow_region");boolean tx=BenchPlan.transmits(item,allowRegion,!sel.isEmpty());
        // B1 tiruan: region "aktif" = region terbukti (dibiarkan terpasang oleh butir 5) atau region pabrik tiruan 2.
        int simRegion=provenRegion>=0?provenRegion:BenchRegion.SIM_FACTORY_REGION;
        if(item==5&&allowRegion){put(d,"region_proven",false);put(d,"region_kept",false);regionCode(o,o.optInt("region_code",BenchPlan.DEFAULT_REGION),d);}
        if(BenchPlan.usesPorts(item)&&(tx||item==6)){
            Set<Integer> use=sel;if(item==5){use=new TreeSet<>();int first=BenchPorts.first(sel);if(first>0)use.add(first);}
            put(d,"connect_state",BenchPorts.json(simConnected()));put(d,"ports_selected",BenchPorts.array(use));
            String refusal=BenchPorts.refusal(use,simConnected(),ignore(o),tx,confirmed(o));
            if(refusal==null&&BenchRegion.requiresProof(item,allowRegion,!sel.isEmpty())){
                put(d,"radio_at_start",Json.obj("region",simRegion));
                refusal=BenchRegion.refusal(provenRegion,simRegion);
                put(d,"region_check",Json.obj("current",simRegion,"proven",provenRegion<0?null:provenRegion,"ok",refusal==null));
            }
            if(refusal!=null){if(item==8)put(d,"timing_inventory_on_skipped",refusal);else throw new Refused(refusal);}
            else if(tx){Map<Integer,Integer> pw=new TreeMap<>();for(int port:use)pw.put(port,cap(o));put(d,"bench_power_dbm",cap(o));put(d,"radio_active",Json.obj("region",item==5?o.optInt("region_code",BenchPlan.DEFAULT_REGION):simRegion,"ports",BenchPorts.array(use),"power_dbm",BenchPorts.json(pw)));}
            put(d,"restore",Json.obj("note","simulasi — tidak ada setelan nyata"));put(d,"restore_ok",true);
        }
        switch(item){
            case 1:put(d,"distinct",new JSONArray().put(Json.obj("raw","1","count",120,"parsed","1")).put(Json.obj("raw","ANT2","count",98,"parsed","2")).put(Json.obj("raw","03","count",77,"parsed","3")));break;
            case 2:{JSONObject sum=BenchStats.rssi(Arrays.asList("-58,30","-61,10","N/A"));for(Iterator<String> it=sum.keys();it.hasNext();){String k=it.next();put(d,k,sum.opt(k));}put(d,"locale",Locale.getDefault().toLanguageTag());break;}
            case 3:put(d,"default",BenchStats.phaseFrequency(new int[]{0,0},new float[]{0f,0f}));put(d,"with_phase_frequency",BenchStats.phaseFrequency(new int[]{12,40},new float[]{920.625f,922.375f}));put(d,"timestamp_source",TIMESTAMP_SOURCE);put(d,"count_note",COUNT_NOTE);break;
            case 5:{
                put(d,"region_before",simRegion);
                if(allowRegion){
                    // Tiruan, syarat bukti sama dengan PERANGKAT (C1) — BenchRegion.simulatedFrequencies (teruji host).
                    int want=o.optInt("region_code",BenchPlan.DEFAULT_REGION);
                    float[] f=BenchRegion.simulatedFrequencies(want);
                    put(d,"region_wanted",want);put(d,"accepted",true);
                    BenchRegion.Outcome out=bandProof(simRegion,want,f,BenchStats.phaseFrequency(null,f),d);out.write(d);
                    if(out.proven)put(d,"region_proof_scope",Json.obj("mode",mode(sim),"run",run,"boot_id",bootId(ctx)));
                }
                break;}
            case 7:{int present=o.optInt("tags_present",-1);put(d,"tags_present",present<0?null:present);put(d,"representative",BenchStats.representative(present));put(d,"a_empty_callback",Json.obj("reads_per_s",900));put(d,"c_ram_queue",Json.obj("dropped",0));break;}
            case 8:put(d,"timing_inventory_off",Json.obj("p95_us",800));put(d,"edges_15s",new JSONArray().put(Json.obj("gpi","GPI1","from",0,"to",1,"t_mono",1000)));break;
            case 9:put(d,"bench_inits_since_boot",0);put(d,"contaminated",false);put(d,"open_ports_after_1s",new JSONArray());put(d,"open_ports_after_5s",new JSONArray());break;
            default:put(d,"note","data tiruan");break;
        }
        put(d,"needs_operator",item!=6);
    }
}
