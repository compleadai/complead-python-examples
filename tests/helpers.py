import json
import uuid
from unittest.mock import MagicMock

import urllib3
from complead_customer_risk_assessment import (
    ApiResponseOfCustomerResponse,
    CustomerApi,
    CustomerResponse,
    CustomerRiskLevelEnum,
)
from complead_name_screening import (
    ApiInnerSearchResultDTO,
    ApiResponseOfApiInnerSearchResultDTO,
    ScanApi,
)
from complead_signals import SignalsApi
from complead_transaction_fraud_monitoring import (
    ApiException as TransactionApiException,
    TMApiResponseOfTransactionDetailApiModel,
    TMApiResponseOfTransactionExecutionResultModel,
    TMTransactionDetailApiModel,
    TMTransactionExecutionResultModel,
    TransactionApi,
)

from bank.bank_store import BankStore, Customer, hash_password
from bank.settings import Settings

CUSTOMER_GUID = uuid.UUID("11111111-1111-1111-1111-111111111111")


def make_settings() -> Settings:
    return Settings(
        client_id="test-client-id",
        client_secret="test-client-secret",
        rule_set_key="00000000-0000-0000-0000-000000000001",
        transaction_source=1,
        transaction_channel=2,
        api_base_url="https://api.example.test",
        signals_base_url="https://signals.example.test",
    )


def make_customer(store: BankStore) -> Customer:
    customer = Customer(
        customer_number="CUST-000001",
        customer_guid=CUSTOMER_GUID,
        full_name="Test Person",
        username="alice",
        password_hash=hash_password("secret"),
        status="active",
        risk_level_id=1,
        screening_reference="SCAN-1",
    )
    store.add_customer(customer)
    return customer


def scan_response(profile_count: int) -> ApiResponseOfApiInnerSearchResultDTO:
    return ApiResponseOfApiInnerSearchResultDTO(
        result=ApiInnerSearchResultDTO(total_profile_count=profile_count, reference_number="SCAN-1")
    )


def customer_response() -> ApiResponseOfCustomerResponse:
    return ApiResponseOfCustomerResponse(
        result=CustomerResponse(customer_guid=CUSTOMER_GUID, risk_level_id=CustomerRiskLevelEnum.Low)
    )


def execution_response(decision: str) -> TMApiResponseOfTransactionExecutionResultModel:
    return TMApiResponseOfTransactionExecutionResultModel(
        result=TMTransactionExecutionResultModel(decision=decision, triggered_alarm="High", total_score=70)
    )


def detail_response(decision: str) -> TMApiResponseOfTransactionDetailApiModel:
    return TMApiResponseOfTransactionDetailApiModel(
        result=TMTransactionDetailApiModel.model_construct(
            transaction_id="TRF-1", first_decision=decision, last_decision="Approve", triggered_alarm="Medium", total_score=40
        )
    )


def api_error(status: int, error_code: str | None = None) -> TransactionApiException:
    body = json.dumps({"errorCode": error_code, "errorMessage": "rejected"}) if error_code else None
    return TransactionApiException(status=status, body=body)


def timeout_error() -> urllib3.exceptions.ReadTimeoutError:
    return urllib3.exceptions.ReadTimeoutError(None, "/", "timed out")


def fake_scan_api(profile_count: int = 0) -> MagicMock:
    api = MagicMock(spec=ScanApi)
    api.scan_name.return_value = scan_response(profile_count)
    return api


def fake_customer_api() -> MagicMock:
    api = MagicMock(spec=CustomerApi)
    api.create.return_value = customer_response()
    api.get.return_value = customer_response()
    return api


def fake_transaction_api(decision: str = "Approve") -> MagicMock:
    api = MagicMock(spec=TransactionApi)
    api.create.return_value = execution_response(decision)
    api.get.return_value = detail_response(decision)
    return api


def fake_signals_api() -> MagicMock:
    return MagicMock(spec=SignalsApi)
