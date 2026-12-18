import urllib3
from fastapi.testclient import TestClient

import bank.app
from bank.app import create_app
from bank.bank_store import BankStore
from bank.onboarding import Onboarding
from bank.signals_events import SignalsEvents
from bank.transfers import Transfers
from tests.helpers import (
    CUSTOMER_GUID,
    fake_customer_api,
    fake_scan_api,
    fake_signals_api,
    fake_transaction_api,
    make_customer,
    make_settings,
)
from complead_customer_risk_assessment import ApiException as CustomerApiException
from complead_signals import ApiException as SignalsApiException
from complead_transaction_fraud_monitoring import ApiException as TransactionApiException

TRANSFER_BODY = {"toIban": "XX00 0000 0000 0000", "toName": "Example Payee", "amount": 10, "currency": "USD"}


def make_client(signals_api):
    store = BankStore()
    make_customer(store)
    app = create_app(
        store,
        Onboarding(fake_scan_api(0), fake_customer_api(), store),
        Transfers(fake_transaction_api(), make_settings()),
        SignalsEvents(signals_api),
        "http://localhost:5173",
    )
    return TestClient(app)


def login(client, **headers):
    return client.post("/login", json={"username": "alice", "password": "secret"}, headers=headers)


def test_a_request_without_a_session_id_sends_no_signals_event_and_still_succeeds():
    signals_api = fake_signals_api()
    client = make_client(signals_api)

    login_response = login(client)
    token = login_response.json()["token"]
    transfer_response = client.post("/transfers", json=TRANSFER_BODY, headers={"Authorization": f"Bearer {token}"})

    assert login_response.status_code == 200
    assert transfer_response.status_code == 200
    assert transfer_response.json()["status"] == "approved"
    signals_api.send_server_event.assert_not_called()


def test_a_failing_signals_call_does_not_fail_the_login():
    signals_api = fake_signals_api()
    signals_api.send_server_event.side_effect = SignalsApiException(status=503)
    client = make_client(signals_api)

    response = login(client, **{"X-Session-Id": "session-1"})

    assert response.status_code == 200
    assert response.json()["customerNumber"] == "CUST-000001"
    assert signals_api.send_server_event.call_count == 1


def test_a_signals_call_that_times_out_does_not_fail_the_login():
    signals_api = fake_signals_api()
    signals_api.send_server_event.side_effect = urllib3.exceptions.ReadTimeoutError(None, "/", "timed out")
    client = make_client(signals_api)

    response = login(client, **{"X-Session-Id": "session-1"})

    assert response.status_code == 200


def test_an_unknown_username_sends_login_failed_without_the_customer_guid():
    signals_api = fake_signals_api()
    client = make_client(signals_api)

    response = client.post(
        "/login", json={"username": "nobody", "password": "x"}, headers={"X-Session-Id": "session-1"}
    )

    assert response.status_code == 401
    assert response.json() == {"error": "invalid_credentials"}
    event = signals_api.send_server_event.call_args.args[0]
    assert event.type == "login_failed"
    assert event.customer_guid is None
    assert event.customer_number is None
    assert event.session_id == "session-1"
    assert event.end_user_ip == "testclient"


def test_a_wrong_password_sends_login_failed_with_the_customer_of_the_username():
    signals_api = fake_signals_api()
    client = make_client(signals_api)

    response = client.post(
        "/login", json={"username": "alice", "password": "wrong"}, headers={"X-Session-Id": "session-1"}
    )

    assert response.status_code == 401
    event = signals_api.send_server_event.call_args.args[0]
    assert event.type == "login_failed"
    assert event.customer_guid == CUSTOMER_GUID
    assert event.customer_number == "CUST-000001"


def test_a_login_sends_login_success_with_the_request_details():
    signals_api = fake_signals_api()
    client = make_client(signals_api)

    login(client, **{"X-Session-Id": "session-1", "User-Agent": "test-agent"})

    event = signals_api.send_server_event.call_args.args[0]
    assert event.type == "login_success"
    assert event.customer_guid == CUSTOMER_GUID
    assert event.user_agent == "test-agent"
    assert event.end_user_ip == "testclient"
    assert signals_api.send_server_event.call_args.kwargs["_request_timeout"] == 2.0
    assert event.event_id is not None
    assert event.ts.tzinfo is not None


def test_a_logout_ends_the_session_and_sends_the_logout_event():
    signals_api = fake_signals_api()
    client = make_client(signals_api)
    token = login(client).json()["token"]
    headers = {"Authorization": f"Bearer {token}", "X-Session-Id": "session-1"}

    response = client.post("/logout", headers=headers)
    second_response = client.post("/logout", headers=headers)

    assert response.status_code == 204
    assert second_response.status_code == 401
    event = signals_api.send_server_event.call_args.args[0]
    assert event.type == "logout"
    assert event.customer_number == "CUST-000001"
    assert event.customer_guid is None


def test_a_transfer_without_a_token_is_unauthorized():
    client = make_client(fake_signals_api())

    response = client.post("/transfers", json=TRANSFER_BODY)

    assert response.status_code == 401


def test_a_rejected_transfer_answers_422_with_the_complead_error_code():
    store = BankStore()
    make_customer(store)
    transaction_api = fake_transaction_api()
    from tests.helpers import api_error

    transaction_api.create.side_effect = api_error(400, "TXN1001")
    client = TestClient(
        create_app(
            store,
            Onboarding(fake_scan_api(0), fake_customer_api(), store),
            Transfers(transaction_api, make_settings()),
            SignalsEvents(fake_signals_api()),
            "http://localhost:5173",
        )
    )
    token = login(client).json()["token"]

    response = client.post("/transfers", json=TRANSFER_BODY, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 422
    assert response.json() == {"error": "TXN1001", "message": "rejected"}
    assert transaction_api.create.call_count == 1


def test_the_customers_endpoint_answers_201_and_a_taken_username_409():
    client = make_client(fake_signals_api())
    body = {"fullName": "New Person", "username": "bob", "password": "pw"}

    created = client.post("/customers", json=body, headers={"X-Session-Id": "session-1"})
    taken = client.post("/customers", json=body)

    assert created.status_code == 201
    assert created.json()["status"] == "active"
    assert created.json()["customerNumber"].startswith("CUST-")
    assert taken.status_code == 409
    assert taken.json() == {"error": "username_taken"}


def test_a_customer_rejection_without_a_json_body_answers_422():
    store = BankStore()
    customer_api = fake_customer_api()
    customer_api.create.side_effect = CustomerApiException(status=400, body="<html>Bad Request</html>")
    client = TestClient(
        create_app(
            store,
            Onboarding(fake_scan_api(0), customer_api, store),
            Transfers(fake_transaction_api(), make_settings()),
            SignalsEvents(fake_signals_api()),
            "http://localhost:5173",
        )
    )

    response = client.post("/customers", json={"fullName": "New Person", "username": "bob", "password": "x"})

    assert response.status_code == 422
    assert response.json()["error"] == "rejected"


def test_a_transfer_rejection_without_a_json_body_answers_422():
    transaction_api = fake_transaction_api()
    transaction_api.create.side_effect = TransactionApiException(status=400, body="<html>Bad Request</html>")
    store = BankStore()
    make_customer(store)
    client = TestClient(
        create_app(
            store,
            Onboarding(fake_scan_api(0), fake_customer_api(), store),
            Transfers(transaction_api, make_settings()),
            SignalsEvents(fake_signals_api()),
            "http://localhost:5173",
        )
    )
    token = client.post("/login", json={"username": "alice", "password": "secret"}).json()["token"]

    response = client.post("/transfers", json=TRANSFER_BODY, headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 422
    assert response.json()["error"] == "rejected"


def test_an_unknown_currency_answers_422():
    client = make_client(fake_signals_api())
    token = login(client).json()["token"]

    response = client.post(
        "/transfers", json={**TRANSFER_BODY, "currency": "ZZZ"}, headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 422
    assert response.json()["error"] == "invalid_currency"


def test_the_signals_client_does_not_retry_connect_errors(monkeypatch):
    clients = []
    monkeypatch.setattr(bank.app, "SignalsApi", lambda client: clients.append(client))

    bank.app.build_app()

    assert clients[0].configuration.retries is False
