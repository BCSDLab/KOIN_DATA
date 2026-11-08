"""Stage 세 쓰기 경로가 공유하는 명시적 dbt 매핑 계약. 외부 I/O 없음."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re

from dbt_ga4_silver_selection import validate_stage_silver_environment, v2_only_enabled

ENV_KEY = "KOIN_DATA_STAGE_MAPPING_CONTRACT"
DEFAULT_VARS = {
    "silver_logging_v1_enabled": False,
    "silver_logging_validation_enabled": False,
    "silver_logging_v1_scopes": [],
    "silver_logging_v1_legacy_labels": [],
    "gold_validation_enabled": False,
}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _records(records, legacy=False):
    if not isinstance(records, list):
        raise ValueError("매핑 범위는 JSON 배열이어야 합니다.")
    keys = {"platform", "event_name", "start_dt", "end_dt", "evidence"}
    if legacy:
        keys |= {"event_label", "event_category", "source_url"}
    result = []
    for item in records:
        if not isinstance(item, dict) or set(item) != keys:
            raise ValueError("매핑 범위 필드가 계약과 다릅니다.")
        if any(not isinstance(v, str) or not v.strip() for v in item.values()):
            raise ValueError("매핑 범위 값과 승인 근거가 필요합니다.")
        if item["platform"] not in {"WEB", "ANDROID", "IOS"} or item["event_name"] not in {"DA1", "DA2"}:
            raise ValueError("지원하지 않는 플랫폼/event_name입니다.")
        for key in ("start_dt", "end_dt"):
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", item[key]):
                raise ValueError("범위 날짜는 YYYY-MM-DD여야 합니다.")
            dt.date.fromisoformat(item[key])
        if item["start_dt"] > item["end_dt"]:
            raise ValueError("매핑 날짜 범위가 역전됐습니다.")
        if legacy and (not item["source_url"].startswith("https://") or any(
            not re.fullmatch(r"[A-Za-z0-9_]+", item[k]) for k in ("event_label", "event_category")
        )):
            raise ValueError("예외는 정확한 라벨/category와 원문 근거가 필요합니다.")
        result.append(dict(item))
    # SQL EXISTS 범위는 순서와 중복에 무관하다. 형식 변경만으로 재처리하지 않는다.
    return [json.loads(s) for s in sorted({canonical(item) for item in result})]


def mapping_contract(environ=None):
    env = os.environ if environ is None else environ
    raw = env.get(ENV_KEY)
    if not v2_only_enabled(env):
        if raw is not None:
            raise ValueError("매핑 계약은 Stage V2에서만 지정할 수 있습니다.")
        return {"revision": "default", "evidence": "", "vars": {}}
    validate_stage_silver_environment(env, require_v2=True)
    if raw is None:
        return {"revision": "disabled", "evidence": "", "vars": json.loads(canonical(DEFAULT_VARS))}
    try:
        contract = json.loads(raw)
    except (ValueError, TypeError):
        raise ValueError("Stage 매핑 계약 JSON이 올바르지 않습니다.") from None
    if not isinstance(contract, dict) or set(contract) != {"revision", "evidence", "vars"}:
        raise ValueError("매핑 계약에는 revision/evidence/vars만 지정합니다.")
    for key in ("revision", "evidence"):
        if not isinstance(contract[key], str) or not contract[key].strip():
            raise ValueError("매핑 계약 버전과 승인 근거가 필요합니다.")
    variables = contract["vars"]
    if not isinstance(variables, dict) or set(variables) != set(DEFAULT_VARS):
        raise ValueError("매핑 dbt vars 전체를 명시해야 합니다. 날짜/출력 override는 허용하지 않습니다.")
    enabled = variables["silver_logging_v1_enabled"]
    if type(enabled) is not bool:
        raise ValueError("매핑 활성화는 JSON boolean이어야 합니다.")
    for key in ("silver_logging_validation_enabled", "gold_validation_enabled"):
        if variables[key] is not False:
            raise ValueError("예약 쓰기 경로에서 합성 Silver/Gold 검사를 활성화할 수 없습니다.")
    variables = dict(variables)
    variables["silver_logging_v1_scopes"] = _records(variables["silver_logging_v1_scopes"])
    variables["silver_logging_v1_legacy_labels"] = _records(variables["silver_logging_v1_legacy_labels"], True)
    if enabled != bool(variables["silver_logging_v1_scopes"]):
        raise ValueError("활성 매핑에는 승인 범위가 필요하며 비활성 계약의 범위는 비워야 합니다.")
    if not enabled and variables["silver_logging_v1_legacy_labels"]:
        raise ValueError("비활성 계약의 예외 목록은 비워야 합니다.")
    return {"revision": contract["revision"], "evidence": contract["evidence"], "vars": variables}


def mapping_vars(environ=None):
    return mapping_contract(environ)["vars"]


def mapping_fingerprint(contract):
    return hashlib.sha256(canonical(contract).encode()).hexdigest()


def validate_mapping_snapshot(expected=None, environ=None):
    current = mapping_contract(environ)
    if expected is not None and mapping_fingerprint(current) != expected:
        raise ValueError("DAG 파싱 이후 매핑 계약이 변경됐습니다. 쓰기 작업 배출·재파싱이 필요합니다.")
    return current


def pending_compatible(pending, signature, fingerprint, *, plan_only=False):
    compatible = not pending or (pending.get("signature") == signature
                                and pending.get("mapping_fingerprint") == fingerprint)
    if not compatible and not plan_only:
        raise ValueError("Pending job belongs to different code or mapping contract; reconcile first")
    return compatible
