from dataclasses import dataclass
from datetime import datetime

import urllib3
from complead_customer_risk_assessment import (
    ApiException as CustomerApiException,
    CustomerApi,
    CustomerRequest,
    CustomerTypeEnum,
)
from complead_name_screening import (
    ApiException as ScanApiException,
    NameSearchTypeEnum,
    ScanApi,
)

from bank.bank_store import BankStore, Customer, hash_password
from bank.complead_errors import error_of

REQUEST_TIMEOUT = 15.0


@dataclass
class NewCustomer:
    full_name: str
    username: str
    password: str
    birth_date: str | None = None
    nationality: str | None = None


@dataclass
class OnboardingResult:
    customer: Customer | None = None
    error: str | None = None
    message: str | None = None


class Onboarding:
    def __init__(self, scan_api: ScanApi, customer_api: CustomerApi, store: BankStore) -> None:
        self._scan_api = scan_api
        self._customer_api = customer_api
        self._store = store

    def register(self, new_customer: NewCustomer) -> OnboardingResult:
        if self._store.find_customer(new_customer.username) is not None:
            return OnboardingResult(error="username_taken")

        customer_number = self._store.next_customer_number()
        try:
            # Screening spends credits, so it is called once and never retried.
            scan = self._scan_api.scan_name(
                new_customer.full_name,
                NameSearchTypeEnum.Individual,
                out_reference_number=customer_number,
                birth_year=new_customer.birth_date[:4] if new_customer.birth_date else None,
                _request_timeout=REQUEST_TIMEOUT,
            ).result
            registered = self._create_customer(customer_number, new_customer).result
        except (ScanApiException, CustomerApiException) as exception:
            if exception.status == 400:
                code, message = error_of(exception)
                return OnboardingResult(error=code, message=message)
            return OnboardingResult(error="complead_unavailable")
        except (urllib3.exceptions.HTTPError, RuntimeError, ValueError):
            # RuntimeError and ValueError come from the SDK's token request (a rejected or non-JSON answer).
            return OnboardingResult(error="complead_unavailable")

        customer = Customer(
            customer_number=customer_number,
            customer_guid=registered.customer_guid,
            full_name=new_customer.full_name,
            username=new_customer.username,
            password_hash=hash_password(new_customer.password),
            status="in_review" if scan.total_profile_count > 0 else "active",
            risk_level_id=registered.risk_level_id.value if registered.risk_level_id is not None else None,
            screening_reference=scan.reference_number,
        )
        self._store.add_customer(customer)
        return OnboardingResult(customer=customer)

    def _create_customer(self, customer_number: str, new_customer: NewCustomer):
        request = CustomerRequest(
            customer_number=customer_number,
            customer_name=new_customer.full_name,
            customer_type_id=CustomerTypeEnum.Individual,
            nationality_iso_code=new_customer.nationality,
            customer_birth_date=datetime.fromisoformat(new_customer.birth_date) if new_customer.birth_date else None,
        )
        try:
            return self._customer_api.create(request, _request_timeout=REQUEST_TIMEOUT)
        except urllib3.exceptions.HTTPError:
            # The customer may have been stored before the timeout: read it before creating again.
            try:
                return self._customer_api.get(customer_number, _request_timeout=REQUEST_TIMEOUT)
            except CustomerApiException as exception:
                if exception.status != 404:
                    raise
                return self._customer_api.create(request, _request_timeout=REQUEST_TIMEOUT)
