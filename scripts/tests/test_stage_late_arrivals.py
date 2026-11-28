"""No cloud writes. Delayed-source planning and Stage SQL guard regressions."""
import copy
import json
import os
from pathlib import Path
import runpy
import sys
import types
import unittest
from unittest.mock import patch

DAGS=Path(os.environ.get("KOIN_DATA_TEST_DAGS_DIR",str(Path(__file__).resolve().parents[2]/"airflow"/"dags")))
sys.path.insert(0,str(DAGS))
from dbt_ga4_late_policy import *
import dbt_ga4_late_runtime as runtime

def env():
    e={"KOIN_DATA_SILVER_BOOTSTRAP_COMPLETE":"true","DBT_TARGET":"dev","KOIN_DATA_GCP_PROJECT":STAGE,"KOIN_DATA_SILVER_V2_ONLY":"true"}
    e.update(KOIN_DATA_GA4_PROJECT="kap-chat",KOIN_DATA_GA4_DATASET="analytics_432041405",
             KOIN_DATA_APP_DB_PROJECT="kap-chat",KOIN_DATA_APP_DB_DATASET="analytics_432041405")
    e["KOIN_DATA_SILVER_SOURCE_CONTRACT"]=json.dumps(dict(
        {k:v for k,v in e.items() if k.startswith(("KOIN_DATA_GA4","KOIN_DATA_APP_DB"))},evidence="test"))
    return e

# Keep DAG helpers out of dbt plugin discovery after imports.
sys.path[:] = [p for p in sys.path if p != str(Path(__file__).resolve().parents[2]/"airflow/dags")]

class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.tables={f"2026110{n}":{"rows":n*100,"modified":n,"created":n} for n in range(1,8)}
    def test_missing_source_waits(self):
        self.tables.pop("20261106")
        p=make_plan("20261106","20261107",self.tables,{},"v")
        self.assertFalse(p["ready"])
        self.assertEqual(p["pending"][0]["missing_daily"],["20261106"])
    def test_missing_previous_source_waits(self):
        self.tables.pop("20261105")
        self.assertFalse(make_plan("20261106","20261107",self.tables,{},"v")["ready"])
    def test_today_is_not_processed(self):
        self.assertEqual([x["date"] for x in make_plan("20261106","20261107",self.tables,{},"v")["ready"]],["20261106"])
    def test_successful_version_skips(self):
        p=make_plan("20261106","20261107",self.tables,{},"v")
        state={"versions":{"20261106":p["ready"][0]["version"]}}
        self.assertEqual(make_plan("20261106","20261107",self.tables,state,"v")["unchanged"],["20261106"])
    def test_old_changed_day_and_next_day_replay(self):
        p=make_plan("20261102","20261108",self.tables,{},"v",31)
        state={"versions":{x["date"]:x["version"] for x in p["ready"]}}
        self.tables["20261103"]["modified"]=999
        changed=make_plan("20261102","20261108",self.tables,state,"v",31)
        self.assertEqual([x["date"] for x in changed["ready"]],["20261103","20261104"])
    def test_equal_counts_modified_content_replays(self):
        p=make_plan("20261106","20261107",self.tables,{},"v")
        state={"versions":{"20261106":p["ready"][0]["version"]}}
        self.tables["20261106"]["modified"]+=1
        self.assertEqual(len(make_plan("20261106","20261107",self.tables,state,"v")["ready"]),1)
    def test_backlog_is_bounded_not_dropped(self):
        p=make_plan("20261102","20261108",self.tables,{},"v",2)
        self.assertEqual((len(p["ready"]),len(p["backlog"])),(2,4))
    def test_intraday_is_not_daily(self):
        self.assertTrue(make_plan("20261106","20261107",{"intraday_20261106":{}} ,{},"v")["pending"])
    def test_bad_date_and_limit(self):
        for start,limit in [("20260230",1),("20261102",0),("20261102",32)]:
            with self.assertRaises(ValueError):
                make_plan(start,"20261108",self.tables,{},"v",limit)
    def test_new_code_replays(self):
        p=make_plan("20261106","20261107",self.tables,{},"v")
        state={"versions":{"20261106":p["ready"][0]["version"]}}
        self.assertTrue(make_plan("20261106","20261107",self.tables,state,"new")["ready"])
    def test_prod_and_wrong_source_rejected(self):
        check_env(env())
        for key,value in [("DBT_TARGET","prod"),("KOIN_DATA_GCP_PROJECT","kap-chat"),
                          ("KOIN_DATA_SILVER_V2_ONLY","false"),("KOIN_DATA_GA4_PROJECT","other")]:
            e=env();e[key]=value
            with self.assertRaises(ValueError):check_env(e)
    def test_compiled_scope(self):
        c=check_env(env())
        check_select("with e as (select * from `kap-chat`.`analytics_432041405`.`events_*`) select * from e",c)
        for sql in ["select * from `kap-chat`.`gold`.`table`",
                    "with e as (select * from `kap-chat`.`analytics_432041405`.`events_*`) select * from e join `kap-chat.gold.mart` on true",
                    "select * from `other`.`silver`.`x`",
                    "select * from `kap-chat`.`analytics_432041405`.`events_*`; delete from x"]:
            with self.assertRaises(ValueError):check_select(sql,c)
    def test_new_mapping_sql_requires_explicit_contract_and_preserves_relation_guard(self):
        c=check_env(env())
        sql="with logging_v1_contracts as (select * from `kap-chat`.`analytics_432041405`.`events_*`) select * from logging_v1_contracts"
        for flag in [False,"true",1,None]:
            with self.subTest(flag=flag),self.assertRaises(ValueError):
                check_select(sql,c,mapping_enabled=flag)
        self.assertEqual(check_select(sql,c,mapping_enabled=True),sql)
        with self.assertRaises(ValueError):
            check_select(sql.replace("analytics_432041405","gold"),c,mapping_enabled=True)

    def test_empty_guard_and_only_stage_writes(self):
        q=build_script("select * from `koin-stage-438512`.`silver`.`silver__users`",
                       "select 1","20261106",["user_pseudo_id"],["event_id","event_dt"])
        self.assertIn("Empty overwrite requires manual review",q)
        self.assertIn("BEGIN TRANSACTION",q)
        self.assertEqual(q.count("MERGE "),2)
        self.assertNotIn("MERGE `kap-chat",q)
        self.assertIn("FROM old_users",q)
        self.assertIn("d.event_dt=DATE '2026-11-06'",q)
    def test_verify_bootstrap_contains_no_publication(self):
        q=build_script("select 1","select 1","20261106",["user_pseudo_id"],["event_id"],True)
        self.assertNotIn("MERGE ",q)
        self.assertNotIn("DELETE",q)
        self.assertIn("Bootstrap exact existing Event",q)
    def test_prod_dag_does_not_import_airflow(self):
        with patch.dict(os.environ,{"DBT_TARGET":"prod","KOIN_DATA_GCP_PROJECT":"kap-chat"},clear=True):
            result=runpy.run_path(str(DAGS/"dbt_ga4_stage_late_arrivals.py"))
        self.assertNotIn("dag",result)
    def test_stage_dag_config_and_whole_run_pool(self):
        recorded={}
        class Dag:
            def __init__(self,**kw):recorded["dag"]=kw
            def __enter__(self):return self
            def __exit__(self,*a):pass
        class Operator:
            def __init__(self,**kw):recorded["task"]=kw
        modules={"airflow":types.ModuleType("airflow"),
                 "airflow.sdk":types.SimpleNamespace(DAG=Dag),
                 "airflow.providers.standard.operators.python":types.SimpleNamespace(PythonOperator=Operator),
                 "pendulum":types.SimpleNamespace(datetime=lambda *a,**kw:None)}
        with patch.dict(sys.modules,modules),patch.dict(os.environ,env(),clear=True):
            runpy.run_path(str(DAGS/"dbt_ga4_stage_late_arrivals.py"))
        self.assertTrue(recorded["dag"]["is_paused_upon_creation"])
        self.assertEqual(recorded["task"]["pool"],"koin_stage_silver_writes")
        self.assertEqual(recorded["dag"]["max_active_runs"],1)


class RuntimeTests(unittest.TestCase):
    def modules(self,rows,state=None):
        calls={"queries":0,"saves":0,"get_job":0}
        saved=copy.deepcopy(state or {})
        class Variable:
            @staticmethod
            def get(*a,**k):return copy.deepcopy(saved)
            @staticmethod
            def set(*a,**k):calls["saves"]+=1
        class Client:
            def __init__(self,*a,**k):pass
            def query(self,*a,**k):
                calls["queries"]+=1
                return types.SimpleNamespace(result=lambda:rows)
            def get_job(self,*a,**k):
                calls["get_job"]+=1
                raise AssertionError("Dry-run must not recover/submit a Job")
        bq=types.SimpleNamespace(Client=Client,QueryJobConfig=lambda **k:k,ArrayQueryParameter=lambda *a:a)
        api=types.SimpleNamespace(NotFound=type("NotFound",(Exception,),{}),Conflict=type("Conflict",(Exception,),{}))
        modules={"airflow.sdk":types.SimpleNamespace(Variable=Variable),
                 "google.cloud":types.SimpleNamespace(bigquery=bq),
                 "google.api_core.exceptions":api}
        return modules,calls
    def test_source_sensor_waits_for_missing_or_empty(self):
        rows=[types.SimpleNamespace(table_id="events_20261105",row_count=1)]
        modules,calls=self.modules(rows)
        with patch.dict(sys.modules,modules),patch.dict(os.environ,env(),clear=True):
            self.assertFalse(runtime.stage_sources_ready("20261106","20261106"))
            rows.append(types.SimpleNamespace(table_id="events_20261106",row_count=0))
            self.assertFalse(runtime.stage_sources_ready("20261106","20261106"))
            rows[-1].row_count=5
            self.assertTrue(runtime.stage_sources_ready("20261106","20261106"))
        self.assertEqual(calls["saves"],0)
    def test_sensor_rejects_prod_before_client(self):
        modules,calls=self.modules([])
        with patch.dict(sys.modules,modules),patch.dict(os.environ,dict(env(),DBT_TARGET="prod"),clear=True):
            with self.assertRaises(ValueError):runtime.stage_sources_ready("20261106","20261106")
        self.assertEqual(calls["queries"],0)
    def test_plan_only_never_resumes_pending_or_saves(self):
        import tempfile
        rows=[types.SimpleNamespace(table_id="events_"+d,row_count=1,creation_time=1,last_modified_time=1)
              for d in ("20261105","20261106","20261107")]
        contract=check_env(env())
        state={"start_date":"20261106","enabled":True,"contract":digest({"output":STAGE,"sources":contract}),
               "pending":{"job_id":"old-job","signature":"different-old-code"}}
        modules,calls=self.modules(rows,state)
        real_path=Path
        with tempfile.TemporaryDirectory() as tmp:
            def mapped(value):
                value=str(value)
                if value=="/opt/airflow/dbt" or value.startswith("/opt/airflow/dbt/") or value.startswith("/opt/airflow/logs/"):
                    return real_path(tmp)/value.removeprefix("/opt/airflow/")
                return real_path(value)
            self.assertEqual(mapped("/opt/airflow/dags/dbt_ga4_late_runtime.py"),real_path("/opt/airflow/dags/dbt_ga4_late_runtime.py"))
            with patch.dict(sys.modules,modules),patch.dict(os.environ,env(),clear=True),patch.object(runtime,"Path",mapped),patch.object(runtime,"ZoneInfo",lambda _:dt.timezone(dt.timedelta(hours=9))):
                result=runtime.run_late_arrivals(dag_run=types.SimpleNamespace(conf={"plan_only":True}))
        self.assertEqual(result["pending_job"],"old-job")
        self.assertEqual((calls["saves"],calls["get_job"]),(0,0))

if __name__=="__main__":unittest.main()
