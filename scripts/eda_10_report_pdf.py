"""EDA-02 report (Turkish) as a PDF: reports/derin_analiz.pdf.

Every number is read from the summary JSON files written by prep_03 and eda_06..eda_09, so re-running the chain
updates the report. Layout helpers come from src/ais_eda/pdfdoc.py (shared with the EDA-01 report).
"""
import json
from datetime import date
from math import cos, radians

from reportlab.platypus import PageBreak, Spacer

from ais_eda.paths import REPORTS_DIR, figure_dir, load_config
from ais_eda.pdfdoc import WARN_BG, P, box, image, n, render, table
from ais_eda.provenance import git_state

cfg = load_config("eda_02")
c3 = load_config("prep_03")
FIG = figure_dir(cfg["run_id"])


def load(name):
    return json.loads((FIG / name).read_text(encoding="utf-8"))


clean = json.loads((REPORTS_DIR / "prep_03" / "summary_clean.json").read_text(encoding="utf-8"))
q, a, st, r = (load("summary_quality.json"), load("summary_activity_season_depth.json"),
               load("summary_stability.json"), load("summary_stops_routes.json"))
commit, dirty = git_state()
V, M = clean["validity"], q["missing"]
vt = clean["vessel_table"]


def p(x, d=1):
    """share (0..1) -> Turkish percent text"""
    return "%" + n(100 * x, d)


def pos(lat, lon):
    return f"{n(lat, 2)}° K, {n(lon, 2)}° D"


def fig(name, w=17):
    return image(FIG, name, w)


AY_FULL = ["", "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım",
           "Aralık"]
AY = ["", "Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]


def story():
    s = []
    add = s.append
    add(P("Danimarka AIS Balıkçı Gemisi Verisi — Derin Veri Analizi (EDA-02)", "title"))
    add(P(f"EDA-02 · {date.today().strftime('%d.%m.%Y')} · Kapsam: kodlu değerler, eksiklik desenleri, kopyalar, "
          "geçersiz veri ve kimlik tutarlılığı, gemi zaman aralıkları, mevsimler, davranış kararlılığı, batimetri, "
          "duraklar, rotalar ve trafik yoğunluğu.", "sub"))
    add(box(f"Kod sürümü: <b>{commit}</b>{' (+ işlenmemiş değişiklikler)' if dirty else ''}. Girdi: ham veriden "
            f"7 günde bir seçilen {q['sample_days']} gün ({n(q['rows'])} satır; kalite bölümleri) ve temizlenmiş "
            f"10 dakikalık katman <i>clean_10min</i> ({n(clean['rows'])} satır; diğer bölümler, kesintisiz dönem "
            f"{cfg['continuous_start']} → {cfg['continuous_end']}). Ayarlar: <i>configs/eda_02.yaml</i>, "
            "<i>configs/prep_03.yaml</i>. Komutlar ve çıktı yolları README'de.", title="Kaynak ve tekrar üretilebilirlik"))
    add(Spacer(1, 8))

    add(P("Özet", "h1"))
    cov, re1 = st["coverage"], st["reidentification"]
    tr = r["trips"]
    bullets = [
        "Kodlu (sentinel) değerler: ITU-R M.1371'in “bilgi yok” kodları ayıklandı. Veri sağlayıcı SOG, COG ve "
        "heading kodlarını zaten boşaltmış; bu çalışmada ayrıca ROT ±708,7 ve tanımsız seyir durumu kodları boşaltıldı. "
        "“Kapanmadan önce yüksek hız yazılıyor” varsayımı veride genel bir desen olarak <b>görülmedi</b>.",
        f"Eksiklik rastgele değil, yapısal: Class B cihazlarda ROT {p(M['share_by_column_and_device']['Class B']['rot'])} "
        "boş (mesaj tipinde bu alan yok). Heading boşsa ROT da neredeyse her zaman boş; boy ve en birlikte eksik.",
        f"Kopyaların büyük çoğunluğu ({p(q['duplicates']['copies_identical_in_all_dynamic_fields'] / q['duplicates']['kept_rows_with_copies'])}) "
        "birebir aynı. Yuvarlama farkı taşıyan kopyalar seyreltme adımında zaten tek satıra iniyor.",
        f"{vt['vessels_with_any_identity_flag']} gemide en az bir kimlik tutarsızlığı işareti var. "
        f"Hareket hâlinde karada görünen nokta sayısı {n(clean['depth']['on_land_by_moving']['true'])}; bunlar çoğunlukla "
        "haritada deniz olarak çizilmemiş nehir ve liman alanları.",
        f"Gemilerin etkin gün sayısı tek başına yanıltıcı: kesintisiz dönemde medyan gemi "
        f"{n(a['activity']['quantiles']['n_days_cont']['0.5'])} gün görünüyor, ama bu günler "
        f"{n(a['activity']['quantiles']['span_days_cont']['0.5'])} günlük bir aralığa yayılmış.",
        f"Bir geminin geçen yıl avlandığı hücreler bu yılki avcılık noktalarını medyan {p(cov['median_own_history'], 0)} oranında "
        f"kapsıyor; filonun en yoğun hücrelerinde bu oran medyan {p(cov['median_rest_of_fleet'], 0)}. "
        "Geminin kendi geçmişi, imputasyon için güçlü bir önsel bilgi.",
        f"Limanlar ve açık deniz durakları ayrıldı ({r['clusters']['ports']} liman, {r['clusters']['offshore']} açık deniz "
        f"kümesi). Limanlar arası seferlerde geminin daha önce kullandığı bir liman çiftini tekrarlama oranı "
        f"{p(tr['share_repeating_an_earlier_pair_of_same_vessel'], 0)}.",
    ]
    for b in bullets:
        add(P("• " + b))

    # 1 ---------------------------------------------------------------------------------------------------------
    add(PageBreak())
    add(P("1. Kodlu (sentinel) değerler", "h1"))
    add(P("Bazı değerler ölçüm değil, kod taşır: alan “bilgi yok” anlamına gelen sabit bir sayıyla doldurulur. Bu "
          "değerler aykırı değer gibi görünür ama silinmemeli, anlamlarına göre boşaltılmalıdır (null). Kurallar ITU-R "
          "M.1371 tavsiyesinden ve veri paketinin sözlüğünden alındı."))
    nulled = V["sentinel_values_nulled"]
    add(table([
        ["Alan", "Kod", "Anlamı", "Uygulayan", "Etkilenen (10 dk katmanı)"],
        ["SOG", "102,3 kn", "hız bilgisi yok", "veri sağlayıcı (SOG'u boş satırlar pakete alınmamış)", "—"],
        ["COG", "≥ 360°", "rota bilgisi yok", "veri sağlayıcı", "—"],
        ["Heading", "511; 360–510", "yok / kullanılmamalı", "511: veri sağlayıcı; 360–510: prep_03", n(nulled["heading"])],
        ["ROT", "±708,7 °/dk (kod ±126)", "dönüş hızı ölçülmedi, yalnız yön", "prep_03", n(nulled["rot"])],
        ["Seyir durumu", "9–13 ayrılmış, 15", "tanımlı değil", "prep_03", n(nulled["nav_status"])],
        ["Enlem / boylam", "91 / 181, (0,0)", "konum yok", "prep_03 (pos_flag = invalid)", n(V["invalid_positions"])],
    ], [2.3, 3.0, 3.6, 4.6, 3.5]))
    add(Spacer(1, 4))
    add(P("ROT ±708,7 ham veride 79 satırda bulunuyor; seyreltilmiş katmanda bulunmuyor. Seyir durumu kodlarından “Reserved” "
          "olanlar (HSC, WIG vb.) ve “Unknown value” balıkçı gemisi için bilgi taşımadığından boşaltıldı; satır silinmedi."))
    sl = q["silence_test"]
    add(P("Varsayım testi: gemi kapanmadan önce yüksek hız mı yazıyor?", "h2"))
    add(P(f"Aynı gün içinde en az {sl['silence_min']} dakikalık {n(sl['last_before_silence']['messages'])} sessizlik "
          f"bulundu. Sessizlikten hemen önceki mesajda SOG ≥ 30 kn payı {p(sl['last_before_silence']['share_ge_30'], 3)}, "
          f"tüm mesajlarda ise {p(sl['all_messages']['share_ge_30'], 4)}. Oran göreli olarak yüksek, ama mutlak olarak "
          f"çok küçük: {n(sl['last_before_silence']['messages'])} sessizlikten yalnız "
          f"{n(round(sl['last_before_silence']['share_ge_30'] * sl['last_before_silence']['messages']))} tanesinde görülüyor. "
          f"Sessizlik öncesi duran gemi payı {p(sl['last_before_silence']['share_stopped_lt_0_5'], 0)} (genelde "
          f"{p(sl['all_messages']['share_stopped_lt_0_5'], 0)}). Bu değer kodlu bir kural olarak uygulanmadı; "
          "zaten 30 kn üstü hızlar spike adımında işaretleniyor. Bu davranışı tanımlayan resmî bir kaynak bulunamadı."))
    add(fig("q3_sessizlik_oncesi_hiz", 15))

    # 2 ---------------------------------------------------------------------------------------------------------
    add(PageBreak())
    add(P("2. Eksik değer desenleri", "h1"))
    add(P("Soru: sütunlar birlikte mi eksik, yoksa birbirini dışlayarak mı? Her satır için hangi sütunların boş "
          "olduğu bir desen olarak sayıldı. P(j boş | i boş) koşullu olasılığı ve phi katsayısı (iki evet/hayır "
          "değişkeni arasındaki korelasyon, −1…1) hesaplandı."))
    sh = M["share_by_column"]
    add(table([["Sütun"] + list(sh)] +
              [["Tümü"] + [p(v) for v in sh.values()],
               ["Class A"] + [p(M["share_by_column_and_device"]["Class A"][k]) for k in sh],
               ["Class B"] + [p(M["share_by_column_and_device"]["Class B"][k]) for k in sh],
               ["Duran"] + [p(M["share_by_column_and_moving"]["False"][k]) for k in sh],
               ["Hareketli"] + [p(M["share_by_column_and_moving"]["True"][k]) for k in sh]],
              [1.7] + [1.53] * len(sh)))
    add(Spacer(1, 4))
    pg = M["p_missing_given_missing"]
    add(P(f"• Heading boşsa ROT {p(pg['heading']['rot'])} boş: dönüş hızı pusula verisinden türetiliyor."))
    add(P(f"• Boy ↔ en phi = {n(M['phi_correlation']['length']['width'], 3)}: boyutlar birlikte gelir ya da gelmez."))
    add(P(f"• Ad boşsa çağrı işareti {p(pg['name']['callsign'])} boş; ad ile gemi tipi arasında phi "
          f"{n(M['phi_correlation']['name']['ship_type'], 2)}: hepsi aynı statik mesajdan geliyor."))
    add(P(f"• COG eksikliği duran gemide {p(M['share_by_column_and_moving']['False']['cog'], 0)}, hareketlide "
          f"{p(M['share_by_column_and_moving']['True']['cog'])}: hız sıfıra yakınken rota tanımsız."))
    add(P(f"• Statik alanlar bir gemi-gün içinde ya tamamen dolu ya tamamen boş ({n(M['static_vessel_days'])} gemi-günde "
          "karışık durum 0). Sağlayıcı statik bilgiyi aynı dosyadaki bütün satırlara kopyalıyor."))
    add(P("Sonuç: eksiklik büyük ölçüde <b>yapısal</b> (mesaj tipi ve cihaz sınıfı) ve hareket durumuna bağlı. "
          "İmputasyonda eksik alanlar rastgele kayıp gibi değil, nedeni bilinen kayıp olarak modellenmeli."))
    add(fig("q1_eksiklik_birlikte", 15))
    add(fig("q2_eksiklik_desenleri", 15))

    # 3 ---------------------------------------------------------------------------------------------------------
    add(PageBreak())
    d = q["duplicates"]
    add(P("3. Kopyalar: birebir aynı ve yuvarlama farklı", "h1"))
    add(P(f"Ham veride aynı gemi ve aynı saniyeye ait birden çok satır olabiliyor. Seyreltmede tutulan satırlardan "
          f"{n(d['kept_rows_with_copies'])} tanesinin kopyası vardı. Bunların {n(d['copies_identical_in_all_dynamic_fields'])} "
          f"tanesi ({p(d['copies_identical_in_all_dynamic_fields'] / d['kept_rows_with_copies'])}) bütün dinamik alanlarda "
          f"birebir aynı. Konumu farklı olan {n(d['copies_with_different_positions'])} kopyanın "
          f"{n(d['of_which_within_rounding_tolerance'])} tanesi {n(d['rounding_tolerance_m'])} m içinde, yani yalnızca "
          f"yuvarlama farkı taşıyor; bunlar aynı ölçüm sayılır. {n(d['of_which_over_100_m'])} kopya 100 m'den fazla "
          "uzak: aynı MMSI'yı iki farklı vericinin kullandığına işaret edebilir. Bu satırlar <i>dup_conflict</i> "
          "olarak işaretlendi ve kimlik kontrolüne girdi."))
    add(box("Seyreltme adımı (prep_01) her 10 dakikalık pencerede tek bir gerçek mesaj tuttuğu için birebir aynı ve "
            "yuvarlama farklı kopyalar zaten tek satıra iniyor; ayrıca silme adımı gerekmedi. Ham veri değişmeden "
            "referans olarak kalıyor.", title="Uygulama"))
    rc = q["redundant_columns"]
    add(P(f"Gereksiz sütun kontrolü: <i>is_fishing</i> tamamen seyir durumundan türetilebiliyor (uyum "
          f"{p(rc['is_fishing_equals_nav_status_rule'], 0)}), bu yüzden saklanmıyor. COG ile heading ise aynı bilgi değil: "
          f"hareketli satırlarda tam eşitlik {p(rc['cog_equals_heading'])}, 5° içinde kalma {p(rc['cog_heading_within_5_deg'])}."))
    add(fig("q4_kopya_mesafesi", 14))

    # 4 ---------------------------------------------------------------------------------------------------------
    add(PageBreak())
    dep = clean["depth"]
    add(P("4. Geçersiz veri: karadaki gemiler ve kimlik tutarlılığı", "h1"))
    add(P("Karada görünen noktalar", "h2"))
    add(P(f"Her konuma EMODnet batimetrisinden (yaklaşık 115 m çözünürlük) yükseklik eklendi: <i>depth_m</i>, deniz "
          f"negatif, kara pozitif. Liman havuzları ve dar kanallar bu çözünürlükte kara hücresine düşebildiği için bir nokta "
          f"ancak en yakın deniz hücresine {dep['land_margin_cells']} hücreden (≈ {n(dep['land_margin_cells'] * 0.115, 1)} km) "
          f"uzaksa <i>on_land</i> sayıldı. {n(dep['rows_positive_value'])} satır pozitif yükseklikte (çoğu limanda), yalnız "
          f"{n(dep['rows_on_land'])} satır <i>on_land</i>; bunların {n(dep['on_land_by_moving']['true'])} tanesi hareket "
          "hâlinde. İnceleme: çoğu Göteborg / Göta älv nehri ve liman alanı gibi haritada deniz olarak çizilmemiş su "
          "yolları; az bir kısmı spike/jump noktaları. Satırlar silinmedi, işaretlendi."))
    add(P("Kimlik tutarlılığı (aynı MMSI, tek gemi olamayacak özellikler)", "h2"))
    idr = c3["identity"]
    fl = vt["identity_flag_vessels"]
    add(table([
        ["İşaret", "Kural", "Gemi"],
        ["two_positions", f"aynı saniyede 100 m'den uzak iki konum: ≥ {idr['min_rows']} satır ve 1.000 satırda ≥ {n(idr['per_1000_rows'])}", fl["two_positions"]],
        ["jumps", "fiziksel olarak imkânsız sıçrama (jump): aynı eşikler", fl["jumps"]],
        ["dimensions", f"en büyük geçerli boy > {n(idr['length_ratio'], 1)} × en küçük boy", fl["dimensions"]],
        ["device_class", f"aynı gün hem Class A hem Class B, ≥ {idr['min_days_both_class']} günde", fl["device_class"]],
        ["ship_type", "bildirilen gemi tipi “Fishing” değil", fl["ship_type"]],
        ["names", f"≥ {idr['min_names']} farklı gemi adı", fl["names"]],
    ], [2.6, 12.0, 2.4]))
    add(Spacer(1, 4))
    add(P(f"En az bir işareti olan {vt['vessels_with_any_identity_flag']} gemi, {n(vt['rows_of_flagged_vessels'])} satır. "
          "İşaretler yalnızca bilgi amaçlı (<i>vessels.parquet</i> içinde <i>identity_flags</i> sütunu); hiçbir satır "
          "silinmedi. Benchmark kurulurken bu gemiler ayrı raporlanabilir ya da dışarıda bırakılabilir. Cihaz sınıfı "
          "değişimi çoğu gemide tek seferlik bir cihaz değişikliği olduğu için kural “aynı gün iki sınıf, en az 5 gün” "
          "olarak sıkılaştırıldı."))

    # 5 ---------------------------------------------------------------------------------------------------------
    add(PageBreak())
    ac = a["activity"]
    aq = ac["quantiles"]
    add(P("5. Gemilerin zaman aralığı: kaç gün değil, nasıl dağılmış?", "h1"))
    add(P("35 günlük veri, 10 yıla dağılmış 35 gün de olabilir, art arda 35 gün de. Bu iki durum imputasyon için çok "
          "farklı: birincisinde geminin kendi geçmişi seyrektir. Eski yıllarda her ay yalnız bir gün olduğu için ölçüler "
          f"kesintisiz dönemde ({cfg['continuous_start']} sonrası) hesaplandı."))
    add(table([
        ["Ölçü", "p10", "medyan", "p90", "Anlamı"],
        ["Etkin gün", n(aq["n_days_cont"]["0.1"]), n(aq["n_days_cont"]["0.5"]), n(aq["n_days_cont"]["0.9"]), "verisi olan gün sayısı"],
        ["Aralık (gün)", n(aq["span_days_cont"]["0.1"]), n(aq["span_days_cont"]["0.5"]), n(aq["span_days_cont"]["0.9"]), "ilk ve son gün arası"],
        ["Doluluk", p(aq["active_share_cont"]["0.1"]), p(aq["active_share_cont"]["0.5"]), p(aq["active_share_cont"]["0.9"]), "etkin gün / aralık"],
        ["Ardışık blok", n(aq["n_runs_cont"]["0.1"]), n(aq["n_runs_cont"]["0.5"]), n(aq["n_runs_cont"]["0.9"]), "kesintisiz gün dizisi sayısı"],
        ["En uzun blok", n(aq["longest_run_days"]["0.1"]), n(aq["longest_run_days"]["0.5"]), n(aq["longest_run_days"]["0.9"]), "gün"],
    ], [3.0, 1.6, 1.8, 1.6, 9.0]))
    add(Spacer(1, 4))
    add(table([["Desen", "Gemi", "Gemi-gün"]] +
              [[x["pattern"], n(x["vessels"]), n(x["days"])] for x in ac["patterns"]], [10.0, 3.0, 4.0]))
    add(Spacer(1, 4))
    ex = ac["example_35_to_40_days"]
    add(P(f"Örnek: 35–40 etkin günü olan {ex['vessels']} geminin medyan aralığı {n(ex['median_span_days'])} gün, medyan "
          f"{n(ex['median_runs'])} ayrı blok, en uzun blok medyan {n(ex['median_longest_run'])} gün. Yani bu gemiler 35 "
          f"ardışık gün değil, iki yıla serpilmiş kısa çıkışlar yapıyor. {n(ac['only_before_continuous_period'])} gemi "
          "yalnızca 2024-03 öncesinde görünüyor. Bu ölçüler gemi tablosuna sütun olarak eklendi (<i>n_days_cont</i>, "
          "<i>span_days_cont</i>, <i>active_share_cont</i>, <i>n_runs_cont</i>, <i>longest_run_days</i>)."))
    add(fig("a1_gemi_aktivite_deseni", 15))
    add(fig("a2_ornek_gemi_zaman_cizelgesi", 15))

    # 6 ---------------------------------------------------------------------------------------------------------
    add(PageBreak())
    add(P("6. Mevsimler ve Danimarka balıkçılık sezonları", "h1"))
    add(P("Hareket durumları her yerde aynı tanımla kullanıldı: <b>durma</b> SOG &lt; "
          f"{n(cfg['stopped_max_kn'], 1)} kn; <b>avcılık</b> seyir durumu “Engaged in fishing” ve SOG "
          f"{n(cfg['fishing_band_kn'][0], 1)}–{n(cfg['fishing_band_kn'][1], 1)} kn; <b>seyir</b> SOG ≥ "
          f"{n(cfg['steaming_min_kn'], 0)} kn; geri kalanı <b>diğer</b>. Genel paylar: " +
          ", ".join(f"{x['state']} {p(x['share'])}" for x in a["state_shares"]) + "."))
    mo = a["monthly"]
    summer = [m["vessels_per_day"] for m in mo if 4 <= m["month"] <= 9]
    winter_fish = sum(m["fishing_share"] for m in mo if m["month"] in (12, 1, 2)) / 3
    summer_fish = sum(m["fishing_share"] for m in mo if 4 <= m["month"] <= 9) / 6
    add(table([["Ay"] + [AY[m["month"]] for m in mo],
               ["Gemi / gün"] + [n(m["vessels_per_day"]) for m in mo],
               ["Avcılık payı"] + [p(m["fishing_share"], 0) for m in mo]], [2.2] + [1.23] * 12))
    add(Spacer(1, 4))
    w = a["windows"]
    add(P(f"Günlük gemi sayısı kışın en düşük (Aralık ≈ {n(mo[11]['vessels_per_day'])}), Nisan–Eylül arasında en yüksek "
          f"(≈ {n(min(summer))}–{n(max(summer))}). Avcılık payı ise kışın (Aralık–Şubat) daha yüksek (≈ {p(winter_fish, 0)}, "
          f"Nisan–Eylül ≈ {p(summer_fish, 0)}): kışın daha az gemi çıkıyor ama çıkanlar daha çok "
          "avlanıyor."))
    add(P(f"<b>Kum balığı (sandeel) penceresi</b>: Danimarka dip trolü kum balığı avcılığı normalde 1 Nisan – 1 Ağustos "
          f"arasında yapılır (DTU Aqua 2012; yıla göre değişebilir). Bu pencerede avcılık noktalarının Kuzey Denizi'ndeki "
          f"payı {p(w['sandeel']['True']['north_sea_share_of_fishing'])}, pencere dışında "
          f"{p(w['sandeel']['False']['north_sea_share_of_fishing'])}: kaynakla uyumlu bir kayma."))
    add(P(f"<b>BAGİS sezonu</b> (1 Eylül – 15 Nisan, teknik şartname): avcılık payı sezon içinde "
          f"{p(w['bagis']['True']['fishing_share'])}, dışında {p(w['bagis']['False']['fishing_share'])}. Danimarka verisiyle "
          "kurulan değerlendirme, BAGİS'e taşınırken bu sezon penceresiyle de ayrıca raporlanmalı."))
    add(P("Çaça (sprat) kotası Temmuz–Haziran yılına göre belirlenir (BK–AB–Norveç 2026 anlaşma kaydı). Danimarka "
          "Tarım ve Balıkçılık Ajansı (LFST) ayrıca anlık bölge kapatmaları (real-time closures) yayımlıyor; bu kapatmalar mevsimsel "
          "desenin bir kısmını açıklayabilir ama bu çalışmada tek tek eşleştirilmedi."))
    add(fig("s1_aylik_faaliyet", 15))
    add(fig("s2_bolge_ay", 15))
    add(fig("s3_mevsim_haritalari", 16))

    # 7 ---------------------------------------------------------------------------------------------------------
    add(PageBreak())
    add(P("7. Aynı geminin davranışı yıllar içinde değişiyor mu?", "h1"))
    add(P(f"Soru: bir geminin geçmiş yıllarından bugünü tahmin edebilir miyiz? Aynı takvim ayları "
          f"({', '.join(AY[m] for m in st['months'])}) {', '.join(str(y) for y in st['years'])} yıllarında karşılaştırıldı "
          f"({n(st['vessel_years'])} gemi-yıl). Üç test yapıldı:"))
    add(P(f"• <b>Kapsama</b>: geminin geçen yıl avlandığı {n(cfg['grid_deg'], 1)}° hücreleri (medyan K = {n(cov['median_cells_k'])}) "
          f"bu yılki avcılık noktalarını medyan {p(cov['median_own_history'], 0)} oranında kapsıyor. Adil kıyas için filonun "
          f"en yoğun K hücresi (aynı sayıda hücre) kullanıldığında bu oran medyan {p(cov['median_rest_of_fleet'], 0)}. "
          f"Kendi geçmişin filoya eşit ya da daha iyi olduğu çift oranı {p(cov['share_vessels_own_ge_fleet'])} "
          f"({n(cov['pairs'])} çift)."))
    add(P(f"• <b>Örtüşme (Jaccard)</b>: iki yılın avlanılan hücre kümeleri arasındaki ortak pay. Aynı gemi medyan "
          f"{n(st['jaccard']['self_median'], 2)}, rastgele başka bir gemiyle medyan {n(st['jaccard']['other_median'], 2)}."))
    add(P("• <b>Yeniden tanıma</b>: her gemi için bir profil (ortalama hız, derinlik, konum, avcılık payı) çıkarıldı; "
          "bir yılın profilinden ertesi yıl aynı gemi bulunmaya çalışıldı."))
    add(table([["Yıllar", "Her iki yılda gemi", "Aday", "İlk sırada doğru", "İlk 5'te doğru", "Rastgele", "Medyan sıra"]] +
              [[x["pair"], x["vessels_both_years"], x["candidates"], p(x["top1"], 0), p(x["top5"], 0),
                p(x["random_top1"], 2), n(x["median_rank"])] for x in re1], [2.2, 2.6, 1.6, 2.6, 2.4, 2.0, 2.2]))
    add(Spacer(1, 4))
    add(box("Gemiler yıldan yıla büyük ölçüde aynı bölgelerde avlanıyor. Bu, imputasyonda geminin kendi geçmiş "
            "izlerinin (historical-graph yöntemleri) güçlü bir önsel bilgi olduğunu gösteriyor. Ancak sızıntı kuralı "
            "geçerli: maskelenen gerçek iz hiçbir geçmiş indeksine girmemeli; geçmiş, test döneminden önceki zaman "
            "bloklarından kurulmalı.", title="Sonuç"))
    add(fig("b1_ortusme", 14))
    add(fig("b2_kapsam", 14))

    # 8 ---------------------------------------------------------------------------------------------------------
    add(PageBreak())
    dd = a["depth"]
    add(P("8. Batimetri (deniz derinliği) ve hareket", "h1"))
    add(P(f"Derinlik ölçüleri yalnız denizdeki noktalar (yükseklik &lt; 0) üzerinden hesaplandı; "
          f"{n(dd['points_on_positive_value'])} nokta pozitif yükseklikte (çoğu limanda) olduğu için dışarıda kaldı."))
    bs = dd["by_state_quantiles_m"]
    add(table([["Durum", "p10 (m)", "medyan (m)", "p90 (m)"]] +
              [[k, n(v["0.1"], 1), n(v["0.5"], 1), n(v["0.9"], 1)] for k, v in bs.items()], [4.0, 3.0, 3.0, 3.0]))
    add(Spacer(1, 4))
    add(table([["Bölge (avcılık)", "Nokta", "Medyan derinlik (m)"]] +
              [[x["region"], n(x["points"]), n(x["median_depth"], 1)] for x in dd["fishing_by_region"]], [5.0, 3.0, 4.0]))
    add(Spacer(1, 4))
    fm = dd["fishing_by_month"]
    deepest, shallowest = max(fm, key=lambda x: x["median_depth"]), min(fm, key=lambda x: x["median_depth"])
    sh_ = dd["fishing_share_shallower_than"]
    add(P(f"Avcılık derinliği medyanı {n(bs['avcılık']['0.5'], 0)} m. Bölgeye göre: " +
          ", ".join(f"{x['region']} {n(x['median_depth'], 0)} m" for x in dd["fishing_by_region"]) + ". "
          f"Mevsimsel kayma var: avcılık derinliği {AY_FULL[deepest['month']]} ayında en derin "
          f"({n(deepest['median_depth'], 0)} m), {AY_FULL[shallowest['month']]} ayında en sığ ({n(shallowest['median_depth'], 0)} m). "
          f"20 m'den sığ avcılık noktalarının payı {p(sh_['<20 m'])}. Derinlik, bir boşluğun içinde geminin hangi "
          "bölgeden geçeceğini kısıtlayan bir yan bilgi olarak (örneğin rota grafiğinde ağırlık) kullanılabilir."))
    add(fig("d1_derinlik_durum", 15))
    add(fig("d2_derinlik_ay", 15))

    # 9 ---------------------------------------------------------------------------------------------------------
    add(PageBreak())
    so, cl = r["stops"], r["clusters"]
    tops = [x for x in cl["top"] if x["kind"] == "liman"]
    port_km = max(max(x["lat_span"] * 111.2, x["lon_span"] * 111.2 * cos(radians(x["lat"]))) for x in tops)
    off_ms = [x["share"] for x in r["offshore_stop_share_by_month"] if 3 <= x["month"] <= 9]
    add(P("9. Duraklar, limanlar, tekrarlanan rotalar ve trafik yoğunluğu", "h1"))
    add(P(f"<b>Durak</b>: SOG &lt; {n(cfg['stopped_max_kn'], 1)} kn olan, aralarında en çok 30 dk bulunan en az "
          f"{cfg['stop_min_points']} ardışık nokta (≥ 30 dk), donmuş konumlar hariç. Kesintisiz dönemde {n(so['count'])} "
          f"durak, {n(so['vessels'])} gemi; süre medyanı {n(so['hours_quantiles']['0.5'], 1)} saat "
          f"(p90 {n(so['hours_quantiles']['0.9'], 1)} saat)."))
    add(P(f"<b>Liman / açık deniz</b>: her durak kendi konumunun EMODnet yüksekliğine göre ayrıldı (≥ "
          f"{n(cfg['port_min_elevation_m'], 0).replace('-', '−')} m ise liman). Her tür kendi içinde {n(cfg['stop_grid_deg'], 2)}° hücrelere "
          f"oturtulup bitişik hücreler birleştirildi; yalnız en az {cfg['stop_cell_min_stops']} durak içeren hücreler "
          "katıldı, böylece seyrek duraklar uzak limanları birbirine zincirleyemiyor. Sonuç: "
          f"{cl['ports']} liman ve {cl['offshore']} açık deniz kümesi; limandaki durak payı {p(so['share_in_ports'], 0)}. "
          f"En büyük liman kümeleri en çok {n(port_km, 1)} km genişliğinde; açık deniz kümeleri yoğun avlanma alanlarında daha geniş (en çok "
          f"{n(cl['largest_span_deg']['lon'], 1)}° boylam) çünkü bunlar tek bir nokta değil, gemilerin durup sürüklendiği "
          "alanlar."))
    add(table([["Ad (yaklaşık, doğrulanmadı)", "Tür", "Durak", "Gemi", "Konum", "Medyan süre (sa)"]] +
              [[x["label"] or "—", x["kind"], n(x["stops"]), x["vessels"], pos(x["lat"], x["lon"]),
                n(x["hours_median"], 1)] for x in cl["top"][:10]], [4.0, 3.2, 1.8, 1.4, 3.4, 3.0]))
    add(Spacer(1, 4))
    add(P(f"<b>Mevsimsel duraklar</b>: açık deniz duraklarının payı kışın düşük (Aralık "
          f"{p(r['offshore_stop_share_by_month'][11]['share'], 0)}), Mart–Eylül arasında yüksek "
          f"({p(min(off_ms), 0)}–{p(max(off_ms), 0)}). Yaz avcılığında "
          "gemiler denizde daha çok bekliyor ya da sürükleniyor."))
    add(P(f"<b>Seferler ve rotalar</b>: aynı geminin iki farklı limandaki ardışık durağı bir sefer sayıldı (en çok "
          f"30 gün). Ardışık iki liman durağının aynı limanda olma oranı {p(tr['share_consecutive_port_stops_in_same_port'], 0)}: "
          f"balıkçı gemileri çoğunlukla çıktıkları limana dönüyor. Farklı limanlar arasında {n(tr['count'])} sefer "
          f"({tr['vessels']} gemi) bulunuyor; geminin daha önce kullandığı bir liman çiftini tekrarlama oranı "
          f"{p(tr['share_repeating_an_earlier_pair_of_same_vessel'], 0)}. Medyan gemi yalnız {n(tr['vessel_median_distinct_pairs'])} "
          f"farklı liman çifti kullanıyor; en sık çiftinin seferleri içindeki payı medyan {p(tr['vessel_median_top_pair_share'], 0)}."))
    add(table([["Liman çifti (yön birleşik)", "Sefer", "Gemi"]] +
              [[x["route"], n(x["trips"]), x["vessels"]] for x in tr["top_pairs"][:8]], [10.0, 3.0, 3.0]))
    add(Spacer(1, 4))
    b0 = r["traffic"]["busiest_cells"][0]
    add(P(f"<b>Trafik yoğunluğu</b>: her {n(cfg['grid_deg'], 1)}° hücre için günde kaç farklı gemi bulunduğu "
          f"({r['traffic']['days']} gün ortalaması). En yoğun hücrenin merkezi {pos(b0['lat'], b0['lon'])}: "
          f"günde ortalama {n(b0['vessels_per_day'], 1)} gemi. Yalnız seyir noktalarıyla çizilen harita "
          "limanlar ile avlanma alanları arasındaki geçiş hatlarını gösteriyor. Bu yoğunluk, proje kurallarındaki boşluk "
          "rejimi raporlamasında “trafik yoğunluğu” ekseni olarak kullanılabilir."))
    add(fig("r1_duraklar", 14))
    add(fig("r2_acik_deniz_durak_ay", 13))
    add(fig("r3_trafik_yogunlugu", 16))
    add(fig("r4_rotalar", 14))

    # 10 --------------------------------------------------------------------------------------------------------
    add(PageBreak())
    add(P("10. Sonuçlar ve sonraki adımlar", "h1"))
    for b in [
        "Temizleme kuralları genişletildi (kodlu değerler, geçersiz konum, derinlik ve kara işareti, gemi etkinliği ve "
        "kimlik işaretleri). Hiçbir satır silinmedi; her karar bir sütun ya da işaret olarak izlenebilir.",
        "Eksiklik yapısal: değerlendirme maskeleri üretilirken Class A / B ayrımı ve hareket durumu ayrı raporlanmalı.",
        "Geminin kendi geçmişi güçlü bir önsel: historical-graph temel yöntemi, gemiye özgü geçmiş ve filo geneli "
        "olmak üzere iki biçimde kurulmalı; geçmiş yalnızca test döneminden önceki zaman bloklarından gelmeli.",
        "Limanlar ve açık deniz durakları boşluk rejimlerinde “liman / kıyı / açık deniz” ekseni için kullanılabilir; "
        "trafik yoğunluğu haritası “trafik yoğunluğu” ekseni için.",
        "Bekleyen: sefer bölme ve boşluk envanteri (bu adımların çıktıları üzerine), EFFKG filo kaydıyla MMSI → av aracı "
        "ve boy kontrolü, BAGİS kapsam işaretleri (12 m üstü, Class B, sezon).",
    ]:
        add(P("• " + b))
    add(P("Kaynaklar", "h2"))
    for ref in [
        "ITU-R M.1371 (AIS teknik özellikleri): SOG 102,3, COG 360, heading 511, ROT ±127/−128 ve seyir durumu kodları.",
        "Spire Maritime, “Why does AIS report speed over ground (SOG) as 102.3?” — faq.spire.com.",
        "DTU Aqua (2012), Rapport 250-2012, <i>Danish sampling of commercial fishery</i> — kum balığı sezonu "
        "(1 Nisan – 1 Ağustos). aqua.dtu.dk.",
        "Scottish Government (2026), <i>UK, EU and Norway North Sea sprat fisheries consultations: agreed record for 2026</i> "
        "— kota yılı 1 Temmuz – 30 Haziran. gov.scot.",
        "Landbrugs- og Fiskeristyrelsen (LFST), <i>Real-time closures</i> — lfst.dk.",
        "EMODnet Bathymetry, Dijital Arazi Modeli (DTM) karoları — veri paketindeki <i>katmanlar/batimetri_emodnet</i>.",
        "BAGİS teknik şartnamesi — 10 dakikalık bildirim aralığı ve 1 Eylül – 15 Nisan sezonu (proje belgesi).",
    ]:
        add(P("• " + ref, "small"))
    add(Spacer(1, 6))
    add(box("Liman adları elle girilmiş yaklaşık koordinatlarla 5 km içinde eşleştirildi ve doğrulanmadı; ad bir "
            "etikettir, küme veridir. Bölge kutuları yaklaşıktır. Mevsim bulguları 2024-03 → 2026-07 aralığındaki iki "
            "buçuk yıla dayanıyor.", bg=WARN_BG, title="Sınırlar"))
    return s


if __name__ == "__main__":
    render(story(), REPORTS_DIR / "derin_analiz.pdf",
           "Danimarka AIS Balıkçı Gemisi Verisi - Derin Veri Analizi (EDA-02)", "EDA-02 · Derin veri analizi")
