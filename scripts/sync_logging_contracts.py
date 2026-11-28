"""Generate explicit current Silver contracts from a pinned, reviewed GitHub snapshot.
No cloud calls. Retired preparation is history only, never an automatic alias.
"""
import argparse,json,pathlib,re
ROOT=pathlib.Path(__file__).resolve().parents[1]
# Explicit analytical service domains, not a generic label-prefix fallback in SQL.
SERVICES={x:x for x in ["account","banner","board","bus","cafeteria","callvan","chat","club","course_practice","department","facility","main","owner","real_estate","shop","team_recruit","timetable"]}
SERVICES["ticket"]="bus"
FROZEN_LABELS={'cafeteria__dining__abtest__exposure', 'cafeteria__dining__soldout__start', 'cafeteria__dining__soldout__submit', 'cafeteria__dining__soldout__photo', 'cafeteria__dining__soldout__select', 'cafeteria__cafeteria__soldout_submit', 'cafeteria__dining__soldout__exit'}
ENTRY_ADDITIONS={
"bus__main__bus_entry__search_entry__click",
"main__main__meal__click",
"ticket__main__bus_entry__ticket_entry__click",
"timetable__main__timetable_entry__title_entry__click",
"timetable__main__timetable_entry__widget_entry__click",
"club__header__club_entry__header_entry__click",
"club__footer__club_entry__footer_entry__click",
"team_recruit__main_category__category_navigation__team_recruit_entry__click",
"board__main_category__category_navigation__lost_item_entry__click",
"facility__main_category__category_navigation__facility_entry__click",
"department__main_category__category_navigation__department_entry__click",
"cafeteria__main_category__category_navigation__cafeteria_entry__click",
"shop__main_category__category_navigation__shop_entry__click",
"timetable__main_category__category_navigation__timetable_entry__click",
"bus__main_category__category_navigation__timetable_entry__click",
"bus__main_category__category_navigation__search_entry__click",
"callvan__main_category__category_navigation__callvan_entry__click",
"chat__main_category__category_navigation__chat_entry__click",
"real_estate__main_category__category_navigation__real_estate_entry__click",
"owner__main_category__category_navigation__owner_entry__click",
}
def literal(x):
 if x is None:return "none"
 if isinstance(x,bool):return str(x).lower()
 if isinstance(x,int):return str(x)
 if isinstance(x,list):return "["+",".join(literal(v) for v in x)+"]"
 if not re.fullmatch(r"[A-Za-z0-9_:/.-]+",x):raise ValueError("Unsafe mapping literal")
 return "'"+x+"'"
def macro(name,var,rows):
 return ("{# Generated from pinned GitHub contracts; deployment/coverage is not certified. #}\n"
  +"{% macro "+name+"() %}\n{% set "+var+" = [\n"
  +",\n".join(" ("+",".join(literal(v) for v in row)+")" for row in rows)
  +"\n] %}\n{{ return("+var+") }}\n{% endmacro %}\n")
def generate(root=ROOT):
 snap=json.loads((root/"contracts/logging_spec_snapshot.json").read_text())
 old=json.loads((root/"contracts/previous_silver_mapping.json").read_text())
 base_old=old["silver_logging_v1.sql"];cat_old=old["silver_logging_v1_catalog.sql"]
 old_policy={}
 for r in cat_old:old_policy[r[0],r[4]]=(r[3],r[5])
 for r in base_old:
  for p in r[5]:old_policy[r[0],p]=(r[3],r[4]=="entry")
 current={};pending=[];frozen=set()
 for c in snap["contracts"]:
  if c["label"] in FROZEN_LABELS:
   frozen.add(c["label"]);continue
  if c["status"]!="current":
   pending.append(c);continue
  if len(c["names"])!=1 or len(c["categories"])!=1:raise ValueError("Ambiguous current contract")
  for p in c["platforms"]:
   key=(c["label"],p)
   if key in current and any(current[key][k]!=c[k] for k in ["names","categories","screens"]):raise ValueError("Conflicting platform contract")
   current[key]=c
 retained=[];retired=[];seen=set()
 for r in base_old:
  for p in r[5]:
   c=current.get((r[0],p))
   if c is None or r[2]!=c["categories"][0]:
    retired.append({"label":r[0],"platform":p,"reason":"no identical current label/category/platform"});continue
   key=(r[0],c["names"][0],r[2],p)
   if key in seen:raise ValueError("Duplicate funnel policy")
   seen.add(key)
   retained.append((r[0],c["names"][0],r[2],r[3],r[4],[p],c["source_page"],r[7] if len(r)>7 else "any"))
 catalog=[]
 for (label,p),c in sorted(current.items()):
  owner=c["names"][0];category=c["categories"][0]
  if (label,owner,category,p) in seen:continue
  service,entry=old_policy.get((label,p),(SERVICES[label.split("__")[0]],False))
  if label=="main__main__meal__click":service="cafeteria"
  if label in ENTRY_ADDITIONS:entry=True
  route="mobile_web_category" if p=="WEB" and label in ENTRY_ADDITIONS and "__main_category__category_navigation__" in label else "any"
  catalog.append((label,owner,category,service,p,entry,c["source_page"],route))
 # Independent old expected semantics are retained only for identical current keys.
 expected=[]
 for r in old["silver_logging_v1_expected.sql"]:
  c=current.get((r[0],r[3]))
  if c and r[2]==c["categories"][0]:
   expected.append((r[0],c["names"][0],r[2],r[3],r[4],r[5],r[6],r[7],r[8],r[9],c["source_page"]))
 macro_path=root/"dbt/macros/silver_logging_v1.sql";text=macro_path.read_text()
 replacement=macro("silver_logging_v1_rules","rules",retained).split('\n',1)[1].rstrip()
 start=text.index("{% macro silver_logging_v1_rules() %}");end=text.index("{% endmacro %}",start)+len("{% endmacro %}")
 # The classifier and frozen raw-label behavior stay outside the generated region.
 text=text[:start]+replacement+text[end:];macro_path.write_text(text)
 (root/"dbt/macros/silver_logging_v1_catalog.sql").write_text(macro("silver_logging_v1_service_catalog","rules",catalog))
 (root/"dbt/macros/silver_logging_v1_expected.sql").write_text(macro("silver_logging_v1_expected_contracts","expected",expected))
 result={"spec_revision":snap["revision"],"current_labels":len({c["label"] for c in snap["contracts"]}),
 "mapped_labels":len({k[0] for k in current}),"mapped_platform_contracts":len(current),
 "preserved_frozen_labels":sorted(frozen),"funnel_policy_rows":len(retained),"service_only_rows":len(catalog),"pending_labels":sorted({c["label"] for c in pending}),
 "retired_preparation_rows":retired,"entry_additions":sorted(ENTRY_ADDITIONS),"main_visit_inferred":False,"new_core_inferred":False}
 (root/"contracts/mapping_review.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
 return result
if __name__=="__main__":
 p=argparse.ArgumentParser();p.add_argument("--root",type=pathlib.Path,default=ROOT);a=p.parse_args()
 print(json.dumps(generate(a.root),ensure_ascii=False,indent=2))

