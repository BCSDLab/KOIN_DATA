{# Notion specification mappings, not deployment evidence. Output schema is unchanged.
   All rule tuples: label, owner, category, service, stage, platforms, source page.
   No date is inferred from the Notion edit date. #}
{# Generated from pinned GitHub contracts; deployment/coverage is not certified. #}
{% macro silver_logging_v1_rules() %}
{% set rules = [
 ('main__main__shop_entry__main_entry__click','DA2','click','shop','entry',['ANDROID'],'a3a0221954bc839dab9e01d137ff675f','any'),
 ('main__main__shop_entry__main_entry__click','DA2','click','shop','entry',['IOS'],'a3a0221954bc839dab9e01d137ff675f','any'),
 ('shop__main__shop_entry__popular_entry__click','DA1','click','shop','entry',['WEB'],'b2e0221954bc8234869c0157e41a0f06','any'),
 ('shop__main__shop_entry__popular_entry__click','DA1','click','shop','entry',['ANDROID'],'b2e0221954bc8234869c0157e41a0f06','any'),
 ('shop__main__shop_entry__popular_entry__click','DA1','click','shop','entry',['IOS'],'b2e0221954bc8234869c0157e41a0f06','any'),
 ('shop__header__shop_entry__header_entry__click','DA1','click','shop','entry',['WEB'],'3ca0221954bc837e896d8119e6803aae','any'),
 ('shop__shop_list__shop_detail__entry__click','DA1','click','shop','shop_view',['WEB'],'75e0221954bc825f89bc01b07bb7c890','any'),
 ('shop__shop_list__shop_detail__entry__click','DA1','click','shop','shop_view',['ANDROID'],'75e0221954bc825f89bc01b07bb7c890','any'),
 ('shop__shop_list__shop_detail__entry__click','DA1','click','shop','shop_view',['IOS'],'75e0221954bc825f89bc01b07bb7c890','any'),
 ('shop__shop_detail__contact__phone__click','DA1','click','shop','call',['WEB'],'d270221954bc821d95768159502d9ad2','any'),
 ('shop__shop_detail__contact__phone__click','DA1','click','shop','call',['ANDROID'],'d270221954bc821d95768159502d9ad2','any'),
 ('shop__shop_detail__contact__phone__click','DA1','click','shop','call',['IOS'],'d270221954bc821d95768159502d9ad2','any'),
 ('bus__bus_search__search__departure_confirm__select','DA1','select','bus','set_od',['WEB'],'cec0221954bc828f9ef9818bf3a57ff6','any'),
 ('bus__bus_search__search__departure_confirm__select','DA1','select','bus','set_od',['ANDROID'],'cec0221954bc828f9ef9818bf3a57ff6','any'),
 ('bus__bus_search__search__departure_confirm__select','DA1','select','bus','set_od',['IOS'],'cec0221954bc828f9ef9818bf3a57ff6','any'),
 ('bus__bus_search__search__arrival_confirm__select','DA1','select','bus','set_od',['WEB'],'2480221954bc82d8a689011b4a63d210','any'),
 ('bus__bus_search__search__arrival_confirm__select','DA1','select','bus','set_od',['ANDROID'],'2480221954bc82d8a689011b4a63d210','any'),
 ('bus__bus_search__search__arrival_confirm__select','DA1','select','bus','set_od',['IOS'],'2480221954bc82d8a689011b4a63d210','any'),
 ('bus__bus_search__search__click','DA1','click','bus','search',['WEB'],'ae70221954bc825dae4e013953990e99','any'),
 ('bus__bus_search__search__click','DA1','click','bus','search',['ANDROID'],'ae70221954bc825dae4e013953990e99','any'),
 ('bus__bus_search__search__click','DA1','click','bus','search',['IOS'],'ae70221954bc825dae4e013953990e99','any'),
 ('cafeteria__header__cafeteria_entry__header_entry__click','DA1','click','cafeteria','entry',['WEB'],'f910221954bc8272a94c01214f79c69d','any'),
 ('cafeteria__cafeteria__meal_time__select','DA1','select','cafeteria','explore',['WEB'],'0e60221954bc82dbbcbf019100dba7ae','any'),
 ('cafeteria__cafeteria__meal_time__select','DA1','select','cafeteria','explore',['ANDROID'],'0e60221954bc82dbbcbf019100dba7ae','any'),
 ('cafeteria__cafeteria__meal_time__select','DA1','select','cafeteria','explore',['IOS'],'0e60221954bc82dbbcbf019100dba7ae','any'),
 ('cafeteria__cafeteria__share__kakao__click','DA1','click','cafeteria','share',['ANDROID'],'3130221954bc825b920801c76d5be32c','any'),
 ('cafeteria__cafeteria__share__kakao__click','DA1','click','cafeteria','share',['IOS'],'3130221954bc825b920801c76d5be32c','any'),
 ('timetable__header__timetable_entry__header_entry__click','DA1','click','timetable','entry',['WEB'],'3e20221954bc83d6890b81d1c1bcc92d','any'),
 ('timetable__main_profile__timetable_entry__entry__click','DA1','click','timetable','entry',['WEB'],'9480221954bc8373976081128db48fe4','any'),
 ('timetable__main_profile__timetable_entry__entry__click','DA1','click','timetable','entry',['ANDROID'],'9480221954bc8373976081128db48fe4','any'),
 ('timetable__main_profile__timetable_entry__entry__click','DA1','click','timetable','entry',['IOS'],'9480221954bc8373976081128db48fe4','any'),
 ('timetable__timetable_edit__search__click','DA1','click','timetable','explore',['WEB'],'f590221954bc8245839d815022d80f1d','any'),
 ('timetable__timetable__search__curriculum__select','DA1','select','timetable','explore',['WEB'],'50c0221954bc828ab2e501134fa6bb43','any'),
 ('timetable__timetable__semester_manage__select','DA1','select','timetable','explore',['WEB'],'5240221954bc833283d98127b097a84a','any'),
 ('timetable__timetable__timetable_export__image_save__click','DA1','click','timetable','save',['WEB'],'f170221954bc82f1ae6c811a499d60fa','any'),
 ('timetable__timetable__timetable_export__image_save__click','DA1','click','timetable','save',['ANDROID'],'f170221954bc82f1ae6c811a499d60fa','any'),
 ('timetable__timetable__timetable_export__image_save__click','DA1','click','timetable','save',['IOS'],'f170221954bc82f1ae6c811a499d60fa','any'),
 ('board__main__notice_entry__title_entry__click','DA2','click','board','entry',['WEB'],'ac00221954bc825189bf81ab024cf2a4','any'),
 ('main__main__notice_entry__navigation_entry__click','DA2','click','board','entry',['ANDROID'],'8d80221954bc823d8ff78144ad5d2c41','any'),
 ('main__main__notice_entry__navigation_entry__click','DA2','click','board','entry',['IOS'],'8d80221954bc823d8ff78144ad5d2c41','any'),
 ('board__main_notice__search__entry__click','DA2','click','board','explore',['ANDROID'],'3ca0221954bc82d695ca012786d7dfde','any'),
 ('board__main_notice__search__entry__click','DA2','click','board','explore',['IOS'],'3ca0221954bc82d695ca012786d7dfde','any'),
 ('board__notice_search__search__submit','DA2','submit','board','explore',['ANDROID'],'90a0221954bc826086c001f65f1a9c37','any'),
 ('board__notice_search__search__submit','DA2','submit','board','explore',['IOS'],'90a0221954bc826086c001f65f1a9c37','any'),
 ('board__main_notice__notice_detail__entry__click','DA2','click','board','read',['WEB'],'1220221954bc821cbf5a818cf7f633ea','any'),
 ('board__main_notice__notice_detail__entry__click','DA2','click','board','read',['ANDROID'],'1220221954bc821cbf5a818cf7f633ea','any'),
 ('board__main_notice__notice_detail__entry__click','DA2','click','board','read',['IOS'],'1220221954bc821cbf5a818cf7f633ea','any'),
 ('board__main_notice__notice_detail__popular_post_entry__click','DA2','click','board','read',['WEB'],'a360221954bc8326af0781e8a69edc77','any'),
 ('account__header__sign_up__header_entry__click','DA2','click','account','signup_start',['WEB'],'9ea0221954bc833b95ea01aebe168ff5','any'),
 ('account__login__sign_up__entry__click','DA2','click','account','signup_start',['WEB'],'bff0221954bc8377bd7981ac7ca001fb','any'),
 ('account__login__sign_up__entry__click','DA2','click','account','signup_start',['ANDROID'],'bff0221954bc8377bd7981ac7ca001fb','any'),
 ('account__login__sign_up__entry__click','DA2','click','account','signup_start',['IOS'],'bff0221954bc8377bd7981ac7ca001fb','any'),
 ('account__sign_up_policy__sign_up__terms_agree__click','DA2','click','account','terms_agreement',['WEB'],'ab10221954bc83a8a54681a1048ec806','any'),
 ('account__sign_up_policy__sign_up__terms_agree__click','DA2','click','account','terms_agreement',['ANDROID'],'ab10221954bc83a8a54681a1048ec806','any'),
 ('account__sign_up_policy__sign_up__terms_agree__click','DA2','click','account','terms_agreement',['IOS'],'ab10221954bc83a8a54681a1048ec806','any'),
 ('account__identity_verification__sign_up__code_verify_success__click','DA2','click','account','identity_verification',['WEB'],'4ed0221954bc83d0aaf20139e6be5bfb','any'),
 ('account__identity_verification__sign_up__code_verify_success__click','DA2','click','account','identity_verification',['ANDROID'],'4ed0221954bc83d0aaf20139e6be5bfb','any'),
 ('account__identity_verification__sign_up__code_verify_success__click','DA2','click','account','identity_verification',['IOS'],'4ed0221954bc83d0aaf20139e6be5bfb','any'),
 ('account__user_type_selection__sign_up__user_type__click','DA2','click','account',none,['ANDROID'],'44f0221954bc83179e8d81550cbcdc6d','any'),
 ('account__user_type_selection__sign_up__user_type__click','DA2','click','account',none,['IOS'],'44f0221954bc83179e8d81550cbcdc6d','any'),
 ('account__user_type_selection__sign_up__user_type__click','DA2','click','account',none,['WEB'],'04d0221954bc8209947b811c1331c49e','any'),
 ('account__input_user_info__sign_up__confirm__click','DA2','click','account',none,['WEB'],'4d00221954bc833d8007011f8d4764c1','any'),
 ('account__input_user_info__sign_up__confirm__click','DA2','click','account',none,['ANDROID'],'4d00221954bc833d8007011f8d4764c1','any'),
 ('account__input_user_info__sign_up__confirm__click','DA2','click','account',none,['IOS'],'4d00221954bc833d8007011f8d4764c1','any'),
 ('account__main_profile__login__entry__click','DA2','click','account',none,['ANDROID'],'eeb0221954bc8211937181c4678c723b','any'),
 ('account__main_profile__login__entry__click','DA2','click','account',none,['IOS'],'eeb0221954bc8211937181c4678c723b','any'),
 ('account__main_profile__logout__click','DA2','click','account',none,['ANDROID'],'8380221954bc839b835b819e6eecff8d','any'),
 ('account__main_profile__logout__click','DA2','click','account',none,['IOS'],'8380221954bc839b835b819e6eecff8d','any'),
 ('account__password_change__password_change__confirm__click','DA2','click','account',none,['ANDROID'],'3b20221954bc8260a12f81cfd390cfc0','any'),
 ('account__password_change__password_change__confirm__click','DA2','click','account',none,['IOS'],'3b20221954bc8260a12f81cfd390cfc0','any'),
 ('account__password_change__password_change__confirm__click','DA2','click','account',none,['WEB'],'7240221954bc8230bb0201a5392a6dd8','any')
] %}
{{ return(rules) }}
{% endmacro %}




{% macro silver_logging_v1_frozen_labels() %}
{# Preserve the existing results, not a new interpretation of frozen events. #}
{{ return(['cafeteria__cafeteria__soldout_submit',
 'cafeteria__dining__abtest__exposure','cafeteria__dining__soldout__start',
 'cafeteria__dining__soldout__select','cafeteria__dining__soldout__photo',
 'cafeteria__dining__soldout__submit','cafeteria__dining__soldout__exit']) }}
{% endmacro %}

{% macro silver_logging_v1_classify(relation,scopes=none,legacy_labels=none,diagnostic_only=false) %}
{% if target.name != 'dev' or target.database != 'koin-stage-438512' %}
 {% set approval = var('silver_logging_v1_production_contract', {}) %}
 {% if target.name != 'prod' or target.database != 'kap-chat'
    or approval.get('approved') is not sameas true
    or approval.get('project') != 'kap-chat'
    or approval.get('mode') != 'exact_current_contracts'
    or approval.get('hold_policy') != 'preserve_and_report'
    or approval.get('spec_revision') != var('silver_logging_v1_spec_revision', '')
    or not modules.re.fullmatch('[a-f0-9]{40}',approval.get('spec_revision',''))
    or not approval.get('evidence','') %}
  {{ exceptions.raise_compiler_error('Silver logging v1 is Stage-only without an explicit approved Production contract') }}
 {% endif %}
 {% if (scopes if scopes is not none else var('silver_logging_v1_scopes', [])) != approval.get('scopes', []) %}
  {{ exceptions.raise_compiler_error('Production mapping scopes differ from reviewed contract') }}
 {% endif %}
{% endif %}
{% set scopes = scopes if scopes is not none else var('silver_logging_v1_scopes', []) %}
{% if not scopes %}
  {{ exceptions.raise_compiler_error('Explicit silver_logging_v1_scopes with evidence required') }}
{% endif %}
{% for s in scopes %}
  {% if s.platform not in ['WEB','ANDROID','IOS'] or s.event_name not in ['DA1','DA2']
     or not s.get('evidence','') %}
    {{ exceptions.raise_compiler_error('Invalid Silver naming scope or missing evidence') }}
  {% endif %}
  {% set start = modules.datetime.datetime.strptime(s.start_dt,'%Y-%m-%d').date() %}
  {% set end = modules.datetime.datetime.strptime(s.end_dt,'%Y-%m-%d').date() %}
  {% if start > end %}{{ exceptions.raise_compiler_error('Invalid Silver scope interval') }}{% endif %}
{% endfor %}
{% set legacy_labels = legacy_labels if legacy_labels is not none else var('silver_logging_v1_legacy_labels', []) %}
{% for r in legacy_labels %}
  {% if r.platform not in ['WEB','ANDROID','IOS'] or r.event_name not in ['DA1','DA2']
     or not r.get('evidence','') or not r.get('source_url','').startswith('https://')
     or not modules.re.fullmatch('[A-Za-z0-9_]+',r.event_label)
     or not modules.re.fullmatch('[A-Za-z0-9_]+',r.event_category) %}
    {{ exceptions.raise_compiler_error('Exact legacy contract and evidence required; no patterns') }}
  {% endif %}
  {% set start = modules.datetime.datetime.strptime(r.start_dt,'%Y-%m-%d').date() %}
  {% set end = modules.datetime.datetime.strptime(r.end_dt,'%Y-%m-%d').date() %}
  {% if start>end %}{{ exceptions.raise_compiler_error('Invalid legacy interval') }}{% endif %}
{% endfor %}
{% if diagnostic_only and var('silver_logging_validation_enabled',false) is not sameas true %}
 {{ exceptions.raise_compiler_error('Diagnostic mode requires explicit synthetic validation') }}
{% endif %}
with rule_contracts as (
  select r.* except(platforms),platform
  from unnest(array<struct<event_label string,event_name string,event_category string,
    service_name string,funnel_stage string,platforms array<string>,route_policy string>>[
  {% for r in silver_logging_v1_rules() %}
    struct('{{ r[0] }}','{{ r[1] }}','{{ r[2] }}','{{ r[3] }}',
      {{ "'"~r[4]~"'" if r[4] is not none else 'cast(null as string)' }},
      [{% for p in r[5] %}'{{ p }}'{% if not loop.last %},{% endif %}{% endfor %}],
      '{{ r[7] if r|length>7 else 'any' }}'){% if not loop.last %},{% endif %}
  {% endfor %}
  ]) r cross join unnest(r.platforms) platform
),
service_rules as (
 select distinct event_label,event_name,event_category,platform,service_name,route_policy,
   coalesce(funnel_stage='entry',false) as entry_flag
 from rule_contracts
 union all
 select r.event_label,r.event_name,r.event_category,r.platform,r.service_name,r.route_policy,r.entry_flag
 from unnest(array<struct<event_label string,event_name string,event_category string,
   service_name string,platform string,entry_flag bool,source_page string,route_policy string>>[
 {% for r in silver_logging_v1_service_catalog() %}
 struct('{{ r[0] }}','{{ r[1] }}','{{ r[2] }}','{{ r[3] }}','{{ r[4] }}',
   {{ 'true' if r[5] else 'false' }},'{{ r[6] }}','{{ r[7] if r|length>7 else 'any' }}'){% if not loop.last %},{% endif %}
 {% endfor %}
 ]) r
),
funnel_rules as (
 select event_label,event_name,event_category,platform,funnel_stage,route_policy
 from rule_contracts where funnel_stage is not null
),
scopes as (
 {% for s in scopes %}
 select '{{ s.platform }}' as platform,'{{ s.event_name }}' as event_name,
   date('{{ s.start_dt }}') as start_dt,date('{{ s.end_dt }}') as end_dt
 {% if not loop.last %}union all{% endif %}
 {% endfor %}
),
legacy_labels as (
 select * from unnest(array<struct<platform string,event_name string,event_label string,
   event_category string,start_dt date,end_dt date>>[
 {% for r in legacy_labels %}
 struct('{{ r.platform }}','{{ r.event_name }}','{{ r.event_label }}','{{ r.event_category }}',
   date('{{ r.start_dt }}'),date('{{ r.end_dt }}')){% if not loop.last %},{% endif %}
 {% endfor %}
 ])
),
comparison_labels as (
 select e.*,if(e.platform='ANDROID',regexp_replace(e.event_label,r'_debug$',''),e.event_label) as _silver_v1_label
 from {{ relation }} e
),
eligible as (
 select e.*,exists(select 1 from scopes s where s.platform=e.platform and s.event_name=e.event_name
   and e.event_dt between s.start_dt and s.end_dt)
   and strpos(coalesce(e.event_label,''),'__')>0
   and e._silver_v1_label not in ({% for label in silver_logging_v1_frozen_labels() %}'{{ label }}'{% if not loop.last %},{% endif %}{% endfor %})
   and not exists(select 1 from legacy_labels l where l.platform=e.platform and l.event_name=e.event_name
     and l.event_label=e.event_label and l.event_category=e.event_category
     and e.event_dt between l.start_dt and l.end_dt)
   as apply_v1
 from comparison_labels e
),
mapped as (
 select e.* replace(
   case when not e.apply_v1 then e.service_name
     when sr.service_name is not null then sr.service_name
     {% if diagnostic_only %}else 'unmapped'
     {% else %}else error('Silver v1 service contract missing; publication blocked')
     {% endif %}end as service_name,
   case when not e.apply_v1 then e.funnel_stage
     when sr.route_policy='mobile_web_category' and not coalesce(
       regexp_contains(e.page_location,r'^https?://[^/]+/category(?:[/?#]|$)'),false)
       {% if diagnostic_only %}then cast(null as string)
       {% else %}then error('Silver v1 route contract missing; publication blocked'){% endif %}
     else fr.funnel_stage end as funnel_stage),sr.entry_flag as new_entry_flag
 from eligible e
 left join service_rules sr on e.apply_v1 and e._silver_v1_label=sr.event_label
   and e.event_name=sr.event_name and e.event_category=sr.event_category and e.platform=sr.platform
 left join funnel_rules fr on e.apply_v1 and e._silver_v1_label=fr.event_label
   and e.event_name=fr.event_name and e.event_category=fr.event_category and e.platform=fr.platform
   and (fr.route_policy!='mobile_web_category' or
     regexp_contains(e.page_location,r'^https?://[^/]+/category(?:[/?#]|$)'))
),
ordered as (
 select m.* replace(case when m.apply_v1 then case
   when m.funnel_stage in ('entry','signup_start') then 1
   when m.funnel_stage in ('shop_view','set_od','explore','terms_agreement') then 2
   when m.funnel_stage in ('call','search','share','save','read','identity_verification') then 3
   end else m.step_order end as step_order)
 from mapped m
)
select o.* except(apply_v1,new_entry_flag,_silver_v1_label) replace(
 if(o.apply_v1,coalesce(o.new_entry_flag,false),o.is_entry_event) as is_entry_event,
 if(o.apply_v1,coalesce(o.funnel_stage in ('call','search','share','save','read'),false),o.is_core_action) as is_core_action,
 if(o.apply_v1,'service',o.stage_scope) as stage_scope,
 if(o.apply_v1,o.step_order,o.service_step_order) as service_step_order)
from ordered o
{% endmacro %}
