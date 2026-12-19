-- fct_israf_risk_egitim icin sizinti ve pencere sozlesmesi testi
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
)

select 'tekillik' as hata_tipi from tekillik_hatasi
union all
select 'donem_siniri' as hata_tipi from donem_sinir_hatasi
union all
select 'soguk_baslangic' as hata_tipi from soguk_baslangic_hatasi
union all
select 'pencere_araligi' as hata_tipi from pencere_aralik_hatasi