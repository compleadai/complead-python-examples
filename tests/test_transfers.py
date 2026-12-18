import pytest
from complead_transaction_fraud_monitoring import ApiException as TransactionApiException
from complead_transaction_fraud_monitoring import TMTransactionDirectionEnum

from bank.bank_store import BankStore
from bank.transfers import NewTransfer, Transfers
from tests.helpers import (
    api_error,
    detail_response,
    execution_response,
    fake_transaction_api,
    make_customer,
    make_settings,
    timeout_error,
)

NEW_TRANSFER = NewTransfer(to_iban="XX00 0000 0000 0000", to_name="Example Payee", amount=125.5, currency="USD")


def make_transfers(api):
    return Transfers(api, make_settings()), make_customer(BankStore())


@pytest.mark.parametrize(
    ("decision", "status"),
    [("Approve", "approved"), ("Review", "in_review"), ("Hold", "held"), ("Block", "blocked"), ("Other", "in_review")],
)
def test_decision_maps_to_the_transfer_status(decision, status):
    api = fake_transaction_api(decision)
    transfers, customer = make_transfers(api)

    result = transfers.send(customer, NEW_TRANSFER, "session-1")

    assert result.status == status
    assert result.triggered_alarm == "High"
    assert result.total_score == 70
    assert result.transfer_id.startswith("TRF-")


def test_the_transaction_carries_the_contract_fields():
    api = fake_transaction_api()
    transfers, customer = make_transfers(api)

    result = transfers.send(customer, NEW_TRANSFER, "session-1")

    sent = api.create.call_args.args[0]
    assert sent.transaction_id == result.transfer_id
    assert sent.originator_number == "CUST-000001"
    assert sent.beneficiary_iban == "XX00 0000 0000 0000"
    assert sent.direction == TMTransactionDirectionEnum.Outbound
    assert sent.session_id == "session-1"
    assert sent.source == 1
    assert sent.channel == 2


def test_a_timeout_after_the_transaction_was_stored_does_not_send_it_again():
    api = fake_transaction_api()
    api.create.side_effect = timeout_error()
    api.get.return_value = detail_response("Hold")
    transfers, customer = make_transfers(api)

    result = transfers.send(customer, NEW_TRANSFER, "session-1")

    assert api.create.call_count == 1
    assert api.get.call_args.args[0] == result.transfer_id
    assert result.status == "held"
    assert result.total_score == 40


def test_a_timeout_before_the_transaction_was_stored_sends_it_once_more():
    api = fake_transaction_api()
    api.create.side_effect = [timeout_error(), execution_response("Approve")]
    api.get.side_effect = api_error(404, "TXN1009")
    transfers, customer = make_transfers(api)

    result = transfers.send(customer, NEW_TRANSFER, "session-1")

    assert api.create.call_count == 2
    assert result.status == "approved"


def test_a_rejected_transaction_returns_the_complead_error_code():
    api = fake_transaction_api()
    api.create.side_effect = api_error(400, "TXN1001")
    transfers, customer = make_transfers(api)

    result = transfers.send(customer, NEW_TRANSFER, "session-1")

    assert result.error == "TXN1001"
    assert result.message == "rejected"
    assert api.create.call_count == 1
    api.get.assert_not_called()


def test_a_gateway_error_with_an_html_body_is_unavailable():
    api = fake_transaction_api()
    api.create.side_effect = TransactionApiException(status=502, body="<html>Bad Gateway</html>")
    transfers, customer = make_transfers(api)

    result = transfers.send(customer, NEW_TRANSFER, "session-1")

    assert result.error == "complead_unavailable"
    assert api.create.call_count == 1


def test_a_gateway_error_while_reading_after_a_timeout_is_unavailable_and_not_sent_again():
    api = fake_transaction_api()
    api.create.side_effect = timeout_error()
    api.get.side_effect = TransactionApiException(status=504, body="<html>Gateway Timeout</html>")
    transfers, customer = make_transfers(api)

    result = transfers.send(customer, NEW_TRANSFER, "session-1")

    assert result.error == "complead_unavailable"
    assert api.create.call_count == 1


def test_a_rejection_without_a_json_body_is_reported_as_rejected():
    api = fake_transaction_api()
    api.create.side_effect = TransactionApiException(status=400, body="<html>Bad Request</html>")
    transfers, customer = make_transfers(api)

    result = transfers.send(customer, NEW_TRANSFER, "session-1")

    assert result.error == "rejected"
    assert result.transfer_id is None


@pytest.mark.parametrize("body", ["null", "[1]", '"text"', '{"title": "Bad Request"}'])
def test_a_rejection_whose_body_has_no_error_code_is_reported_as_rejected(body):
    api = fake_transaction_api()
    api.create.side_effect = TransactionApiException(status=400, body=body)
    transfers, customer = make_transfers(api)

    result = transfers.send(customer, NEW_TRANSFER, "session-1")

    assert result.error == "rejected"


def test_a_failed_token_request_is_unavailable():
    api = fake_transaction_api()
    api.create.side_effect = RuntimeError("The token request returned 401: unauthorized_client")
    transfers, customer = make_transfers(api)

    result = transfers.send(customer, NEW_TRANSFER, "session-1")

    assert result.error == "complead_unavailable"


def test_a_non_json_token_answer_is_unavailable():
    api = fake_transaction_api()
    api.create.side_effect = ValueError("Expecting value")
    transfers, customer = make_transfers(api)

    assert transfers.send(customer, NEW_TRANSFER, "session-1").error == "complead_unavailable"


def test_an_unknown_currency_is_refused_without_calling_complead():
    api = fake_transaction_api()
    transfers, customer = make_transfers(api)

    result = transfers.send(customer, NewTransfer("XX00", "Payee", 1.0, "ZZZ"), "session-1")

    assert result.error == "invalid_currency"
    api.create.assert_not_called()


def test_a_lowercase_currency_is_accepted():
    api = fake_transaction_api()
    transfers, customer = make_transfers(api)

    result = transfers.send(customer, NewTransfer("XX00", "Payee", 1.0, "usd"), "session-1")

    assert result.status == "approved"
