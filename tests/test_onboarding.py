from bank.bank_store import BankStore
from bank.onboarding import NewCustomer, Onboarding
from tests.helpers import (
    CUSTOMER_GUID,
    customer_response,
    fake_customer_api,
    fake_scan_api,
    timeout_error,
)
from complead_customer_risk_assessment import ApiException as CustomerApiException

NEW_CUSTOMER = NewCustomer(full_name="Test Person", username="alice", password="secret")


def test_a_screening_match_registers_the_customer_in_review():
    scan_api = fake_scan_api(profile_count=2)
    customer_api = fake_customer_api()
    store = BankStore()

    result = Onboarding(scan_api, customer_api, store).register(NEW_CUSTOMER)

    assert result.customer.status == "in_review"
    assert result.customer.screening_reference == "SCAN-1"
    assert result.customer.customer_guid == CUSTOMER_GUID
    assert store.find_customer("alice") is result.customer
    sent = customer_api.create.call_args.args[0]
    assert sent.customer_number == result.customer.customer_number
    assert scan_api.scan_name.call_args.kwargs["out_reference_number"] == result.customer.customer_number


def test_no_screening_match_registers_the_customer_active():
    result = Onboarding(fake_scan_api(0), fake_customer_api(), BankStore()).register(NEW_CUSTOMER)

    assert result.customer.status == "active"


def test_a_timeout_after_the_customer_was_stored_does_not_create_it_again():
    customer_api = fake_customer_api()
    customer_api.create.side_effect = timeout_error()
    scan_api = fake_scan_api(0)

    result = Onboarding(scan_api, customer_api, BankStore()).register(NEW_CUSTOMER)

    assert customer_api.create.call_count == 1
    assert customer_api.get.call_args.args[0] == result.customer.customer_number
    assert scan_api.scan_name.call_count == 1


def test_a_timeout_before_the_customer_was_stored_creates_it_once_more():
    customer_api = fake_customer_api()
    customer_api.create.side_effect = [timeout_error(), customer_response()]
    customer_api.get.side_effect = CustomerApiException(status=404)

    result = Onboarding(fake_scan_api(0), customer_api, BankStore()).register(NEW_CUSTOMER)

    assert customer_api.create.call_count == 2
    assert result.customer.customer_guid == CUSTOMER_GUID


def test_a_taken_username_is_refused_before_complead_is_called():
    store = BankStore()
    scan_api = fake_scan_api(0)
    onboarding = Onboarding(scan_api, fake_customer_api(), store)
    onboarding.register(NEW_CUSTOMER)

    result = onboarding.register(NEW_CUSTOMER)

    assert result.error == "username_taken"
    assert scan_api.scan_name.call_count == 1


def test_a_rejection_without_a_json_body_is_reported_as_rejected():
    customer_api = fake_customer_api()
    customer_api.create.side_effect = CustomerApiException(status=400, body="<html>Bad Request</html>")

    result = Onboarding(fake_scan_api(0), customer_api, BankStore()).register(NEW_CUSTOMER)

    assert result.error == "rejected"
    assert result.customer is None


def test_a_failed_token_request_is_unavailable():
    scan_api = fake_scan_api(0)
    scan_api.scan_name.side_effect = RuntimeError("The token request returned 401: unauthorized_client")

    result = Onboarding(scan_api, fake_customer_api(), BankStore()).register(NEW_CUSTOMER)

    assert result.error == "complead_unavailable"
