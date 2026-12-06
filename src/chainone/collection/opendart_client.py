from __future__ import annotations

import os
import re
import time
import xml.etree.ElementTree as ET

import httpx


class OpenDartError(Exception):
    """OpenDART API 기본 오류."""


class OpenDartLimitError(OpenDartError):
    """API 요청 제한 초과."""


class OpenDartFatalError(OpenDartError):
    """수집을 중단해야 하는 API 설정 오류."""


class OpenDartClient:

    def __init__(
        self,
        config: dict,
        transport: httpx.BaseTransport | None = None,
    ):
        self.config = config

        self.api_key = os.getenv(
            config["api_key_env"]
        )

        if not self.api_key:
            raise ValueError(
                "OpenDART API Key가 설정되지 않았습니다."
            )

        self.url = (
            f"{config['base_url'].rstrip('/')}/"
            f"{config['endpoint']}"
        )

        self.client = httpx.Client(
            timeout=config["timeout"],
            transport=transport,
        )

        # 실제 HTTP 요청 시도 횟수 (재시도 포함, 캐시 적중 제외)
        self.request_count = 0

    def endpoint_url(self, name: str) -> str:

        endpoint = self.config.get("endpoints", {}).get(name)

        if not endpoint:
            raise ValueError(
                f"OpenDART endpoint 설정이 없습니다: {name}"
            )

        return f"{self.config['base_url'].rstrip('/')}/{endpoint}"

    def close(self):
        self.client.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()

    def get_financial_statements(
        self,
        corp_code: str,
        bsns_year: int,
        fs_div: str,
        reprt_code: str = "11011",
    ) -> dict:

        if len(corp_code) != 8 or not corp_code.isdigit():
            raise ValueError("기업코드는 8자리 숫자 문자열이어야 합니다.")

        if fs_div not in {"OFS", "CFS"}:
            raise ValueError("fs_div는 OFS 또는 CFS여야 합니다.")

        params = {
            "corp_code": corp_code,
            "bsns_year": str(bsns_year),
            "reprt_code": reprt_code,
            "fs_div": fs_div,
        }

        data = self._request(self.url, params)

        if data.get("status") == "000":

            if not isinstance(data.get("list"), list):
                raise OpenDartError(
                    "재무계정 목록이 없습니다."
                )

            if not data["list"]:
                raise OpenDartError(
                    "성공 응답의 재무계정 목록이 비어 있습니다."
                )

        return data

    def get_company(
        self,
        corp_code: str,
    ) -> dict:
        """기업개황(company.json) 조회. 000 또는 013 응답을 반환한다."""

        if len(corp_code) != 8 or not corp_code.isdigit():
            raise ValueError("기업코드는 8자리 숫자 문자열이어야 합니다.")

        return self._request(
            self.endpoint_url("company"),
            {"corp_code": corp_code},
        )

    def get_disclosure_list(
        self,
        corp_code: str,
        bgn_de: str,
        end_de: str,
        pblntf_ty: str,
        pblntf_detail_ty: str,
        last_reprt_at: str = "N",
        page_no: int = 1,
        page_count: int = 100,
    ) -> dict:
        """공시검색(list.json) 1페이지 조회. 000 또는 013 응답을 반환한다."""

        if len(corp_code) != 8 or not corp_code.isdigit():
            raise ValueError("기업코드는 8자리 숫자 문자열이어야 합니다.")

        for value in (bgn_de, end_de):
            if len(value) != 8 or not value.isdigit():
                raise ValueError("조회 기간은 YYYYMMDD 형식이어야 합니다.")

        if last_reprt_at not in {"Y", "N"}:
            raise ValueError("last_reprt_at은 Y 또는 N이어야 합니다.")

        if not 1 <= page_count <= 100 or page_no < 1:
            raise ValueError("page_count는 1~100, page_no는 1 이상이어야 합니다.")

        data = self._request(
            self.endpoint_url("list"),
            {
                "corp_code": corp_code,
                "bgn_de": bgn_de,
                "end_de": end_de,
                "last_reprt_at": last_reprt_at,
                "pblntf_ty": pblntf_ty,
                "pblntf_detail_ty": pblntf_detail_ty,
                "page_no": str(page_no),
                "page_count": str(page_count),
            },
        )

        if data.get("status") == "000" and not isinstance(data.get("list"), list):
            raise OpenDartError("공시목록이 없습니다.")

        return data

    def get_xbrl(
        self,
        rcept_no: str,
        reprt_code: str = "11011",
    ) -> dict:
        """재무제표 원본파일(fnlttXbrl.xml) 조회.

        성공 시 {"status": "000", "content": zip bytes}, 013/014는 상태만 반환한다.
        """

        if not re.fullmatch(r"\d{14}", str(rcept_no)):
            raise ValueError("접수번호는 14자리 숫자 문자열이어야 합니다.")

        if reprt_code not in {"11011", "11012", "11013", "11014"}:
            raise ValueError("reprt_code가 올바르지 않습니다.")

        return self._request(
            self.endpoint_url("xbrl"),
            {"rcept_no": rcept_no, "reprt_code": reprt_code},
            decode=decode_binary_response,
            returnable={"000", "013", "014"},
        )

    def _request(
        self,
        url: str,
        params: dict,
        decode=None,
        returnable: set[str] | None = None,
    ) -> dict:
        """공통 요청·재시도·상태 처리. 000/013(또는 returnable) 응답만 반환한다.

        API Key는 요청 시에만 추가하며 오류 메시지와 반환값에 포함하지 않는다.
        """

        params = {"crtfc_key": self.api_key, **params}

        max_attempts = self.config["max_retries"] + 1

        for attempt in range(max_attempts):

            time.sleep(
                self.config["request_interval"]
            )

            self.request_count += 1

            try:
                response = self.client.get(
                    url,
                    params=params,
                )

                response.raise_for_status()
                data = decode(response) if decode else response.json()

            except httpx.HTTPStatusError as exc:

                status_code = exc.response.status_code

                if status_code == 429:
                    raise OpenDartLimitError(
                        "HTTP 요청 제한 초과"
                    ) from None

                if status_code in {401, 403}:
                    raise OpenDartFatalError(
                        "HTTP 인증 또는 접근 권한 오류"
                    ) from None

                if (
                    status_code >= 500
                    and attempt < max_attempts - 1
                ):
                    time.sleep(
                        self.config["retry_delay"]
                        * (2 ** attempt)
                    )
                    continue

                raise OpenDartError(
                    f"HTTP 오류: {status_code}"
                ) from None

            except (httpx.RequestError, ValueError):

                if attempt < max_attempts - 1:
                    time.sleep(
                        self.config["retry_delay"]
                        * (2 ** attempt)
                    )
                    continue

                raise OpenDartError(
                    "네트워크 또는 JSON 응답 오류"
                ) from None

            if not isinstance(data, dict):
                raise OpenDartError("잘못된 응답 구조")

            status = data.get("status")

            if status in (returnable or {"000", "013"}):
                return data

            if status == "020":
                raise OpenDartLimitError(
                    "OpenDART API 요청 제한 초과"
                )

            if status in {
                "010", "011", "012",
                "100", "101", "901",
            }:
                raise OpenDartFatalError(
                    f"OpenDART 설정 오류: {status}"
                )

            if status in {"800", "900"}:

                if attempt < max_attempts - 1:
                    time.sleep(
                        self.config["retry_delay"]
                        * (2 ** attempt)
                    )
                    continue

            raise OpenDartError(
                f"OpenDART API 오류: {status}"
            )

        raise OpenDartError("최대 재시도 횟수 초과")


def decode_binary_response(response: httpx.Response) -> dict:
    """zip 본문은 000으로, XML 오류 본문은 status/message로 해석한다. 해석 불가 시 ValueError."""

    content = response.content

    if content[:4] == b"PK":
        return {"status": "000", "message": "정상", "content": content}

    if b"<!DOCTYPE" in content[:512].upper() or b"<!ENTITY" in content[:2048].upper():
        raise ValueError("허용되지 않는 XML 선언")

    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        raise ValueError("XML 해석 오류") from None
    status = root.findtext("status")

    if status is None:
        raise ValueError("상태 코드 없음")

    return {"status": status.strip(), "message": (root.findtext("message") or "").strip()}
