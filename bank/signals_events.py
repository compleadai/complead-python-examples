import logging
import uuid
from datetime import datetime, timezone

from complead_signals import ServerEventRequest, SignalsApi
from fastapi import Request

from bank.bank_store import Customer

REQUEST_TIMEOUT = 2.0

logger = logging.getLogger(__name__)


class SignalsEvents:
    def __init__(self, signals_api: SignalsApi) -> None:
        self._signals_api = signals_api

    def send(self, event_type: str, session_id: str | None, customer: Customer | None, request: Request) -> None:
        if not session_id:
            logger.info("No X-Session-Id on the request: Signals event %s skipped", event_type)
            return
        try:
            self._signals_api.send_server_event(
                ServerEventRequest(
                    event_id=uuid.uuid4(),
                    session_id=session_id,
                    type=event_type,
                    ts=datetime.now(timezone.utc),
                    customer_guid=customer.customer_guid if customer is not None and event_type != "logout" else None,
                    customer_number=customer.customer_number if customer is not None else None,
                    end_user_ip=request.client.host.removeprefix("::ffff:"),
                    user_agent=request.headers.get("user-agent"),
                ),
                _request_timeout=REQUEST_TIMEOUT,
            )
        except Exception:
            logger.exception("Signals event %s failed", event_type)
