"""EDA-01 team report (Turkish, formal, findings only). Called by eda_05_report_pdf.py."""
from datetime import date

from reportlab.platypus import PageBreak, Spacer

import report_common as rc


def build_story(g):
    c = rc.ctx(g)
    P, fig, table, box, n, pct, catn, x = c.P, c.fig, c.table, c.box, c.n, c.pct, c.catn, c.x
    st = []
    add = st.append

    # ---------------------------------------------------------------------------------------
    add(P("Danimarka AIS Balıkçı Gemisi Verisi: Veri Tanıma Raporu", "title"))
    add(P(f"EDA-01 · {date.today().strftime('%d.%m.%Y')} · Kapsam: veri içeriği, sütun tanımları, temel dağılımlar, "
          "veri dengesi ve veri kalitesi · Durum: keşif çalışması (veri değiştirilmedi, model kurulmadı)", "sub"))

    add(P("Özet", "h1"))
    add(P("<br/>".join([
        f"• Veri seti 2006–2026 dönemine ait <b>{n(c.TOTAL)}</b> AIS mesajı, <b>{n(c.n_vessels)}</b> gemi kimliği (MMSI) ve "
        f"17 sütundan oluşuyor. Kesintisiz günlük kapsam yalnız <b>2024-03-01 → 2026-07-19</b> dönemini (871 gün, "
        f"{n(c.cont_rows)} satır) kapsıyor; 2006–2023 dosyaları ayda bir gün içeriyor, 2013–2015 yok.",
        f"• Satırların <b>%{n(100 * c.dup_share, 1)}</b> kadarı aynı gemiye ait aynı saniyeli yinelenen kayıt; bağımsız "
        f"ölçüm sayısı ~{n(c.uniq)}. Pay 2022'ye kadar %2'nin altında, 2024'ten itibaren %30'un üstünde.",
        f"• Veri dengeli değil: verinin %{n(x['top10_share'])} kadarını gemilerin %10'u üretiyor; Class B payı "
        f"%{pct(catn('mobile_type', 'Class B'), c.TOTAL)}; avcılık beyanlı mesaj payı "
        f"%{pct(catn('nav_status', 'Engaged in fishing'), c.TOTAL)} (seçim filtresinin sonucu).",
        "• <b>is_fishing</b> zayıf bir etiket: beyanlı ve beyansız mesajların hız dağılımları neredeyse aynı.",
        f"• <b>ROT</b> bilgi taşımıyor (dolu değerlerde 0 olanların payı %{n(100 * x['rot_zero_share'], 1)}); "
        "<b>heading</b> hareket hâlinde büyük ölçüde COG ile aynı.",
        f"• Class A mesaj aralığı medyanı ~{n(c.dtA['0.5'])} sn; BAGİS (~10 dk) bu verinin yaklaşık {n(c.sparser)} katı "
        f"seyrek. Örneklemde ≥10 dk süren {n(c.gaps10)} doğal kesinti bulundu; kesintiler kıyıdan uzak Kuzey Denizi'nde sık.",
        f"• Kalite sorunları: çalışma alanı dışı koordinatlar ({n(c.prof['range_checks']['outside_study_box'])} satır), "
        f"fiziksel olarak imkânsız sıçramalar, geçersiz MMSI'ler ve AIS özel kodları. Temizlik yapılmadı.",
    ])))
    add(Spacer(1, 4))
    add(box("<br/>".join(f"{i + 1}. {q}" for i, q in enumerate(rc.TEAM_QUESTIONS)), c.WARN_BG,
            "Ekipten beklenen kararlar"))
    add(PageBreak())

    # ---------------------------------------------------------------------------------------
    add(P("1. Veri seti ve kapsam", "h1"))
    add(P("Kaynak: Danimarka Denizcilik Otoritesi (DMA) açık AIS arşivi. Paketteki veri yalnız balıkçı gemilerini "
          "içerir. Gemi-gün seçim koşulları: o gün ≥1.000 mesaj, ≥4 saat kayıt, 0,03–3,0° konum yayılımı ve zamanın "
          "≥%10'unda 0,5–5 knot hız. Bu koşullar veriyi aktif avcılık günlerine doğru eğiltir; filo için temsilî "
          "değildir. Kaynak: 03_veri/VERI_SOZLUGU.md."))
    add(fig("01_kapsam_yillara_gore", 15))
    add(table(rc.inventory_rows(c), [4.3, 4.2, 8.5]))
    add(Spacer(1, 6))
    add(fig("02_gunluk_gemi_sayisi", 15))
    add(P(f"Kesintisiz dönemde günlük gemi sayısı medyanı {n(x['vessels_day_median'])} (en az {x['vessels_day_min']}, en çok "
          f"{x['vessels_day_max']}). Hafta günü ve mevsim etkisi belirgin (Bölüm 4)."))
    add(PageBreak())

    # ---------------------------------------------------------------------------------------
    add(P("2. Sütun tanımları", "h1"))
    add(P("Her satır, bir geminin bir andaki bir AIS mesajıdır. Boş yüzdesi ve gözlenen aralık verinin tamamında hesaplandı."))
    add(table(rc.column_rows(c), rc.COLUMN_WIDTHS))
    add(Spacer(1, 4))
    add(P(rc.SOURCE_NOTE, "small"))
    add(PageBreak())

    # ---------------------------------------------------------------------------------------
    add(P("3. Temel dağılımlar", "h1"))
    add(fig("03_nav_status", 12))
    add(P(f"Avcılık beyanlı mesaj payı %{pct(catn('nav_status', 'Engaged in fishing'), c.TOTAL)}, 'Unknown value' "
          f"%{pct(catn('nav_status', 'Unknown value'), c.TOTAL)}. Cihaz sınıfı: Class A %{pct(catn('mobile_type', 'Class A'), c.TOTAL)}; "
          f"gemi tipi beyanı 'Fishing' %{pct(catn('ship_type', 'Fishing'), c.TOTAL)}."))
    add(fig("06_harita_yogunluk", 15))
    add(P("Mesajlar Kuzey Denizi, Skagerrak ve Kattegat'ta yoğunlaşıyor; en yoğun hücreler Skagen–Frederikshavn çevresi "
          "ve Kattegat'ın kuzeyinde. Avcılık beyanlı mesajlar Kuzey Denizi'nin açık sularına daha geniş yayılıyor; "
          "beyansız mesajlar kıyı şeridi ve geçiş hatlarında yoğunlaşıyor. En az 1.000 mesajlı hücrelerde beyanlı mesaj "
          f"payı bölgeye göre çok değişiyor: medyan %{n(x['cell_fish_share_p50'])}, alt %10'luk dilim "
          f"%{n(x['cell_fish_share_p10'])}, üst %10'luk dilim %{n(x['cell_fish_share_p90'])}."))
    add(fig("07_hiz_dagilimi", 15))
    add(P(f"Her iki grubun tepesi 2,5–3 knot aralığında (beyanlılarda %{n(x['sog_fish_peak'], 0)}, beyansızlarda "
          f"%{n(x['sog_nofish_peak'], 0)}). Beyanlı mesajlarda 0,5 knot altı payı %{n(x['sog_fish_lt05'], 1)}. "
          "Sonuç: is_fishing, davranışı ayırt etmekte zayıf."))
    add(fig("08_mesaj_araligi", 15))
    add(P(f"Mesaj aralığı medyanı Class A'da ~{n(c.dtA['0.5'])} sn, Class B'de ~{n(c.dtB['0.5'])} sn. Değerler ITU-R "
          "M.1371-6 Tablo 1–2'deki raporlama aralıklarıyla (Class A 0–14 kn'da 10 sn, Class B 'CS' 2 kn üstünde 30 sn) uyumlu."))
    add(fig("15_yon_pusula", 13))
    add(P("Kuzeydoğu–güneybatı yönleri baskın. Rotadaki kuzey (0°) çubuğu duran gemilerin varsayılan değerinden kaynaklanıyor."))
    add(fig("16_rota_pruva_farki", 15))
    add(P(f"Hareket eden gemilerde rota–pruva farkının ±10° içinde kalma payı: beyanlılarda %{n(x['diff10_fish'], 1)}, "
          f"beyansızlarda %{n(x['diff10_nofish'], 1)}."))
    add(fig("17_donus_hizi", 15))
    add(fig("11_gemi_boyu", 14))
    add(P(f"Boy medyanı ~{n(x['length_median'])} m; 12 m altı gemi payı %{n(x['length_lt12_share'], 0)} (BAGİS 12 m ve üzerini kapsar)."))
    add(fig("18_genislik", 15))
    add(fig("12_saat_dagilimi", 15))
    add(P("Mesajlar gün içinde neredeyse eşit dağılıyor. 00–03 UTC'deki kesinti düşüşü, yalnız gün içi kesintilerin "
          "sayılmasından kaynaklanan bir ölçüm etkisidir."))
    add(PageBreak())

    # ---------------------------------------------------------------------------------------
    add(P("4. Veri dengesi", "h1"))
    add(table(rc.balance_rows(c), [2.8, 7.4, 6.8]))
    add(Spacer(1, 6))
    add(fig("10_gemi_dengesi", 16))
    add(P("Bayrak ülkesine göre dağılım", "h2"))
    add(table(rc.country_rows(c), [6.5, 4.0, 2.5, 4.0]))
    add(PageBreak())

    # ---------------------------------------------------------------------------------------
    add(P("5. Veri kalitesi", "h1"))
    add(table(rc.quality_rows(c), rc.QUALITY_WIDTHS))
    add(Spacer(1, 6))
    add(fig("13_hesaplanan_hiz", 15))
    add(P("Hesaplanan hız, ardışık iki konum arasındaki geodezik (WGS-84) mesafenin süreye bölünmesiyle elde edildi."))
    add(PageBreak())

    # ---------------------------------------------------------------------------------------
    add(P("6. Kesinti onarımı açısından ön bulgular", "h1"))
    add(P(rc.gap_summary_text(c) + " Yöntem belgesindeki sınıflar 30–40 ve 110–120 dk aralıklarını kapsamıyor."))
    add(table(rc.gap_rows(c), [3.6, 2.4, 4.6, 2.6, 2.6]))
    add(Spacer(1, 6))
    add(fig("09_kesinti_siniflari", 15))
    add(fig("14_harita_kesinti_orani", 10))
    add(P("Kesinti oranı iç sularda düşük, kıyıdan uzak Kuzey Denizi'nde (4–8°D) yüksek. Olası sebep alıcı menzili; "
          "kıyıya uzaklıkla sınanmadığı için hipotez niteliğindedir."))
    add(box(rc.GAP_LIMITS, c.WARN_BG, "Sınırlılıklar"))
    add(PageBreak())

    # ---------------------------------------------------------------------------------------
    add(P("7. Önerilen sonraki adımlar", "h1"))
    add(table(rc.NEXT_STEPS, [0.7, 9.5, 6.8]))
    add(P("Türkiye verisine aktarılabilirlik", "h2"))
    add(P(rc.TRANSFER_NOTE))
    add(P("8. Yöntem ve kayıt", "h1"))
    add(P("Analiz beş script ile yapıldı: dosya envanteri (Parquet üst verisi), tüm veride DuckDB ile sütun profili, "
          "her 7. günden oluşan 125 günlük sistematik örneklemde dağılımlar, şekiller ve rapor. Mesafeler WGS-84 "
          "elipsoidi üzerinde geodezik olarak hesaplandı. Kod ve ayrıntılı açıklamalar depoda: scripts/, src/ais_eda/, "
          "configs/eda_01.yaml."))
    add(table(rc.provenance_rows(c), [3.6, 13.4]))
    add(Spacer(1, 6))
    add(P("Yeniden üretmek için (proje klasöründe, sanal ortam etkinken):", "small"))
    add(P(rc.RERUN_COMMANDS, "code"))
    return st
