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

yasakli_sutun_hatasi as (
    select column_name
    from information_schema.columns
    where lower(table_name) = 'fct_israf_risk_egitim'
      and lower(column_name) in (
          'fire_orani',
          'mevcut_stok',
          'satilan_adet',
          'zayi_adet',
          'potansiyel_ciro_kaybi'
      )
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
select 'yasakli_sutun' as hata_tipi from yasakli_sutun_hatasi
union all
select 'pencere_uyusmazlik' as hata_tipi from pencere_uyusmazlik_hatasi