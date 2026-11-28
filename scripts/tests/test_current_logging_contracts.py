"""Independent contract-source and behavioral guard checks. No cloud calls."""
import ast,collections,datetime,importlib.util,json,pathlib,re,sys,unittest,shutil,tempfile
from types import SimpleNamespace
from jinja2 import Environment,StrictUndefined
ROOT=pathlib.Path(__file__).resolve().parents[2];DAGS=ROOT/"airflow/dags"
sys.path.insert(0,str(DAGS))
from dbt_ga4_late_policy import make_plan,equal,query_budget
FROZEN={'cafeteria__dining__abtest__exposure', 'cafeteria__dining__soldout__start', 'cafeteria__dining__soldout__submit', 'cafeteria__dining__soldout__photo', 'cafeteria__dining__soldout__select', 'cafeteria__cafeteria__soldout_submit', 'cafeteria__dining__soldout__exit'}
def data(name,var="rules"):
 text=(ROOT/"dbt/macros"/name).read_text()
 raw=re.search(r"{% set "+var+r" = (\[[\s\S]*?\]) %}",text)[1]
 for a,b in [("none","None"),("true","True"),("false","False")]:raw=re.sub(r"\b"+a+r"\b",b,raw)
 return ast.literal_eval(raw)
def render(diagnostic=False,platform="ANDROID",owner="DA1"):
 text=(ROOT/"dbt/macros/silver_logging_v1.sql").read_text()
 text=text[text.index("{% macro silver_logging_v1_classify"): ]
 env=Environment(undefined=StrictUndefined,extensions=["jinja2.ext.do"])
 def error(msg):raise ValueError(msg)
 scope=dict(platform=platform,event_name=owner,start_dt="2026-11-01",end_dt="2026-11-30",evidence="SYNTHETIC_ONLY")
 module=env.from_string(text).make_module({
 "target":SimpleNamespace(name="dev",database="koin-stage-438512"),
 "var":lambda n,d=None:True if n=="silver_logging_validation_enabled" else d,
 "exceptions":SimpleNamespace(raise_compiler_error=error),"modules":SimpleNamespace(datetime=datetime,re=re),
 "silver_logging_v1_rules":lambda:data("silver_logging_v1.sql"),
 "silver_logging_v1_service_catalog":lambda:data("silver_logging_v1_catalog.sql"),
 "silver_logging_v1_frozen_labels":lambda:["cafeteria__dining__abtest__exposure","cafeteria__dining__soldout__start","cafeteria__dining__soldout__select","cafeteria__dining__soldout__photo","cafeteria__dining__soldout__submit","cafeteria__dining__soldout__exit","cafeteria__cafeteria__soldout_submit"]})
 return str(module.silver_logging_v1_classify("fixture",[scope],[],diagnostic))
def expanded():
 out=[]
 for r in data("silver_logging_v1.sql"):
  for p in r[5]:out.append(dict(label=r[0],owner=r[1],category=r[2],service=r[3],platform=p,stage=r[4],entry=r[4]=="entry",route=r[7]))
 for r in data("silver_logging_v1_catalog.sql"):
  out.append(dict(label=r[0],owner=r[1],category=r[2],service=r[3],platform=r[4],stage=None,entry=r[5],route=r[7]))
 return out
# Keep DAG helpers out of dbt plugin discovery after imports.
sys.path[:] = [p for p in sys.path if p != str(pathlib.Path(__file__).resolve().parents[2]/"airflow/dags")]

class CurrentContracts(unittest.TestCase):
 def test_all_resolved_source_keys_match_without_aliases(self):
  source=json.loads((ROOT/"contracts/logging_spec_snapshot.json").read_text())
  expected={(c["label"],n,k,p) for c in source["contracts"] if c["status"]=="current" and c["label"] not in FROZEN for n in c["names"] for k in c["categories"] for p in c["platforms"]}
  rows=expanded();actual=[(r["label"],r["owner"],r["category"],r["platform"]) for r in rows]
  self.assertEqual(len(actual),len(set(actual)));self.assertEqual(set(actual),expected)
  self.assertEqual(len(expected),1025)
 def test_pending_contracts_are_not_assumed_resolved(self):
  review=json.loads((ROOT/"contracts/mapping_review.json").read_text());self.assertEqual(len(review["pending_labels"]),8)
  self.assertTrue(set(review["pending_labels"]).isdisjoint(r["label"] for r in expanded()))
 def test_photo_swipe_android_is_narrow_exception(self):
  rows=expanded();photo="real_estate__room_detail__photo_view__slide__swipe"
  self.assertEqual({r["platform"] for r in rows if r["label"]==photo},{"IOS","ANDROID"})
  self.assertFalse(any(r["platform"]!="IOS" and r["label"].endswith("__swipe") and r["label"]!=photo for r in rows))
 def test_verified_owner_corrections(self):
  rows=expanded()
  for label,owner in [("main__main__shop_entry__main_entry__click","DA2"),("shop__main__shop_entry__popular_entry__click","DA1"),("main__main__bus_entry__timetable_entry__click","DA2")]:
   self.assertEqual({r["owner"] for r in rows if r["label"]==label},{owner})
 def test_entry_is_not_automatically_a_funnel_or_core(self):
  rows=expanded()
  for label in ["main__main__meal__click","ticket__main__bus_entry__ticket_entry__click","club__header__club_entry__header_entry__click"]:
   matches=[r for r in rows if r["label"]==label];self.assertTrue(matches)
   self.assertTrue(all(r["entry"] and r["stage"] is None for r in matches))
  self.assertTrue(all(r["stage"] not in ["main","form_entry","signup_complete"] for r in rows))
 def test_retired_labels_not_current_and_existing_preparation_kept(self):
  self.assertTrue((ROOT/"contracts/previous_silver_mapping.json").is_file())
  self.assertTrue({"main_to_bus","main__main__more__click","main__main__bus_entry__search_entry__click"}.isdisjoint(r["label"] for r in expanded()))
 def test_generation_is_deterministic(self):
  spec=importlib.util.spec_from_file_location("sync_contracts",ROOT/"scripts/sync_logging_contracts.py");m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
  files=[ROOT/"dbt/macros"/n for n in ["silver_logging_v1.sql","silver_logging_v1_catalog.sql","silver_logging_v1_expected.sql"]]
  before=[p.read_bytes() for p in files]
  with tempfile.TemporaryDirectory() as temp:
   root=pathlib.Path(temp);shutil.copytree(ROOT/"contracts",root/"contracts")
   shutil.copytree(ROOT/"dbt/macros",root/"dbt/macros")
   m.generate(root)
   self.assertEqual(before,[(root/"dbt/macros"/p.name).read_bytes() for p in files])
 def test_supported_gold_funnels_have_all_current_mapping_steps(self):
  text=(ROOT/"dbt/macros/gold_funnel_support.sql").read_text()
  sql=str(Environment().from_string(text).module.gold_funnel_support())
  support=re.findall(r"struct\('([^']+)','([^']+)',(true|false),'([^']+)'\)",sql)
  self.assertEqual(len(support),18)
  needed={"shop":{"entry","shop_view","call"},"bus":{"entry","set_od","search"},
          "cafeteria":{"entry","explore","share"},"timetable":{"entry","explore","save"},
          "board":{"entry","explore","read"},"signup":{"signup_start","terms_agreement","identity_verification","form_entry","signup_complete"}}
  for funnel,platform,supported,reason in support:
   if supported=="true":
    service="account" if funnel=="signup" else funnel
    stages={r["stage"] for r in expanded() if r["service"]==service and r["platform"]==platform}
    self.assertTrue(needed[funnel]<=stages,(funnel,platform,stages))
   else:self.assertNotEqual(reason,"supported")
 def test_comparison_label_does_not_replace_raw_label(self):
  sql=render();self.assertIn("regexp_replace(e.event_label,r'_debug$','')",sql)
  self.assertIn("e._silver_v1_label=sr.event_label",sql)
  self.assertIn("except(apply_v1,new_entry_flag,_silver_v1_label)",sql)
  self.assertNotIn("end as event_label",sql)
  self.assertIn("Silver v1 service contract missing",sql)
 def test_web_category_route_preserved(self):
  rows=[r for r in expanded() if r["platform"]=="WEB" and "__main_category__category_navigation__" in r["label"]]
  self.assertTrue(rows);self.assertTrue(all(r["route"]=="mobile_web_category" for r in rows))
class SourceAndPreservation(unittest.TestCase):
 def test_positive_scan_cap_and_invalid_values(self):
  self.assertEqual(query_budget({},{}),1073741824)
  self.assertEqual(query_budget({'maximum_bytes_billed':123},{}),123)
  for bad in [True,False,0,-1,'123']:
   with self.assertRaises(ValueError):query_budget({'maximum_bytes_billed':bad},{})
  for bad in ['','-1','1GB']:
   with self.assertRaises(ValueError):query_budget({}, {'KOIN_DATA_STAGE_MAX_BYTES_BILLED':bad})
 def test_zero_target_or_lookback_is_waiting(self):
  for empty in ["20261108","20261109"]:
   tables={k:dict(rows=10,created=1,modified=2) for k in ["20261108","20261109"]};tables[empty]["rows"]=0
   plan=make_plan("20261109","20261110",tables,{},"test")
   self.assertFalse(plan["ready"]);self.assertIn(empty,plan["pending"][0]["missing_daily"])
 def test_unknown_row_count_cannot_authorize_replacement(self):
  plan=make_plan("20261109","20261110",{k:dict(created=1,modified=2) for k in ["20261108","20261109"]},{},"test")
  self.assertFalse(plan["ready"])
 def test_preservation_guard_checks_multiplicity(self):
  sql=equal("old_rows","new_rows");self.assertIn("COUNT(*) AS copies",sql);self.assertIn("TO_JSON_STRING(t)",sql)
  self.assertNotEqual(collections.Counter(["same","same"]),collections.Counter(["same"]))
if __name__=="__main__":unittest.main()

