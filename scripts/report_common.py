"""Tables and derived numbers used by the EDA-01 report text.

Every table here is built from the numbers the builder loaded, so any document rendered with build_pdf() shows
the same values.
`g` is the builder namespace (helpers P, fig, table, box, n, pct, catn, null_pct and the loaded numbers).
"""
from types import SimpleNamespace

from ais_eda.paths import WORK_ROOT


def ctx(g):
    """Collect helpers and the derived numbers used by both documents."""
    c = SimpleNamespace(**{k: g[k] for k in [
        "P", "fig", "table", "box", "n", "pct", "catn", "null_pct", "inv", "prof", "dist",
        "summ", "pv", "tot", "gc", "TOTAL", "WARN_BG", "commit", "dirty"]})
    c.x = g["extra"]
    c.uniq = c.prof["rows_unique_mmsi_ts"]
    c.dup_share = 1 - c.uniq / c.prof["rows_total"]
    by_year = {r["year"]: r for r in c.inv["by_year"]}
    c.cont_rows = sum(by_year[y]["rows"] for y in (2024, 2025, 2026)) - sum(r["rows"] for r in c.x["early_2024_files"])
    c.n_vessels = c.pv.height
    c.gaps10 = sum(v["all"] for k, v in c.gc.items() if k != "<10 dk")
    c.fish_gap = sum(v["fishing_before"] for k, v in c.gc.items() if k != "<10 dk")
    c.sample_vd = c.tot["vessel_days"]
    c.dtA = c.dist["dt_seconds_quantiles_class_A"]
    c.dtB = c.dist["dt_seconds_quantiles_class_B"]
    c.sparser = 600 / c.dtA["0.5"]
    return c


def rng(c, col, d=1):
    s = c.summ[col]
    try:
        return f"{c.n(float(s['min']), d)} … {c.n(float(s['max']), d)}"
    except (TypeError, ValueError):
        return f"{s['min']} … {s['max']}"


def inventory_rows(c):
    n, inv = c.n, c.inv
    md = inv["monthly_files_day_of_month_counts"]
    first = sum(r["count"] for r in md if r["data_date"] == 1)
    return [
        ["Kontrol", "Sonuç", "Yorum"],
        ["Dosya sayısı", f"{n(inv['n_files'])} ({inv['n_daily_files']} günlük + {inv['n_monthly_named_files']} aylık adlı)",
         "Veri sözlüğüyle uyumlu."],
        ["Sütun yapısı (şema)", f"{inv['n_distinct_schemas']} farklı şema", "Bütün dosyalar aynı 17 sütun ve tiplerde."],
        ["Toplam satır", n(c.TOTAL), f"_manifest.tsv ile uyumsuz dosya: {inv['rows_mismatch_vs_manifest']}."],
        ["Kesintisiz dönemde eksik gün", str(len(inv["missing_days_in_continuous_period"])),
         "2024-03-01 → 2026-07-19 arasında her gün mevcut."],
        ["Dosya adı ile veri tarihi uyumu", f"{inv['daily_files_whose_data_date_differs_from_name']} uyumsuz",
         "Günlük dosya adları güvenilir."],
        ["Bir dosyanın kapsadığı süre", f"en çok {n(inv['monthly_files_span_hours_max'], 1)} saat",
         "Her dosya tek bir günü (00:00–23:59 UTC) kapsıyor."],
        ["Aylık adlı dosyaların günü", f"{first} / {inv['n_monthly_named_files']} dosya ayın 1'i",
         f"Kalan {inv['n_monthly_named_files'] - first} dosya ayın başka bir gününe ait (3, 4, 5, 7, 13, 18, 22, 26)."],
    ]


def column_rows(c):
    n, pct, catn, null_pct, x, prof, summ = c.n, c.pct, c.catn, c.null_pct, c.x, c.prof, c.summ
    T = c.TOTAL
    return [
        ["Sütun", "Tip", "Tanım", "Birim / değerler", "Boş %", "Gözlenen aralık / not"],
        ["timestamp", "zaman", "Mesajın alındığı an (UTC, saat dilimi bilgisi yok).", "saniye çözünürlük",
         null_pct("timestamp"), f"{str(summ['timestamp']['min'])[:10]} … {str(summ['timestamp']['max'])[:10]}"],
        ["mmsi", "tam sayı", "Geminin telsiz kimliği. İlk 3 hane bayrak ülkesi kodu (MID); 219 ve 220 = Danimarka.",
         "9 hane", null_pct("mmsi"), f"{n(x['n_bad_mmsi'])} gemide 9 haneli değil (ör. 1234567): geçersiz/test kimliği."],
        ["mobile_type", "metin", "AIS cihaz sınıfı.", "Class A / Class B", null_pct("mobile_type"),
         "A: zorunlu, sık mesaj. B: küçük tekne, seyrek mesaj."],
        ["lat, lon", "ondalık", "Enlem ve boylam.", "derece, WGS-84", null_pct("lat"),
         f"enlem {rng(c, 'lat', 1)}, boylam {rng(c, 'lon', 1)}. Çalışma alanı 54–59°K, 0,5–15,5°D; dışı hatalı."],
        ["nav_status", "metin", "Mürettebatın elle girdiği seyir durumu.", "18 farklı değer", null_pct("nav_status"),
         "'Unknown value' %" + pct(catn("nav_status", "Unknown value"), T) + "."],
        ["sog", "ondalık", "Yere göre hız.", "knot (1 kn = 1,852 km/sa)", null_pct("sog"),
         rng(c, "sog") + ". 102,3 'bilinmiyor' kodu boşaltılmış; 102,2 = '102,2 knot veya üstü' (T.46). "
         f"30 kn üstü {n(prof['range_checks']['sog_over_30kn'])} satır şüpheli."],
        ["cog", "ondalık", "Yere göre rota: geminin gerçekte gittiği yön.", "derece, 0 = kuzey", null_pct("cog"),
         rng(c, "cog") + ". 360 = 'bilinmiyor', boşaltılmış (T.46). Duran gemiler sık sık tam 0 yazıyor."],
        ["heading", "ondalık", "Pruva yönü: geminin burnunun baktığı yön.", "derece", null_pct("heading"),
         f"{rng(c, 'heading', 0)}. 511 = 'bilinmiyor', boşaltılmış; 360–510 'kullanılmamalı' (T.46): "
         f"{n(x['heading_ge_360'])} satır."],
        ["rot", "ondalık", "Dönüş hızı (rate of turn).", "derece/dakika", null_pct("rot"),
         rng(c, "rot") + ". ±708,7 = ölçek sonu, '708°/dk veya daha hızlı' (T.46). Dolu değerlerde tam 0 olanların payı %"
         + n(100 * x["rot_zero_share"], 1) + "."],
        ["is_fishing", "doğru/yanlış", "nav_status == 'Engaged in fishing'. Türetilmiş sütun.", "true / false",
         null_pct("is_fishing"), "Zayıf etiket: gerçek avcılığı değil, mürettebatın beyanını gösterir."],
        ["ship_type", "metin", "Beyan edilen gemi tipi.", "17 değer", null_pct("ship_type"),
         f"'Fishing' %{pct(catn('ship_type', 'Fishing'), T)}."],
        ["name, callsign", "metin", "Gemi adı ve çağrı işareti.", "serbest metin",
         f"{null_pct('name')} / {null_pct('callsign')}",
         f"{n(prof['static_inconsistency']['vessels_with_more_than_one_name'])} gemi birden çok ad kullanmış."],
        ["imo", "metin", "Uluslararası gemi numarası (büyük gemilerde zorunlu).", "7 hane", null_pct("imo"),
         "Balıkçı gemilerinin çoğunda yok."],
        ["length, width", "ondalık", "Gemi boyu ve genişliği.", "metre", f"{null_pct('length')} / {null_pct('width')}",
         f"boy {rng(c, 'length', 0)}. 511 m, boyut alanının en büyük değeri; anlamı doğrulanamadı (standartta şekille veriliyor)."],
    ]


COLUMN_WIDTHS = [2.0, 1.5, 4.4, 2.7, 1.2, 5.2]
SOURCE_NOTE = ("Özel kod anlamları ITU-R M.1371-6 (02/2026) Tablo 46 ve Tablo 1–2 metninden doğrulandı (T.46 = Tablo 46). "
               "Ülke kodları ITU MID tablosundan alındı (02.12.2026). Doğrulanamayan tek bilgi: boy alanındaki 511 değerinin anlamı.")


def balance_rows(c):
    n, pct, catn, x, T = c.n, c.pct, c.catn, c.x, c.TOTAL
    return [
        ["Açı", "Bulgu", "Sonucu"],
        ["Gemiler arası", f"Verinin %{n(x['top10_share'])} kadarını en çok mesajlı %10 gemi, %{n(x['top20_share'])} "
                          f"kadarını %20 gemi üretiyor. Yalnız 1 gün görünen gemi sayısı: {n(x['vessels_1day'])}.",
         "Bölme ve değerlendirme satır değil gemi bazında yapılmalı."],
        ["Cihaz sınıfı", f"Class B'nin mesajlardaki payı %{pct(catn('mobile_type', 'Class B'), T)}.",
         "Class B sonuçları ayrıca raporlanmalı."],
        ["Etiket (is_fishing)", f"true %{pct(catn('is_fishing', True), T)}, false %{pct(catn('is_fishing', False), T)}.",
         "Seçim filtresi nedeniyle avcılık lehine eğik; filo oranını temsil etmez."],
        ["Zaman", f"2006–2023 ayda 1 gün; 2024-03 sonrası her gün. Pazartesi–perşembe ort. {n(x['wd_mon_thu'])} gemi, "
                  f"cuma–cumartesi {n(x['wd_fri_sat'])}; aralık–şubat {n(x['m_dec_feb'])}, nisan–eylül {n(x['m_apr_sep'])}.",
         "Eski yıllar eğilim analizine uygun değil. Test dönemi mevsim ve hafta günü dikkate alınarak seçilmeli."],
    ]


def country_rows(c):
    rows = [["Ülke (ITU MID tablosu)", "MID kodları", "Gemi", "Mesaj payı"]]
    for r in c.x["countries"]:
        rows.append([r["country"], r["mids"], c.n(r["vessels"]), "%" + c.n(r["row_share"], 1)])
    return rows


def quality_rows(c):
    n, x, prof, tot, null_pct = c.n, c.x, c.prof, c.tot, c.null_pct
    return [
        ["Sorun", "Ölçüm", "Öneri"],
        ["Aynı gemi + aynı saniye (yinelenen kayıt)",
         f"Tüm veride {n(prof['rows_total'] - c.uniq)} satır (%{n(100 * c.dup_share, 1)}). Yıllara göre: {x['dup_by_year_text']}. "
         "Kontrol edilen bir günde (2025-06-15) aynı mesajın 14 kopyası bulundu.",
         "Analizden önce ayıklanmalı. 2023–2024 sıçraması kaynak verinin üretim biçiminin değiştiğini düşündürüyor "
         "(olası sebep: birden çok alıcı istasyon; doğrulanmadı)."],
        ["Çalışma alanı dışındaki koordinatlar", f"{n(prof['range_checks']['outside_study_box'])} satır",
         "GPS/kod hatası olarak işaretlenmeli."],
        ["Fiziksel olarak imkânsız sıçrama", f"125 günlük örneklemde {n(tot['jumps_over_50kn'])} nokta çifti > 50 knot",
         "Geodezik hız eşiğiyle işaretlenmeli."],
        ["Geçersiz MMSI", f"{n(x['n_bad_mmsi'])} kimlik 9 haneli değil; {n(x['invalid_mid_vessels'])} kimliğin ilk üç hanesi "
                          "geçerli ülke kodu değil", "Gemi bazlı bölmede ayrı ele alınmalı."],
        ["AIS özel kodları", "ROT ±708,7; boy 511 m; heading 360–510", "Ölçüm olarak kullanılmamalı."],
        ["Eksik / bilgi taşımayan değerler",
         f"rot %{null_pct('rot')} boş, dolu değerlerde 0 olanların payı %{n(100 * x['rot_zero_share'], 1)}; heading %{null_pct('heading')}, "
         f"cog %{null_pct('cog')}, imo %{null_pct('imo')} boş",
         "Onarım yöntemleri ROT'a dayanmamalı; dönüş COG'dan hesaplanmalı."],
    ]


QUALITY_WIDTHS = [3.8, 6.2, 7.0]


def gap_rows(c):
    rows = [["Sınıf (dk)", "Kesinti", "Öncesinde avcılık beyanı", "Class A", "Class B"]]
    for k, v in c.gc.items():
        if k == "<10 dk":
            continue
        rows.append([k, c.n(v["all"]), f"{c.n(v['fishing_before'])} (%{c.pct(v['fishing_before'], v['all'], 0)})",
                     c.n(v["class_A"]), c.n(v["class_B"])])
    return rows


def gap_summary_text(c):
    n, pct = c.n, c.pct
    return (f"125 günlük örneklemde {n(c.sample_vd)} gemi-günde {n(c.gaps10)} kesinti (≥10 dk) bulundu; gemi-gün başına "
            f"~{n(c.gaps10 / c.sample_vd, 1)}. Avcılık beyanı sırasında başlayan kesintilerin payı %{pct(c.fish_gap, c.gaps10)}; "
            f"bu oran örneklemdeki genel avcılık payından (%{n(c.x['sample_fish_share'], 1)}) düşük.")


GAP_LIMITS = ("(1) Yalnız gün içi kesintiler sayıldı; gece yarısını aşanlar görünmüyor. (2) Seçim filtresi az mesajlı "
              "gemi-günleri dışarıda bıraktığı için en kesintili günler veride yok; gerçek kesinti oranı daha yüksek "
              "olmalı. (3) Kesintinin sebebi (kapsama, arıza, kasıtlı kapatma) bu veriden ayırt edilemez.")

NEXT_STEPS = [
    ["#", "İş", "Gerekçe"],
    ["1", "Yinelenen kayıtları ve imkânsız konumları temizleyen, kuralları belgelenmiş temizlik adımı",
     "Sonraki bütün analizler bundan etkileniyor."],
    ["2", "Günleri birleştirerek gece yarısını aşan kesintileri de içeren tam kesinti envanteri",
     "Modül A değerlendirme kümesinin temeli."],
    ["3", "BAGİS benzetimi: 10 dk alt örnekleme ve 12 m altı gemilerin ayrılması", "Sonuçların kurum verisine taşınabilmesi."],
    ["4", "Kesintilerin konum (kıyıya uzaklık, derinlik), saat ve gemiye göre kırılımı",
     "Eksiklik mekanizmasının (MCAR/MAR/MNAR) belirlenmesi."],
    ["5", "is_fishing beyanı ile hız ve rota davranışının tutarlılık analizi", "Zayıf etiketin güvenilirliğinin ölçülmesi."],
]

TEAM_QUESTIONS = [
    "Kesinti sınıflarında 30–40 dk, 110–120 dk ve 360 dk üstü tanımsız. Bu aralıklar nasıl ele alınmalı?",
    "Veri, ≥1.000 mesaj filtresi nedeniyle kesintili gemi-günleri içermiyor. Filtrelenmemiş veri sağlanabilir mi, "
    "yoksa DMA arşivinden yeniden mi indirilmeli?",
    "2023–2024'te başlayan yinelenen kayıtların sebebi (ör. birden çok alıcı istasyon) biliniyor mu?",
]

TRANSFER_NOTE = ("Danimarka'da trol avcılığı baskın, Türkiye'de gırgır. BAGİS ~10 dk aralıklı ve 12 m üzeri gemileri "
                 "kapsıyor. Bu rapordaki oranlar (avcılık payı, kesinti sıklığı, hız dağılımları) Türkiye verisine doğrudan "
                 "aktarılamaz; aktarılabilir olan yöntem ve kodlardır.")


def provenance_rows(c):
    n = c.n
    return [
        ["Bilgi", "Değer"],
        ["Veri", "Veri paketi 2026-11-19 sürümü, 03_veri/ais_danimarka (salt okunur). datasets.yaml: dma-historical-ais / "
                 "dma-fishing-processed"],
        ["Başvuru kaynakları", "ITU-R M.1371-6 (02/2026), Tablo 1, 2, 46 (02.12.2026'da okundu). ITU MID tablosu: "
                               "src/ais_eda/reference/itu_mid.json (02.12.2026)."],
        ["Kapsam", f"{n(c.inv['n_files'])} dosya, {n(c.TOTAL)} satır; dağılımlar {c.dist['sample_days']} günlük sistematik "
                   f"örneklem ({c.dist['first_day']} → {c.dist['last_day']}, her 7. gün)."],
        ["Filtre", "Ham veri değiştirilmedi. Tüm veri sayımları ham satırlar üzerinde. Örneklemdeki değer dağılımları aynı "
                   "gemi + aynı saniye kopyaları ayıklanarak (ilk kopya tutularak) hesaplandı. Mesaj aralığı ve "
                   "hesaplanan hız için Δt = 0 çiftleri hariç."],
        ["Ayarlar", "configs/eda_01.yaml (seed 42; örneklem sistematik)."],
        ["Kod", f"git commit {c.commit}" + (" + commit edilmemiş değişiklikler" if c.dirty else "")],
        ["Ortam", "Python 3.12.10; requirements.txt / requirements-lock.txt (polars 2.2.0, duckdb 2.0.1, pyarrow 26.0.1, "
                  "pyproj 3.8.0)."],
        ["Tekrar üretilebilirlik", "Zincir 02.12.2026'da sıfırdan yeniden çalıştırıldı; rapordaki değerler birebir aynı çıktı."],
        ["Ara çıktılar", f"{WORK_ROOT.as_posix()}/eda_01, eda_02, eda_03 (paths.yaml: work_root)."],
    ]


RERUN_COMMANDS = ("python scripts/eda_01_inventory.py<br/>python scripts/eda_02_profile.py<br/>"
                  "python scripts/eda_03_distributions.py<br/>python scripts/eda_04_figures.py<br/>"
                  "python scripts/eda_05_report_pdf.py")
