{# Exact current contracts only. All other input rows remain unchanged and auditable. #}
{% macro silver_logging_v1_inventory() %}
select * from unnest(array<struct<event_label string,event_name string,event_category string,
 platform string,service_name string,route_policy string>>[
{% for r in silver_logging_v1_expected_contracts() %}
struct('{{ r[0] }}','{{ r[1] }}','{{ r[2] }}','{{ r[3] }}','{{ r[4] }}','{{ r[9] }}'),
{% endfor %}
{% for r in silver_logging_v1_service_catalog() %}
struct('{{ r[0] }}','{{ r[1] }}','{{ r[2] }}','{{ r[4] }}','{{ r[3] }}','{{ r[7] }}'){% if not loop.last %},{% endif %}
{% endfor %}
])
{% endmacro %}

{% macro silver_logging_v1_selected_ctes(relation) %}
_selection_inventory as ({{ silver_logging_v1_inventory() }}),
_selection_source as (select * from {{ relation }}),
_selection_eligible as (
 select e.* from _selection_source e join _selection_inventory r
 on (case when e.platform='ANDROID' then regexp_replace(e.event_label,r'_debug$','') else e.event_label end)=r.event_label
 and e.platform=r.platform and e.event_name=r.event_name and e.event_category=r.event_category
 where (r.route_policy='any' or coalesce(regexp_contains(e.page_location,r'^https?://[^/]+/category(?:[/?#]|$)'),false))
 and exists(select 1 from unnest(array<struct<platform string,event_name string,start_dt date,end_dt date>>[
 {% for s in var('silver_logging_v1_scopes', []) %}
 struct('{{ s.platform }}','{{ s.event_name }}',date('{{ s.start_dt }}'),date('{{ s.end_dt }}')){% if not loop.last %},{% endif %}
 {% endfor %}
 ]) s where s.platform=e.platform and s.event_name=e.event_name and e.event_dt between s.start_dt and s.end_dt)
)
{% endmacro %}

{% macro silver_logging_v1_selective_classify(relation) %}
with {{ silver_logging_v1_selected_ctes(relation) }},
_selection_mapped as ({{ silver_logging_v1_classify('_selection_eligible') }})
select * from _selection_mapped
union all
select e.* from _selection_source e left join _selection_eligible k using(event_id)
where k.event_id is null
{% endmacro %}

{% macro silver_logging_v1_audit_query(relation) %}
with {{ silver_logging_v1_selected_ctes(relation) }}
select e.event_dt,e.platform,e.event_name,
 case when k.event_id is not null then 'exact_current_contract'
      when (case when e.platform='ANDROID' then regexp_replace(e.event_label,r'_debug$','') else e.event_label end)
        in ({% for label in silver_logging_v1_frozen_labels() %}'{{ label }}'{% if not loop.last %},{% endif %}{% endfor %}) then 'frozen_preserved'
      when e.event_name in ('DA1','DA2') and strpos(coalesce(e.event_label,''),'__')>0 then 'held_for_review'
      else 'preserved_other' end as contract_status,
 count(*) as event_rows
from _selection_source e left join _selection_eligible k using(event_id)
group by 1,2,3,4
{% endmacro %}
