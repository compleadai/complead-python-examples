import hashlib
import hmac
import os
import secrets
import uuid
from dataclasses import dataclass


@dataclass
class Customer:
    customer_number: str
    customer_guid: uuid.UUID | None
    full_name: str
    username: str
    password_hash: bytes
    status: str
    risk_level_id: int | None
    screening_reference: str | None


@dataclass
class Transfer:
    transfer_id: str
    customer_number: str
    status: str


# The bank's own authentication replaces this: scrypt keeps the example from storing plain passwords.
def hash_password(password: str) -> bytes:
    salt = os.urandom(16)
    return salt + hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def verify_password(password: str, password_hash: bytes) -> bool:
    salt = password_hash[:16]
    candidate = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return hmac.compare_digest(candidate, password_hash[16:])


class BankStore:
    def __init__(self) -> None:
        self._customers: dict[str, Customer] = {}
        self._sessions: dict[str, str] = {}
        self.transfers: dict[str, Transfer] = {}

    def add_customer(self, customer: Customer) -> None:
        self._customers[customer.username] = customer

    def find_customer(self, username: str) -> Customer | None:
        return self._customers.get(username)

    def next_customer_number(self) -> str:
        used = {customer.customer_number for customer in self._customers.values()}
        while True:
            number = f"CUST-{secrets.randbelow(10**6):06d}"
            if number not in used:
                return number

    def open_session(self, customer: Customer) -> str:
        token = secrets.token_hex(32)
        self._sessions[token] = customer.customer_number
        return token

    def find_session_customer(self, token: str) -> Customer | None:
        customer_number = self._sessions.get(token)
        for customer in self._customers.values():
            if customer.customer_number == customer_number:
                return customer
        return None

    def close_session(self, token: str) -> None:
        del self._sessions[token]
