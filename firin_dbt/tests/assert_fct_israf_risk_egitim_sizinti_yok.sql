-- fct_israf_risk_egitim icin sizinti, sutun kumesi ve pencere sozlesmesi testi
-- Satir donerse test basarisiz olur.

with tekillik_hatasi as (
    select
        magaza_id,
        urun_adi,
        siparis_tarihi,
        count(*) as n
    from {{ ref('fct_israf_risk_egitim') }}
    group by 1, 2, 3
    having count(*) > 1
),

donem_sinir_hatasi as (
    select *
    from {{ ref('fct_israf_risk_egitim') }}
    where
        (donem = 'egitim' and siparis_tarihi > date '2024-09-30')
        or (donem = 'test' and siparis_tarihi <= date '2024-09-30')
),

soguk_baslangic_hatasi as (
    select *
    from {{ ref('fct_israf_risk_egitim') }}
    where
        gecmis_gozlem_sayisi = 0
        and (gecmis_fire_ort_k5 is not null or gecmis_satis_ort_k5 is not null)
),

pencere_aralik_hatasi as (
    select *
    from {{ ref('fct_israf_risk_egitim') }}
    where
        gecmis_gozlem_sayisi < 0
        or gecmis_gozlem_sayisi > 5
        or (gecmis_gozlem_sayisi > 0 and (gecmis_fire_ort_k5 is null or gecmis_satis_ort_k5 is null))
),

beklenen_sutunlar as (
    select sutun
    from (
        values
            ('israf_kayit_id'), ('siparis_tarihi'), ('donem'),
            ('hedef_ham_fire_orani'), ('ref_fire_maliyeti'),
            ('ref_potansiyel_ciro_kaybi'), ('ref_satilan_adet'),
            ('magaza_id'), ('urun_adi'), ('kategori'), ('saklama_tipi'),
            ('bozulabilirlik'), ('raf_omru_gun'), ('haftanin_gunu'),
            ('hafta_sonu_mu'), ('mevsim'), ('hava_durumu'), ('sicaklik'),
            ('festival_gunu_mu'), ('gecmis_fire_ort_k5'),
            ('gecmis_satis_ort_k5'), ('gecmis_gozlem_sayisi')
    ) as t(sutun)
),

gercek_sutunlar as (
    select column_name as sutun
    from information_schema.columns
    where table_schema = 'marts'
      and table_name = 'fct_israf_risk_egitim'
),

sutun_kumesi_hatasi as (
    select sutun, 'fazla' as tur
    from gercek_sutunlar
    where sutun not in (select sutun from beklenen_sutunlar)
    union all
    select sutun, 'eksik' as tur
    from beklenen_sutunlar
    where sutun not in (select sutun from gercek_sutunlar)
),

pencere_bagimsiz_kontrol as (
    select
        magaza_id,
        urun_adi,
        siparis_tarihi,
        gecmis_fire_ort_k5,
        avg(hedef_ham_fire_orani) over (
            partition by magaza_id, urun_adi
            order by siparis_tarihi, israf_kayit_id
            rows between 5 preceding and 1 preceding
        ) as beklenen_fire_ort_k5,
        gecmis_satis_ort_k5,
        avg(ref_satilan_adet) over (
            partition by magaza_id, urun_adi
            order by siparis_tarihi, israf_kayit_id
            rows between 5 preceding and 1 preceding
        ) as beklenen_satis_ort_k5
    from {{ ref('fct_israf_risk_egitim') }}
),

pencere_uyusmazlik_hatasi as (
    select *
    from pencere_bagimsiz_kontrol
    where
        abs(coalesce(gecmis_fire_ort_k5, -1) - coalesce(beklenen_fire_ort_k5, -1)) > 1e-6
        or abs(coalesce(gecmis_satis_ort_k5, -1) - coalesce(beklenen_satis_ort_k5, -1)) > 1e-6
)

select 'tekillik' as hata_tipi from tekillik_hatasi
union all
select 'donem_siniri' as hata_tipi from donem_sinir_hatasi
union all
select 'soguk_baslangic' as hata_tipi from soguk_baslangic_hatasi
union all
select 'pencere_araligi' as hata_tipi from pencere_aralik_hatasi
union all
select 'sutun_kumesi' as hata_tipi from sutun_kumesi_hatasi
union all
select 'pencere_uyusmazlik' as hata_tipi from pencere_uyusmazlik_hatasi
