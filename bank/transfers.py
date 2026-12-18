import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

import urllib3
from complead_transaction_fraud_monitoring import (
    ApiException as TransactionApiException,
    TMCurrencyCodeEnum,
    TMExecuteTransactionApiModel,
    TMTransactionDirectionEnum,
    TransactionApi,
)

from bank.bank_store import Customer
from bank.complead_errors import error_of
from bank.settings import Settings

REQUEST_TIMEOUT = 15.0

STATUS_OF_DECISION = {"Approve": "approved", "Review": "in_review", "Hold": "held", "Block": "blocked"}


@dataclass
class NewTransfer:
    to_iban: str
    to_name: str
    amount: float
    currency: str


@dataclass
class TransferResult:
    transfer_id: str | None = None
    status: str | None = None
    triggered_alarm: str | None = None
    total_score: float | None = None
    error: str | None = None
    message: str | None = None


class Transfers:
    def __init__(self, transaction_api: TransactionApi, settings: Settings) -> None:
        self._transaction_api = transaction_api
        self._settings = settings

    def send(self, customer: Customer, new_transfer: NewTransfer, session_id: str | None) -> TransferResult:
        currency = TMCurrencyCodeEnum.__members__.get(new_transfer.currency.upper())
        if currency is None:
            return TransferResult(error="invalid_currency", message=f"Unknown currency {new_transfer.currency}")
        transfer_id = f"TRF-{uuid.uuid4()}"
        transaction = TMExecuteTransactionApiModel(
            triggered_rule_set_key=self._settings.rule_set_key,
            transaction_id=transfer_id,
            transaction_date=datetime.now(timezone.utc),
            amount=new_transfer.amount,
            amount_currency_code=currency,
            originator_account_currency_code=currency,
            beneficiary_account_currency_code=currency,
            originator_number=customer.customer_number,
            originator_customer_guid=customer.customer_guid,
            originator=customer.full_name,
            beneficiary=new_transfer.to_name,
            beneficiary_iban=new_transfer.to_iban,
            direction=TMTransactionDirectionEnum.Outbound,
            source=self._settings.transaction_source,
            channel=self._settings.transaction_channel,
            session_id=session_id,
        )
        try:
            result = self._execute(transaction, transfer_id)
        except TransactionApiException as exception:
            if exception.status == 400:
                code, message = error_of(exception)
                return TransferResult(error=code, message=message)
            return TransferResult(error="complead_unavailable")
        except (urllib3.exceptions.HTTPError, RuntimeError, ValueError):
            # RuntimeError and ValueError come from the SDK's token request (a rejected or non-JSON answer).
            return TransferResult(error="complead_unavailable")

        return TransferResult(
            transfer_id=transfer_id,
            status=STATUS_OF_DECISION.get(result.decision, "in_review"),
            triggered_alarm=result.triggered_alarm,
            total_score=result.total_score,
        )

    def _execute(self, transaction: TMExecuteTransactionApiModel, transfer_id: str):
        try:
            response = self._transaction_api.create(transaction, _request_timeout=REQUEST_TIMEOUT)
            return _Outcome(response.result.decision, response.result)
        except urllib3.exceptions.HTTPError:
            # The transaction may have been stored before the timeout: read it before sending again.
            try:
                stored = self._transaction_api.get(transfer_id, _request_timeout=REQUEST_TIMEOUT).result
                return _Outcome(stored.first_decision, stored)
            except TransactionApiException as exception:
                if exception.status != 404 and error_of(exception)[0] != "TXN1009":
                    raise
                response = self._transaction_api.create(transaction, _request_timeout=REQUEST_TIMEOUT)
                return _Outcome(response.result.decision, response.result)


@dataclass
class _Outcome:
    decision: str | None
    source: object

    @property
    def triggered_alarm(self):
        return self.source.triggered_alarm

    @property
    def total_score(self):
        return self.source.total_score
