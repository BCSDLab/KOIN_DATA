"""Stage-only GA4 delayed export planning; no cloud I/O."""
from __future__ import annotations
import datetime as dt
import hashlib
import json
import re

STAGE="koin-stage-438512"
STATE_KEY="koin_stage_ga4_late_v1"

def query_budget(conf,env):
    value=conf.get('maximum_bytes_billed')
    if value is None:
        raw=env.get('KOIN_DATA_STAGE_MAX_BYTES_BILLED','1073741824')
        if not isinstance(raw,str) or not re.fullmatch(r'[0-9]+',raw):
            raise ValueError('Positive Stage query byte limit required')
        value=int(raw)
    if type(value) is not int or value<=0:
        raise ValueError('Positive Stage query byte limit required')
    return value

def parse_day(value):
    if not isinstance(value,str) or not re.fullmatch(r"\d{8}",value):
        raise ValueError("YYYYMMDD required")
    return dt.datetime.strptime(value,"%Y%m%d").date()

def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(",",":")).encode()).hexdigest()

def check_env(env):
    if env.get("DBT_TARGET")!="dev" or env.get("KOIN_DATA_GCP_PROJECT")!=STAGE:
        raise ValueError("Stage dev only")
    if env.get("KOIN_DATA_SILVER_V2_ONLY","").lower()!="true":
        raise ValueError("Stage V2 only")
    contract=json.loads(env.get("KOIN_DATA_SILVER_SOURCE_CONTRACT","{}"))
    if not contract.get("evidence"):
        raise ValueError("Approved source contract required")
    out={}
    for key in ("KOIN_DATA_GA4_PROJECT","KOIN_DATA_GA4_DATASET","KOIN_DATA_APP_DB_PROJECT","KOIN_DATA_APP_DB_DATASET"):
        v=env.get(key,"")
        if not re.fullmatch(r"[A-Za-z0-9_-]+",v) or contract.get(key)!=v:
            raise ValueError("Source contract mismatch: "+key)
        out[key]=v
    return out

def make_plan(start,today,tables,state,signature,limit=4):
    first,last=parse_day(start),parse_day(today)-dt.timedelta(days=1)
    if first>last or not 1<=limit<=31:
        raise ValueError("Invalid date range/limit")
    ready,pending,unchanged=[],[],[]
    for offset in range((last-first).days+1):
        d=first+dt.timedelta(days=offset)
        key=d.strftime("%Y%m%d")
        prev=(d-dt.timedelta(days=1)).strftime("%Y%m%d")
        absent=[x for x in (prev,key) if x not in tables
                or type(tables[x].get('rows')) is not int or tables[x]['rows']<=0]
        if absent:
            pending.append({"date":key,"missing_daily":absent})
            continue
        version=digest({"sources":{x:tables[x] for x in (prev,key)},"signature":signature})
        if state.get("versions",{}).get(key)==version:
            unchanged.append(key)
        else:
            ready.append({"date":key,"version":version})
    return {"ready":ready[:limit],"backlog":ready[limit:],"pending":pending,"unchanged":unchanged}

def check_select(sql,contract,*,mapping_enabled=False):
    sql=sql.strip().rstrip(";")
    if not sql.lower().startswith(("with ","select ")) or ";" in sql:
        raise ValueError("Single compiled SELECT required")
    refs=re.findall(r"`([^`]+)`\.`([^`]+)`\.`([^`]+)`",sql)
    refs+=re.findall(r"`([A-Za-z0-9_-]+)\.([A-Za-z0-9_]+)\.([A-Za-z0-9_*]+)`",sql)
    allowed={(STAGE,"silver","silver__users"),
        (contract["KOIN_DATA_GA4_PROJECT"],contract["KOIN_DATA_GA4_DATASET"],"events_*"),
        (contract["KOIN_DATA_APP_DB_PROJECT"],contract["KOIN_DATA_APP_DB_DATASET"],"koin_users")}
    if not refs or any(tuple(x) not in allowed for x in refs):
        raise ValueError("Unexpected compiled relation")
    if re.search(r"\b(insert|update|delete|merge|drop|create|alter|call|execute)\s+(into|from|table|schema|immediate)\b",sql,re.I):
        raise ValueError("Compiled write rejected")
    if "logging_v1_contracts" in sql and mapping_enabled is not True:
        raise ValueError("New logging must remain disabled")
    return sql

def equal(a,b):
    # Compare the full multiset: EXCEPT DISTINCT on raw rows loses multiplicity.
    def counts(table):
        return f"SELECT TO_JSON_STRING(t) AS row_payload,COUNT(*) AS copies FROM {table} t GROUP BY 1"
    return (f"NOT EXISTS(SELECT * FROM ({counts(a)}) EXCEPT DISTINCT SELECT * FROM ({counts(b)})) "
            f"AND NOT EXISTS(SELECT * FROM ({counts(b)}) EXCEPT DISTINCT SELECT * FROM ({counts(a)}))")

def build_script(user,event,day,user_cols,event_cols,verify_only=False):
    d=str(parse_day(day))
    U="`koin-stage-438512.silver.silver__users`"
    E="`koin-stage-438512.silver.silver_events_v2`"
    for cols in (user_cols,event_cols):
        if not cols or any(not re.fullmatch(r"[a-z][a-z0-9_]*",x) for x in cols):
            raise ValueError("Invalid columns")
    user=user.replace("`koin-stage-438512`.`silver`.`silver__users`","old_users")
    q=[f"CREATE TEMP TABLE old_users AS SELECT * FROM {U};",
       f"CREATE TEMP TABLE old_events AS SELECT * FROM {E} WHERE event_dt=DATE '{d}';",
       f"CREATE TEMP TABLE event_candidate AS ({event});",
       "ASSERT (SELECT COUNT(*)>0 FROM event_candidate) AS 'Empty overwrite requires manual review';",
       "ASSERT NOT EXISTS(SELECT event_id FROM event_candidate GROUP BY 1 HAVING event_id IS NULL OR COUNT(*)!=1) AS 'Event key';",
       f"ASSERT NOT EXISTS(SELECT 1 FROM event_candidate WHERE event_dt IS DISTINCT FROM DATE '{d}' OR event_ts IS NULL OR event_at IS NULL OR service_name IS NULL OR event_dt!=DATE(TIMESTAMP_MICROS(event_ts),'Asia/Seoul') OR event_at!=DATETIME(TIMESTAMP_MICROS(event_ts),'Asia/Seoul')) AS 'Event fields';"]
    if verify_only:
        q += [f"ASSERT ({equal('old_events','event_candidate')}) AS 'Bootstrap exact existing Event';",
              "CREATE TEMP TABLE user_candidate AS SELECT * FROM old_users;"]
    else:
        q += [f"CREATE TEMP TABLE user_candidate AS ({user});"]
    q += [
       "ASSERT NOT EXISTS(SELECT user_pseudo_id FROM user_candidate GROUP BY 1 HAVING user_pseudo_id IS NULL OR COUNT(*)!=1) AS 'User key';",
       "ASSERT NOT EXISTS(SELECT 1 FROM user_candidate WHERE first_seen_at IS NULL OR last_seen_at IS NULL OR first_seen_at>last_seen_at OR signup_completed_at>CURRENT_TIMESTAMP()) AS 'User fields';",
       "ASSERT NOT EXISTS(SELECT 1 FROM old_users b LEFT JOIN user_candidate c USING(user_pseudo_id) WHERE c.user_pseudo_id IS NULL OR c.first_seen_at>b.first_seen_at OR c.last_seen_at<b.last_seen_at OR c.source_event_count<b.source_event_count) AS 'User history regression';",
       "ASSERT NOT EXISTS(SELECT 1 FROM event_candidate e LEFT JOIN user_candidate u USING(user_pseudo_id) WHERE e.user_pseudo_id IS NOT NULL AND (u.user_pseudo_id IS NULL OR u.first_seen_at IS NULL OR DATE(u.first_seen_at)>e.event_dt)) AS 'User history reconciliation required';",
       f"ASSERT NOT EXISTS(SELECT 1 FROM user_candidate u LEFT JOIN event_candidate e ON u.user_pseudo_id=e.user_pseudo_id WHERE DATE(u.first_seen_at)=DATE '{d}' AND e.event_id IS NULL) AS 'User D0';"]
    if not verify_only:
        cols=lambda xs: ",".join("`"+x+"`" for x in xs)
        vals=lambda xs: ",".join("s.`"+x+"`" for x in xs)
        updates=",".join("`"+x+"`=s.`"+x+"`" for x in user_cols)
        q += ["BEGIN TRANSACTION;",
           f"CREATE TEMP TABLE current_events AS SELECT * FROM {E} WHERE event_dt=DATE '{d}';",
           f"ASSERT ({equal('current_events','old_events')}) AS 'Concurrent Event write';",
           f"ASSERT ({equal(U,'old_users')}) AS 'Concurrent User write';",
           f"MERGE {U} d USING user_candidate s ON d.user_pseudo_id=s.user_pseudo_id WHEN MATCHED THEN UPDATE SET {updates} WHEN NOT MATCHED THEN INSERT ({cols(user_cols)}) VALUES ({vals(user_cols)});",
           f"MERGE {E} d USING event_candidate s ON FALSE WHEN NOT MATCHED BY SOURCE AND d.event_dt=DATE '{d}' THEN DELETE WHEN NOT MATCHED THEN INSERT ({cols(event_cols)}) VALUES ({vals(event_cols)});",
           f"CREATE TEMP TABLE actual_events AS SELECT * FROM {E} WHERE event_dt=DATE '{d}';",
           f"ASSERT ({equal('actual_events','event_candidate')}) AS 'Event content';",
           f"ASSERT (SELECT COUNT(*) FROM actual_events)=(SELECT COUNT(*) FROM event_candidate) AS 'Event count';",
           f"ASSERT ({equal(U,'user_candidate')}) AS 'User content';","COMMIT TRANSACTION;"]
    q += ["SELECT COUNT(*) events,COUNT(DISTINCT event_id) unique_keys FROM event_candidate;"]
    return "\n".join(q)
