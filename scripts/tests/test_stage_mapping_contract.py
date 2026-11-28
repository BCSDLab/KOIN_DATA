"""네트워크/실제 Airflow Variable 쓰기 없이 실행 계약과 Job 복구를 검증한다."""
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"airflow/dags"))
from dbt_ga4_mapping_contract import *
from dbt_ga4_late_policy import check_env, digest, make_plan, STAGE
import dbt_ga4_late_runtime as runtime
from test_stage_late_arrivals import env
import test_stage_late_arrivals as existing


def enabled_env():
    e=env()
    v=copy.deepcopy(DEFAULT_VARS)
    v["silver_logging_v1_enabled"]=True
    v["silver_logging_v1_scopes"]=[dict(platform="WEB",event_name="DA1",start_dt="2026-11-01",end_dt="2026-11-08",evidence="synthetic only")]
    e[ENV_KEY]=json.dumps(dict(revision="test-v1",evidence="test review",vars=v))
    return e


# Keep DAG helpers out of dbt plugin discovery after imports.
sys.path[:] = [p for p in sys.path if p != str(Path(__file__).resolve().parents[2]/"airflow/dags")]

class MappingTests(unittest.TestCase):
    def test_default_off_and_production_unchanged(self):
        self.assertEqual(mapping_vars(env()),DEFAULT_VARS)
        self.assertEqual(mapping_vars({"DBT_TARGET":"prod"}),{})
        with self.assertRaises(ValueError):mapping_contract(dict(enabled_env(),DBT_TARGET="prod"))
        with self.assertRaises(ValueError):mapping_contract(dict(enabled_env(),KOIN_DATA_SILVER_V2_ONLY="false"))

    def test_invalid_contracts_fail_closed(self):
        original=json.loads(enabled_env()[ENV_KEY])
        invalid=[{},dict(original,revision=""),dict(original,extra=True)]
        for changes in [{"silver_logging_v1_enabled":"true"},{"gold_validation_enabled":True},
                        {"silver_logging_validation_enabled":True},{"start_date":"20261101"},
                        {"silver_logging_v1_scopes":[]},
                        {"silver_logging_v1_scopes":[dict(original["vars"]["silver_logging_v1_scopes"][0],start_dt="2026-02-30")]},
                        {"silver_logging_v1_scopes":[dict(original["vars"]["silver_logging_v1_scopes"][0],evidence="")]}]:
            invalid.append(dict(original,vars=dict(original["vars"],**changes)))
        for item in invalid:
            with self.subTest(item=item),self.assertRaises(ValueError):
                mapping_contract(dict(env(),**{ENV_KEY:json.dumps(item)}))

    def test_canonical_order_and_duplicates_do_not_replay(self):
        e=enabled_env();a=mapping_contract(e)
        c=json.loads(e[ENV_KEY]);c["vars"]["silver_logging_v1_scopes"]*=2
        self.assertEqual(a,mapping_contract(dict(e,**{ENV_KEY:json.dumps(c,sort_keys=True)})))

    def test_scope_revision_and_flag_change_replays_processed_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            project=Path(tmp)
            old=mapping_contract(enabled_env());sig=runtime.execution_signature(project,old)
            tables={d:dict(rows=1,created=1,modified=1) for d in ["20261105","20261106"]}
            initial=make_plan("20261106","20261107",tables,{},sig)
            state={"versions":{"20261106":initial["ready"][0]["version"]}}
            self.assertEqual(make_plan("20261106","20261107",tables,state,sig)["unchanged"],["20261106"])
            for change in ["scope","revision","off"]:
                new=copy.deepcopy(old)
                if change=="scope":new["vars"]["silver_logging_v1_scopes"][0]["end_dt"]="2026-11-09"
                if change=="revision":new["revision"]="test-v2"
                if change=="off":new=mapping_contract(env())
                self.assertTrue(make_plan("20261106","20261107",tables,state,runtime.execution_signature(project,new))["ready"])

    def test_parse_snapshot_rejects_changed_scope(self):
        expected=mapping_fingerprint(mapping_contract(enabled_env()))
        validate_mapping_snapshot(expected,enabled_env())
        with self.assertRaises(ValueError):validate_mapping_snapshot(expected,env())

    def test_pending_contract_must_match_even_with_same_code(self):
        pending=dict(signature="s",mapping_fingerprint="old")
        with self.assertRaises(ValueError):pending_compatible(pending,"s","new")
        self.assertFalse(pending_compatible(pending,"s","new",plan_only=True))
        self.assertTrue(pending_compatible(pending,"s","old"))

    def test_runtime_changed_contract_blocks_before_query_or_save(self):
        state=dict(start_date="20261106",enabled=True,contract=digest(dict(output=STAGE,sources=check_env(env()))),
                   pending=dict(job_id="previous-job",signature="same-code",mapping_fingerprint="old"))
        modules,calls=existing.RuntimeTests().modules([],state)
        with patch.dict(sys.modules,modules),patch.dict(os.environ,enabled_env(),clear=True), \
             patch.object(runtime,"execution_signature",return_value="same-code"), \
             tempfile.TemporaryDirectory() as tmp,patch.object(runtime,"Path",lambda _:Path(tmp)):
            with self.assertRaisesRegex(ValueError,"reconcile first"):
                runtime.run_late_arrivals(dag_run=types.SimpleNamespace(conf={}))
        self.assertEqual(calls,dict(queries=0,saves=0,get_job=0))

    def test_recovery_reuses_job_id_and_preserves_pending_on_failure(self):
        # A lost response must not create a second Job. A failed result leaves the journal intact.
        for failed in [False,True]:
            with self.subTest(failed=failed),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);journal=root/"execution.sql";journal.write_text("SELECT 1")
                c=mapping_contract(env());fingerprint=mapping_fingerprint(c)
                state=dict(start_date="20261106",enabled=True,versions={},
                           contract=digest(dict(output=STAGE,sources=check_env(env()))),
                           pending=dict(job_id="original-job",date="20261106",version="stale-source",signature="s",
                                        mapping_fingerprint=fingerprint,sql_path=str(journal),sql_hash=hashlib.sha256(b"SELECT 1").hexdigest(),verify_only=False))
                original=copy.deepcopy(state);saved=[];job_ids=[];submissions=[]
                class Variable:
                    @staticmethod
                    def get(*a,**k):return copy.deepcopy(state)
                    @staticmethod
                    def set(key,value,**k):saved.append(copy.deepcopy(value))
                def result(**kw):
                    if failed:raise TimeoutError("response lost")
                    return []
                job=types.SimpleNamespace(job_id="original-job",error_result=None,result=result)
                class Client:
                    def __init__(self,**k):pass
                    def get_job(self,job_id,**kw):job_ids.append(job_id);return job
                    def query(self,sql,**kw):submissions.append(sql);return types.SimpleNamespace(result=lambda:[])
                modules={"airflow.sdk":types.SimpleNamespace(Variable=Variable),
                         "google.cloud":types.SimpleNamespace(bigquery=types.SimpleNamespace(Client=Client,QueryJobConfig=lambda **kw:kw)),
                         "google.api_core.exceptions":types.SimpleNamespace(NotFound=type("NotFound",(Exception,),{}),Conflict=type("Conflict",(Exception,),{}))}
                real=Path
                def mapped(value):
                    if str(value).startswith("/opt/airflow/"):return root
                    return real(value)
                with patch.dict(sys.modules,modules),patch.dict(os.environ,env(),clear=True), \
                     patch.object(runtime,"execution_signature",return_value="s"),patch.object(runtime,"Path",mapped):
                    if failed:
                        with self.assertRaises(TimeoutError):runtime.run_late_arrivals(dag_run=types.SimpleNamespace(conf={}))
                        self.assertEqual(saved,[])
                    else:
                        runtime.run_late_arrivals(dag_run=types.SimpleNamespace(conf={}))
                        self.assertNotIn("pending",saved[0])
                        self.assertEqual(saved[0]["versions"],{}) # source changed: never mark current version
                self.assertEqual(job_ids,["original-job"])
                self.assertTrue(all("__TABLES__" in sql for sql in submissions))
                self.assertEqual(state,original)


if __name__=="__main__":unittest.main()
