import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    client_id: str
    client_secret: str
    rule_set_key: str
    transaction_source: int
    transaction_channel: int
    api_base_url: str
    signals_base_url: str

    @staticmethod
    def from_env() -> "Settings":
        return Settings(
            client_id=_required("COMPLEAD_CLIENT_ID"),
            client_secret=_required("COMPLEAD_CLIENT_SECRET"),
            rule_set_key=_required("COMPLEAD_RULE_SET_KEY"),
            transaction_source=int(_required("COMPLEAD_TRANSACTION_SOURCE")),
            transaction_channel=int(_required("COMPLEAD_TRANSACTION_CHANNEL")),
            api_base_url=os.environ.get("COMPLEAD_API_BASE_URL", "https://api.complead.ai").rstrip("/"),
            signals_base_url=os.environ.get("COMPLEAD_SIGNALS_BASE_URL", "https://signals.complead.ai").rstrip("/"),
        )


def _required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Missing environment variable {name}")
    return value
