from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPT_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

import update_google_sheet


class FakeResponse(dict):
    def __init__(self, status: int, **headers: str) -> None:
        super().__init__(headers)
        self.status = status


class FakeHttpError(Exception):
    def __init__(self, status: int, **headers: str) -> None:
        super().__init__(f"HTTP {status}")
        self.resp = FakeResponse(status, **headers)


class SequenceRequest:
    def __init__(self, outcomes: list[object]) -> None:
        self.outcomes = outcomes
        self.calls = 0

    def execute(self) -> object:
        outcome = self.outcomes[self.calls]
        self.calls += 1
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class GoogleRetryTests(unittest.TestCase):
    def setUp(self) -> None:
        update_google_sheet.configure_google_retry(2, 0, 0)

    def tearDown(self) -> None:
        update_google_sheet.configure_google_retry(
            update_google_sheet.DEFAULT_GOOGLE_MAX_RETRIES,
            update_google_sheet.DEFAULT_GOOGLE_RETRY_BASE_SECONDS,
            update_google_sheet.DEFAULT_GOOGLE_RETRY_MAX_SECONDS,
        )

    def test_retries_429_then_succeeds(self) -> None:
        request = SequenceRequest([FakeHttpError(429), {"ok": True}])
        with patch.object(update_google_sheet.time, "sleep") as sleeper:
            result = update_google_sheet.execute_google_request(
                request,
                operation="test read",
            )
        self.assertEqual(result, {"ok": True})
        self.assertEqual(request.calls, 2)
        sleeper.assert_called_once_with(0)

    def test_retries_timeout_for_idempotent_request(self) -> None:
        request = SequenceRequest([TimeoutError("read timed out"), {"ok": True}])
        with patch.object(update_google_sheet.time, "sleep") as sleeper:
            result = update_google_sheet.execute_google_request(
                request,
                operation="test read",
            )
        self.assertEqual(result, {"ok": True})
        self.assertEqual(request.calls, 2)
        sleeper.assert_called_once_with(0)

    def test_non_idempotent_request_does_not_retry_timeout(self) -> None:
        request = SequenceRequest([TimeoutError("write timed out"), {"ok": True}])
        with self.assertRaises(TimeoutError):
            update_google_sheet.execute_google_request(
                request,
                operation="insert",
                idempotent=False,
            )
        self.assertEqual(request.calls, 1)

    def test_non_idempotent_request_does_not_retry_503(self) -> None:
        request = SequenceRequest([FakeHttpError(503), {"ok": True}])
        with self.assertRaises(FakeHttpError):
            update_google_sheet.execute_google_request(
                request,
                operation="insert",
                idempotent=False,
            )
        self.assertEqual(request.calls, 1)

    def test_combined_preflight_uses_one_request(self) -> None:
        formula_values = [
            {"userEnteredValue": {"formulaValue": ""}} for _ in range(25)
        ]
        for cell, formula in update_google_sheet.data_array_formulas("台北市").items():
            column = {"A2": 0, "B2": 1, "U2": 20, "V2": 21, "W2": 22, "X2": 23, "Y2": 24}[cell]
            formula_values[column] = {"userEnteredValue": {"formulaValue": formula}}
        payload = {
            "sheets": [
                {
                    "data": [
                        {
                            "rowData": [
                                {
                                    "values": [
                                        {"formattedValue": header}
                                        for header in update_google_sheet.VENDOR_HEADERS
                                    ]
                                },
                                {"values": formula_values},
                            ]
                        }
                    ]
                }
            ]
        }

        class FakeSheetsService:
            def __init__(self) -> None:
                self.request = SequenceRequest([payload])
                self.get_kwargs: dict[str, object] = {}

            def spreadsheets(self) -> "FakeSheetsService":
                return self

            def get(self, **kwargs: object) -> SequenceRequest:
                self.get_kwargs = kwargs
                return self.request

        service = FakeSheetsService()
        report = update_google_sheet.target_preflight_report(
            service,
            "sheet-id",
            "Data",
            "台北市",
        )

        self.assertTrue(report["header_verified"])
        self.assertTrue(report["formula_verified"])
        self.assertEqual(report["preflight_read_requests"], 1)
        self.assertEqual(service.request.calls, 1)
        self.assertEqual(service.get_kwargs["ranges"], ["Data!A1:Y2"])

    def test_does_not_retry_permission_error(self) -> None:
        request = SequenceRequest([FakeHttpError(403), {"ok": True}])
        with self.assertRaises(FakeHttpError):
            update_google_sheet.execute_google_request(request, operation="read")
        self.assertEqual(request.calls, 1)


if __name__ == "__main__":
    unittest.main()
