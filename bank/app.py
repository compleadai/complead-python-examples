import os

import uvicorn
from complead_customer_risk_assessment import ApiClient as CustomerApiClient
from complead_customer_risk_assessment import Configuration as CustomerConfiguration
from complead_customer_risk_assessment import CustomerApi
from complead_name_screening import ApiClient as ScanApiClient
from complead_name_screening import Configuration as ScanConfiguration
from complead_name_screening import ScanApi
from complead_signals import ApiClient as SignalsApiClient
from complead_signals import Configuration as SignalsConfiguration
from complead_signals import SignalsApi
from complead_transaction_fraud_monitoring import ApiClient as TransactionApiClient
from complead_transaction_fraud_monitoring import Configuration as TransactionConfiguration
from complead_transaction_fraud_monitoring import TransactionApi
from fastapi import FastAPI, Header, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from bank.bank_store import BankStore, Customer, verify_password
from bank.onboarding import NewCustomer, Onboarding
from bank.settings import Settings
from bank.signals_events import SignalsEvents
from bank.transfers import NewTransfer, Transfers


class CustomerBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    full_name: str = Field(alias="fullName")
    username: str
    password: str
    birth_date: str | None = Field(default=None, alias="birthDate")
    nationality: str | None = None


class LoginBody(BaseModel):
    username: str
    password: str


class TransferBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    to_iban: str = Field(alias="toIban")
    to_name: str = Field(alias="toName")
    amount: float
    currency: str


def create_app(
    store: BankStore,
    onboarding: Onboarding,
    transfers: Transfers,
    signals_events: SignalsEvents,
    allowed_origin: str,
) -> FastAPI:
    app = FastAPI()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[allowed_origin],
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "Authorization", "X-Session-Id"],
    )

    def authenticate(authorization: str | None) -> tuple[str, Customer] | None:
        if not authorization or not authorization.startswith("Bearer "):
            return None
        token = authorization.removeprefix("Bearer ")
        customer = store.find_session_customer(token)
        return (token, customer) if customer is not None else None

    def unauthorized() -> JSONResponse:
        return JSONResponse(status_code=401, content={"error": "unauthorized"})

    def complead_error(error: str, message: str | None) -> JSONResponse:
        if error == "complead_unavailable":
            return JSONResponse(status_code=503, content={"error": error})
        return JSONResponse(status_code=422, content={"error": error, "message": message})

    # The SDK clients are synchronous, so the endpoints are plain functions that FastAPI runs in a worker thread.
    @app.post("/customers")
    def create_customer(
        body: CustomerBody, request: Request, x_session_id: str | None = Header(default=None)
    ) -> JSONResponse:
        result = onboarding.register(
            NewCustomer(body.full_name, body.username, body.password, body.birth_date, body.nationality)
        )
        if result.error == "username_taken":
            return JSONResponse(status_code=409, content={"error": "username_taken"})
        if result.error is not None:
            return complead_error(result.error, result.message)

        signals_events.send("account_created", x_session_id, result.customer, request)
        return JSONResponse(
            status_code=201,
            content={
                "customerNumber": result.customer.customer_number,
                "status": result.customer.status,
                "screeningReference": result.customer.screening_reference,
                "riskLevelId": result.customer.risk_level_id,
            },
        )

    @app.post("/login")
    def login(body: LoginBody, request: Request, x_session_id: str | None = Header(default=None)) -> JSONResponse:
        customer = store.find_customer(body.username)
        if customer is None or not verify_password(body.password, customer.password_hash):
            signals_events.send("login_failed", x_session_id, customer, request)
            return JSONResponse(status_code=401, content={"error": "invalid_credentials"})

        signals_events.send("login_success", x_session_id, customer, request)
        return JSONResponse(content={"token": store.open_session(customer), "customerNumber": customer.customer_number})

    @app.post("/logout")
    def logout(
        request: Request,
        authorization: str | None = Header(default=None),
        x_session_id: str | None = Header(default=None),
    ) -> Response:
        session = authenticate(authorization)
        if session is None:
            return unauthorized()

        token, customer = session
        store.close_session(token)
        signals_events.send("logout", x_session_id, customer, request)
        return Response(status_code=204)

    @app.post("/transfers")
    def create_transfer(
        body: TransferBody,
        authorization: str | None = Header(default=None),
        x_session_id: str | None = Header(default=None),
    ) -> JSONResponse:
        session = authenticate(authorization)
        if session is None:
            return unauthorized()

        result = transfers.send(
            session[1], NewTransfer(body.to_iban, body.to_name, body.amount, body.currency), x_session_id
        )
        if result.error is not None:
            return complead_error(result.error, result.message)

        return JSONResponse(
            content={
                "transferId": result.transfer_id,
                "status": result.status,
                "triggeredAlarm": result.triggered_alarm,
                "totalScore": result.total_score,
            }
        )

    return app


def build_app() -> FastAPI:
    settings = Settings.from_env()
    token_url = f"{settings.api_base_url}/oauth/token"

    def configuration(configuration_type, host, **options):
        return configuration_type(
            host=host,
            client_id=settings.client_id,
            client_secret=settings.client_secret,
            token_url=token_url,
            **options,
        )

    scan_api = ScanApi(ScanApiClient(configuration(ScanConfiguration, settings.api_base_url)))
    customer_api = CustomerApi(CustomerApiClient(configuration(CustomerConfiguration, settings.api_base_url)))
    transaction_api = TransactionApi(
        TransactionApiClient(configuration(TransactionConfiguration, settings.api_base_url))
    )
    # Without retries=False urllib3 retries a connect error, which would stretch the 2 second Signals bound.
    signals_api = SignalsApi(
        SignalsApiClient(configuration(SignalsConfiguration, settings.signals_base_url, retries=False))
    )

    store = BankStore()
    return create_app(
        store,
        Onboarding(scan_api, customer_api, store),
        Transfers(transaction_api, settings),
        SignalsEvents(signals_api),
        os.environ.get("BANK_ALLOWED_ORIGIN", "http://localhost:5173"),
    )


app = build_app()

if __name__ == "__main__":
    uvicorn.run(app, port=int(os.environ.get("PORT", "5000")))
