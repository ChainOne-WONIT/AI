"""fnlttXbrl 원본파일에서 과거 재무 버전의 재무계정 5개를 추출·검증한다.

- 계정: financial_audit.ACCOUNT_RULES의 표준계정 ID(prefix_local)와 같은 XBRL 개념만 사용한다.
  계정명 기반 대체, 합산, 다른 기간·범위 값 대체를 하지 않는다.
- context: 당기(보고 기간 종료일) instant(BS) 또는 12개월 duration(IS·CF), 차원은
  ConsolidatedAndSeparateFinancialStatementsAxis 하나만 허용(OFS=SeparateMember,
  CFS=ConsolidatedMember). 차원 없는 값·기타 차원 값은 사용하지 않는다.
- 복원 실패 시 기존 최신본으로 대체하지 않으며 통합 CSV를 변경하지 않는다.
"""

from __future__ import annotations

import calendar
import io
import json
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pandas as pd

from chainone.collection.financial_audit import ACCOUNT_RULES

XBRLI = "http://www.xbrl.org/2003/instance"
XBRLDI = "http://xbrl.org/2006/xbrldi"
SCOPE_AXIS = "ConsolidatedAndSeparateFinancialStatementsAxis"
SCOPE_MEMBERS = {"OFS": "SeparateMember", "CFS": "ConsolidatedMember"}
INSTANT_STATEMENTS = {"BS"}
NULL = "__DART_NULL__"

ACCOUNT_STATUSES = (
    "RESTORED",          # 단일 값(또는 동일 값 중복) 추출
    "NOT_FOUND",         # 해당 개념·context 값 없음
    "NIL",               # xsi:nil
    "CONFLICT",          # 동일 개념·context에 서로 다른 값
    "CURRENCY_REVIEW",   # KRW 외 단위
    "INVALID_AMOUNT",    # 숫자 해석 불가
)

RESTORED_COLUMNS = [
    "rcept_no", "corp_code", "bsns_year", "fs_div", "period_ym", "rcept_dt", "report_nm",
    "account", "concept", "account_status", "amount", "context_id", "unit",
    "decimals", "precision", "fact_count",
    "instance_entity", "entity_matches", "current_year_matches",
    "held_rcept_no", "held_amount", "held_raw_amount", "amount_vs_held",
    "as_of_dates", "as_of_violations",
]


class XbrlParseError(ValueError):
    """인스턴스 문서 해석 불가."""


def concept_names(account: str) -> set[tuple[str, str]]:
    """'ifrs-full_Revenue' → ('ifrs', 'Revenue'). prefix는 네임스페이스 계열 판정용."""

    names = set()

    for account_id in ACCOUNT_RULES[account]["ids"]:
        prefix, local = account_id.split("_", 1)
        names.add(("dart" if prefix == "dart" else "ifrs", local))

    return names


def namespace_family(uri: str) -> str | None:

    if "xbrl.ifrs.org" in uri:
        return "ifrs"

    if "dart.fss.or.kr" in uri and uri.rstrip("/").endswith("/dart"):
        return "dart"

    return None


def read_instance(content: bytes) -> bytes:
    """zip에서 인스턴스(.xbrl) 1개를 읽는다. 압축 해제 파일을 디스크에 쓰지 않는다."""

    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        names = [name for name in archive.namelist() if name.lower().endswith(".xbrl")]

        if len(names) != 1:
            raise XbrlParseError(f"인스턴스 파일 수 {len(names)}")

        data = archive.read(names[0])

    head = data[:4096].upper()

    if b"<!DOCTYPE" in head or b"<!ENTITY" in data.upper():
        raise XbrlParseError("DOCTYPE/ENTITY 선언 허용 안 함")

    return data


def split_tag(tag: str) -> tuple[str, str]:
    return tuple(tag[1:].split("}", 1)) if tag.startswith("{") else ("", tag)


def qname_local(value: str) -> str:
    return value.split(":", 1)[-1].strip()


def parse_instance(data: bytes) -> dict:
    """context, unit, 숫자 fact를 추출한다."""

    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise XbrlParseError("XML 해석 오류") from exc

    contexts, units, facts, entities = {}, {}, [], set()

    for element in root:
        ns, local = split_tag(element.tag)

        if ns == XBRLI and local == "context":
            identifier = element.find(f"{{{XBRLI}}}entity/{{{XBRLI}}}identifier")
            if identifier is not None and identifier.text:
                entities.add(identifier.text.strip())

            period = element.find(f"{{{XBRLI}}}period")
            instant = period.findtext(f"{{{XBRLI}}}instant")
            dims = {
                qname_local(member.get("dimension", "")): qname_local(member.text or "")
                for member in element.iter(f"{{{XBRLDI}}}explicitMember")
            }
            typed = list(element.iter(f"{{{XBRLDI}}}typedMember"))
            contexts[element.get("id")] = {
                "instant": instant.strip() if instant else None,
                "start": (period.findtext(f"{{{XBRLI}}}startDate") or "").strip() or None,
                "end": (period.findtext(f"{{{XBRLI}}}endDate") or "").strip() or None,
                "dims": dims,
                "typed_dims": len(typed),
            }

        elif ns == XBRLI and local == "unit":
            measures = [qname_local(m.text or "") for m in element.iter(f"{{{XBRLI}}}measure")]
            units[element.get("id")] = "/".join(measures)

        elif element.get("contextRef") is not None:
            family = namespace_family(ns)
            if family is None:
                continue
            nil = element.get("{http://www.w3.org/2001/XMLSchema-instance}nil") == "true"
            facts.append({
                "family": family,
                "local": local,
                "context": element.get("contextRef"),
                "unit": element.get("unitRef"),
                "decimals": element.get("decimals"),
                "nil": nil,
                "text": (element.text or "").strip(),
            })

    return {"contexts": contexts, "units": units, "facts": facts, "entities": entities}


def period_end(period_ym: str) -> date:
    year, month = map(int, period_ym.split("."))
    return date(year, month, calendar.monthrange(year, month)[1])


def is_twelve_months(start: str | None, end: str | None) -> bool:

    try:
        start_d, end_d = date.fromisoformat(start), date.fromisoformat(end)
    except (TypeError, ValueError):
        return False

    day = min(end_d.day, calendar.monthrange(end_d.year - 1, end_d.month)[1])

    return start_d == date(end_d.year - 1, end_d.month, day) + timedelta(days=1)


def context_matches(ctx: dict, fs_div: str, end: date, instant: bool) -> bool:

    if ctx["typed_dims"] or ctx["dims"] != {SCOPE_AXIS: SCOPE_MEMBERS[fs_div]}:
        return False

    if instant:
        return ctx["instant"] == end.isoformat()

    return ctx["end"] == end.isoformat() and is_twelve_months(ctx["start"], ctx["end"])


def precision_of(decimals: str | None) -> str:

    if decimals is None:
        return "UNKNOWN"

    if decimals.upper() == "INF":
        return "EXACT"

    try:
        return "EXACT" if int(decimals) >= 0 else f"ROUNDED_1E{-int(decimals)}"
    except ValueError:
        return "UNKNOWN"


def extract_account(parsed: dict, account: str, fs_div: str, end: date) -> dict:

    rule = ACCOUNT_RULES[account]
    instant = bool(rule["statements"] & INSTANT_STATEMENTS)
    names = concept_names(account)

    facts = [
        fact for fact in parsed["facts"]
        if (fact["family"], fact["local"]) in names
        and fact["context"] in parsed["contexts"]
        and context_matches(parsed["contexts"][fact["context"]], fs_div, end, instant)
    ]

    base = {"account": account, "fact_count": len(facts), "amount": None,
            "concept": None, "context_id": None, "unit": None, "decimals": None,
            "precision": None}

    if not facts:
        return {**base, "account_status": "NOT_FOUND"}

    base.update({
        "concept": "|".join(sorted({f"{f['family']}:{f['local']}" for f in facts})),
        "context_id": "|".join(sorted({f["context"] for f in facts})),
        "unit": "|".join(sorted({parsed["units"].get(f["unit"], "") for f in facts})),
        "decimals": "|".join(sorted({str(f["decimals"]) for f in facts})),
    })

    if all(fact["nil"] for fact in facts):
        return {**base, "account_status": "NIL"}

    values = set()

    for fact in facts:
        if fact["nil"]:
            continue
        try:
            values.add(Decimal(fact["text"]))
        except InvalidOperation:
            return {**base, "account_status": "INVALID_AMOUNT"}

    if len(values) > 1:
        return {**base, "account_status": "CONFLICT"}

    if base["unit"] != "KRW":
        return {**base, "account_status": "CURRENCY_REVIEW"}

    amount = values.pop()

    if amount != amount.to_integral_value():
        return {**base, "account_status": "INVALID_AMOUNT"}

    precisions = {precision_of(f["decimals"]) for f in facts}

    return {**base, "account_status": "RESTORED", "amount": int(amount),
            "precision": "|".join(sorted(precisions))}


def held_raw_amount(root: Path, corp_code: str, bsns_year: str, fs_div: str,
                    account: str) -> tuple[str | None, int | None]:
    """같은 기업·연도·범위의 기존 원천 JSON(보유 버전)의 표준계정 당기 금액(검증용)."""

    path = root / "data/raw/financials" / corp_code / bsns_year / f"11011_{fs_div}.json"

    if not path.exists():
        return None, None

    response = json.loads(path.read_text(encoding="utf-8"))["response"]
    rule = ACCOUNT_RULES[account]
    amounts = set()
    rcept = None

    for row in response.get("list", []):
        rcept = row.get("rcept_no", rcept)
        if row.get("account_id") in rule["ids"] and row.get("sj_div") in rule["statements"]:
            text = str(row.get("thstrm_amount") or "").replace(",", "").strip()
            try:
                amounts.add(int(Decimal(text)))
            except (InvalidOperation, ValueError):
                continue

    return rcept, (amounts.pop() if len(amounts) == 1 else None)


def build_restoration(codes, targets: pd.DataFrame, root: Path, xbrl_dir: Path,
                      reprt_code: str) -> pd.DataFrame:
    """수집 성공 접수번호별 5개 계정 복원 결과와 교차·시점 검증."""

    reports = root / "reports" / "periodic_filings"
    filings = pd.read_csv(reports / "full_filings.csv", dtype=str, keep_default_na=False,
                          na_values=[NULL]).set_index("rcept_no")
    links = pd.read_csv(reports / "full_financial_links.csv", dtype=str,
                        keep_default_na=False, na_values=[NULL])
    financials = pd.read_csv(root / "data/interim/integrated_financials.csv", dtype=str,
                             keep_default_na=False, na_values=[NULL])
    financials = financials.set_index(["corp_code", "bsns_year"])

    held_rcepts = links.set_index(["corp_code", "bsns_year"])["rcept_no"]
    records = []

    for rcept_no in codes:
        filing = filings.loc[rcept_no]
        corp_code, period_ym = filing["corp_code"], filing["period_ym"]
        bsns_year = period_ym[:4]  # STEP 8-3: 보고 기간 연도 = bsns_year
        held = financials.loc[(corp_code, bsns_year)]
        fs_div = held["fs_div"]
        end = period_end(period_ym)

        uses = targets[targets["restore_rcept_no"] == rcept_no]
        as_of = sorted(set(uses["as_of_date"]))
        violations = [d for d in as_of if filing["rcept_dt"] > d]
        held_rcept = held_rcepts.loc[(corp_code, bsns_year)]

        content = (xbrl_dir / f"{rcept_no}_{reprt_code}.zip").read_bytes()
        parsed = parse_instance(read_instance(content))
        current_years = {ctx["end"][:4] for cid, ctx in parsed["contexts"].items()
                         if cid.startswith("CFY") and ctx["end"]}

        for account in ACCOUNT_RULES:
            result = extract_account(parsed, account, fs_div, end)
            held_amount = held[account]
            held_amount = None if pd.isna(held_amount) else int(Decimal(held_amount))
            raw_rcept, raw_amount = held_raw_amount(root, corp_code, bsns_year, fs_div, account)

            if result["account_status"] != "RESTORED" or held_amount is None:
                compare = "NOT_COMPARABLE"
            else:
                compare = "SAME" if result["amount"] == held_amount else "CHANGED"

            records.append({
                "rcept_no": rcept_no, "corp_code": corp_code, "bsns_year": bsns_year,
                "fs_div": fs_div, "period_ym": period_ym, "rcept_dt": filing["rcept_dt"],
                "report_nm": filing["report_nm"],
                **result,
                "instance_entity": "|".join(sorted(parsed["entities"])),
                "entity_matches": parsed["entities"] == {corp_code},
                "current_year_matches": current_years == {bsns_year},
                "held_rcept_no": held_rcept,
                "held_amount": held_amount,
                "held_raw_amount": raw_amount if raw_rcept == held_rcept else None,
                "amount_vs_held": compare,
                "as_of_dates": "|".join(as_of) or None,
                "as_of_violations": len(violations),
            })

    return pd.DataFrame(records, columns=RESTORED_COLUMNS)


# ---------------------------------------------------------------------------
# 기준일별 금액 버전 판정(STEP 8-4 전체 복원)
# ---------------------------------------------------------------------------

ATTACHMENT_TAG = "첨부정정"

RESOLUTION_STATUSES = (
    "HELD",        # 기준일 금액 버전 = 보유(통합 CSV) 버전
    "RESTORED",    # 기준일 금액 버전을 XBRL에서 복원
    "PENDING",     # 판정에 필요한 XBRL 미수집
    "UNRESOLVED",  # 근거 부족·복원 실패(미래 정정본으로 대체하지 않음)
)

RESOLUTION_COLUMNS = [
    "corp_code", "bsns_year", "base_year", "usage_role", "as_of_date", "restoration_reason",
    "held_rcept_no", "held_public_date", "required_rcept_no", "resolution_status",
    "amount_rcept_no", "amount_public_date", "skipped_attachment_rcept_nos",
    "attachment_evidence", "resolution_reason",
]


def held_collected_date(root: Path, corp_code: str, bsns_year: str, fs_div: str) -> str | None:
    """보유 버전 원천 JSON 수집일(YYYYMMDD)."""

    path = root / "data/raw/financials" / corp_code / bsns_year / f"11011_{fs_div}.json"

    if not path.exists():
        return None

    collected = json.loads(path.read_text(encoding="utf-8")).get("collected_at") or ""

    return collected[:10].replace("-", "") or None


def resolve_use(versions: pd.DataFrame, as_of: str, held_rcept: str, held_dt: str,
                held_collected: str | None, xbrl_status: dict[str, str]) -> dict:
    """기준일까지 공개된 버전을 최신순으로 따라가 금액 버전을 판정한다.

    [첨부정정] 버전은 (a) 보유 JSON이 그 공시 이후 수집되었는데도 API 현재 버전이 그 이전
    접수번호인 경우(API_CURRENT_VERSION) 또는 (b) fnlttXbrl 014(원본파일 없음)인 경우에만
    재무 변경 없음으로 보고 직전 버전으로 넘어간다. 그 외에는 판정하지 않는다.
    """

    public = versions[(versions["rcept_dt"] <= as_of) & ~versions["is_withdrawn"]]
    public = public.sort_values(["rcept_dt", "rcept_no"], ascending=False)
    skipped, evidence = [], []

    for row in public.itertuples():
        rcept = row.rcept_no
        status = xbrl_status.get(rcept)
        tags = row.report_tags if isinstance(row.report_tags, str) else ""

        if rcept == held_rcept:
            return {"resolution_status": "HELD", "amount_rcept_no": rcept,
                    "amount_public_date": row.rcept_dt, "skipped": skipped,
                    "evidence": evidence, "reason": None, "request": None}

        if status == "SUCCESS":
            return {"resolution_status": "RESTORED", "amount_rcept_no": rcept,
                    "amount_public_date": row.rcept_dt, "skipped": skipped,
                    "evidence": evidence, "reason": None, "request": None}

        if ATTACHMENT_TAG in tags:
            # 보유 버전이 이 공시보다 앞선 버전(같은 날이면 접수번호 순)이고, 이 공시 이후 수집한
            # API 결과가 여전히 보유 버전을 가리키면 재무 변경 없음의 근거로 본다.
            earlier = (held_dt, held_rcept) < (row.rcept_dt, rcept)
            api_evidence = (held_collected is not None and held_collected >= row.rcept_dt
                            and earlier)
            if api_evidence or status == "NO_FILE":
                skipped.append(rcept)
                evidence.append("API_CURRENT_VERSION" if api_evidence else "XBRL_NO_FILE")
                continue

        if status is None:
            return {"resolution_status": "PENDING", "amount_rcept_no": None,
                    "amount_public_date": None, "skipped": skipped, "evidence": evidence,
                    "reason": None, "request": rcept}  # resolution_reason=수집할 접수번호

        return {"resolution_status": "UNRESOLVED", "amount_rcept_no": None,
                "amount_public_date": None, "skipped": skipped, "evidence": evidence,
                "reason": f"XBRL_{status}", "request": None}

    return {"resolution_status": "UNRESOLVED", "amount_rcept_no": None,
            "amount_public_date": None, "skipped": skipped, "evidence": evidence,
            "reason": "NO_VERSION_BY_AS_OF", "request": None}


def resolve_targets(targets: pd.DataFrame, filings: pd.DataFrame, financials: pd.DataFrame,
                    root: Path, xbrl_status: dict[str, str]) -> pd.DataFrame:
    """복원 대상 사용처별 금액 버전 판정. PENDING 행의 request가 다음 수집 대상이다."""

    annual = filings[filings["report_kind"] == "ANNUAL"].copy()
    annual["is_withdrawn"] = annual["is_withdrawn"].astype(str) == "True"
    groups = {key: frame for key, frame in annual.groupby(["corp_code", "period_ym"])}
    fin = financials.set_index(["corp_code", "bsns_year"])
    collected_cache: dict[tuple, str | None] = {}
    records = []

    for row in targets.itertuples():
        key = (row.corp_code, row.bsns_year)
        if key not in collected_cache:
            collected_cache[key] = held_collected_date(root, *key, fin.loc[key, "fs_div"])

        period_ym = f"{row.bsns_year}.{int(float(row.report_fiscal_month)):02d}"
        result = resolve_use(groups[(row.corp_code, period_ym)], row.as_of_date, row.held_rcept_no,
                             row.held_public_date, collected_cache[key], xbrl_status)
        records.append({
            "corp_code": row.corp_code, "bsns_year": row.bsns_year,
            "base_year": row.base_year, "usage_role": row.usage_role,
            "as_of_date": row.as_of_date, "restoration_reason": row.restoration_reason,
            "held_rcept_no": row.held_rcept_no, "held_public_date": row.held_public_date,
            "required_rcept_no": row.restore_rcept_no,
            "resolution_status": result["resolution_status"],
            "amount_rcept_no": result["amount_rcept_no"],
            "amount_public_date": result["amount_public_date"],
            "skipped_attachment_rcept_nos": "|".join(result["skipped"]) or None,
            "attachment_evidence": "|".join(result["evidence"]) or None,
            "resolution_reason": result["reason"] or result["request"],
        })

    return pd.DataFrame(records, columns=RESOLUTION_COLUMNS)


VERSION_COLUMNS = [
    "corp_code", "bsns_year", "fs_div", "rcept_no", "rcept_dt", "report_nm",
    "revenue_krw", "operating_profit_krw", "operating_cash_flow_krw", "current_assets_krw",
    "current_liabilities_krw", "currency_code", "restoration_status", "account_statuses",
    "precision", "source_path", "source_sha256",
]


def build_versions(restored: pd.DataFrame, xbrl_dir: Path, reprt_code: str) -> pd.DataFrame:
    """복원 계정(행: 접수번호×계정)을 접수번호당 1행으로 정리. RESTORED가 아닌 계정은 NULL."""

    import hashlib

    rows = []

    for rcept_no, group in restored.groupby("rcept_no", sort=True):
        first = group.iloc[0]
        statuses = dict(zip(group["account"], group["account_status"], strict=True))
        amounts = {
            account: (amount if statuses[account] == "RESTORED" else None)
            for account, amount in zip(group["account"], group["amount"], strict=True)
        }
        restored_n = sum(status == "RESTORED" for status in statuses.values())
        path = xbrl_dir / f"{rcept_no}_{reprt_code}.zip"
        rows.append({
            "corp_code": first["corp_code"], "bsns_year": first["bsns_year"],
            "fs_div": first["fs_div"], "rcept_no": rcept_no, "rcept_dt": first["rcept_dt"],
            "report_nm": first.get("report_nm"),
            **{account: amounts.get(account) for account in ACCOUNT_RULES},
            "currency_code": "KRW",
            "restoration_status": "COMPLETE" if restored_n == len(ACCOUNT_RULES)
            else ("PARTIAL" if restored_n else "FAILED"),
            "account_statuses": "|".join(f"{k}={v}" for k, v in statuses.items()),
            "precision": "|".join(sorted({p for p in group["precision"].dropna()})) or None,
            "source_path": path.name,
            "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        })

    return pd.DataFrame(rows, columns=VERSION_COLUMNS)
