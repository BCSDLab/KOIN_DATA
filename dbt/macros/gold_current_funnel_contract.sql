{# Gold evidence selection only; no Silver reclassification or legacy mutation. #}
{% macro gold_current_funnel_predicate(alias='e') %}
(
{% for r in silver_logging_v1_expected_contracts() if r[5] is not none and r[9]=='any' %}
{% if not loop.first %} OR {% endif %}
((CASE WHEN {{ alias }}.platform='ANDROID' THEN REGEXP_REPLACE({{ alias }}.event_label,r'_debug$','') ELSE {{ alias }}.event_label END)='{{ r[0] }}'
 AND {{ alias }}.event_name='{{ r[1] }}' AND {{ alias }}.event_category='{{ r[2] }}'
 AND {{ alias }}.platform='{{ r[3] }}' AND {{ alias }}.service_name='{{ r[4] }}'
 AND {{ alias }}.funnel_stage='{{ r[5] }}' AND {{ alias }}.service_step_order={{ r[6] }})
{% endfor %}
)
{% endmacro %}
