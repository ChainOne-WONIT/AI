from __future__ import annotations

import os
import time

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
            "crtfc_key": self.api_key,
            "corp_code": corp_code,
            "bsns_year": str(bsns_year),
            "reprt_code": reprt_code,
            "fs_div": fs_div,
        }

        max_attempts = self.config["max_retries"] + 1

        for attempt in range(max_attempts):

            time.sleep(
                self.config["request_interval"]
            )

            try:
                response = self.client.get(
                    self.url,
                    params=params,
                )

                response.raise_for_status()
                data = response.json()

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

            if status == "000":

                if not isinstance(data.get("list"), list):
                    raise OpenDartError(
                        "재무계정 목록이 없습니다."
                    )

                if not data["list"]:
                    raise OpenDartError(
                        "성공 응답의 재무계정 목록이 비어 있습니다."
                    )

                return data

            if status == "013":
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