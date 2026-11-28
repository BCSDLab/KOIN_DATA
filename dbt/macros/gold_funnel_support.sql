{# Versioned support policy for the current new-logging contract.
   Latest specification: 30ed836134b76d8f7a4f015f86b28557b99a5daf.
   Bus entry and app cafeteria entry lost their previous exact label contract;
   service Entry flags do not certify ordered funnel steps.
   Unsupported is not zero conversion. Main observation is a separate gate. #}
{% macro gold_funnel_support() %}
select *,if(funnel_id='cafeteria' and platform='IOS',
 'more_callback_sessions_require_path_evidence','') as route_note
from unnest(array<struct<funnel_id string,platform string,supported bool,reason string>>[
{% for f in ['signup','shop','bus','cafeteria','timetable','board'] %}
{% for p in ['WEB','ANDROID','IOS'] %}
{% set reason = 'signup_steps_4_5_unverified' if f=='signup' else
  ('entry_mapping_pending_current_spec' if f=='bus' or (f=='cafeteria' and p!='WEB') else
  ('share_not_supported_on_web' if f=='cafeteria' and p=='WEB' else
  ('explore_not_mapped_on_app' if f=='timetable' and p!='WEB' else
  ('explore_not_mapped_on_web' if f=='board' and p=='WEB' else 'supported')))) %}
struct('{{ f }}','{{ p }}',{{ 'true' if reason=='supported' else 'false' }},'{{ reason }}'),
{% endfor %}{% endfor %}
struct(cast(null as string),null,false,'sentinel')
]) where funnel_id is not null
{% endmacro %}
