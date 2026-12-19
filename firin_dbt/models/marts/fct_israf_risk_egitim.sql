with israf as (
    select * from {{ ref('fct_israf_ve_fire_analizi') }}
),

takvim as (
    select
        tarih,
        haftanin_gunu,
        hafta_sonu_mu,
        hava_durumu,
        sicaklik,
        festival_gunu_mu
    from {{ ref('dim_tarih') }}
)

select
    i.israf_kayit_id,
    i.siparis_tarihi,
    case
        when i.siparis_tarihi <= date '2024-09-30' then 'egitim'
        else 'test'
    end as donem,
    i.fire_orani as hedef_ham_fire_orani,
    i.fire_maliyeti as ref_fire_maliyeti,
    i.potansiyel_ciro_kaybi as ref_potansiyel_ciro_kaybi,
    i.satilan_adet                                          as ref_satilan_adet,
    i.magaza_id,
    i.urun_adi,
    i.kategori,
    i.saklama_tipi,
    i.bozulabilirlik,
    i.raf_omru_gun,
    t.haftanin_gunu,
    t.hafta_sonu_mu,
    i.mevsim,
    t.hava_durumu,
    t.sicaklik,
    t.festival_gunu_mu,
    avg(i.fire_orani) over gecmis as gecmis_fire_ort_k5,
    avg(i.satilan_adet) over gecmis as gecmis_satis_ort_k5,
    count(*) over gecmis as gecmis_gozlem_sayisi
from israf as i
left join takvim as t
    on i.siparis_tarihi = t.tarih
window gecmis as (
    partition by i.magaza_id, i.urun_adi
    order by i.siparis_tarihi
    rows between 5 preceding and 1 preceding
)
order by i.magaza_id, i.urun_adi, i.siparis_tarihi
