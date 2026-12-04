CASE WHEN count(DISTINCT jsonb_build_array(metric_dt, observation_user_id))>=30 THEN CASE WHEN min(period_n)=0 THEN 1.0 ELSE (count(DISTINCT jsonb_build_array(metric_dt, observation_user_id)) FILTER (WHERE (
{% set selected_platforms = filter_values('platform_dominant')|unique|list %}
{% if selected_platforms %}
{% for platform in selected_platforms %}{% if not loop.first %} OR {% endif %}
{{ [platform]|where_in }} = ANY(observation_return_platforms){% endfor %}
{% else %}cardinality(observation_return_platforms)>0{% endif %}
)))::numeric / NULLIF(count(DISTINCT jsonb_build_array(metric_dt, observation_user_id)),0) END END
