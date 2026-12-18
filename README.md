# complead Python examples

A small bank API written with FastAPI (Python 3.15) that shows how a backend uses the complead Python SDKs in three flows:

1. **Screening** a new customer's name at onboarding, and registering the customer in complead.
2. **Sending a transaction** for monitoring and acting on its decision.
3. **Sending Signals server events** (`account_created`, `login_success`, `login_failed`, `logout`).

The API SDKs are in **preview** (`0.1.0rc7`, the PyPI form of `0.1.0-preview.7`); names and signatures can still change. Customers, sessions and transfers live in memory, and the password check is a stand-in for your own authentication. Nothing here is production code: it shows library usage.

## Prerequisites

- Python 3.15
- A complead API user with OAuth client credentials (client id and secret)
- A transaction rule set key, and the `source` and `channel` ids of your organization (call `General/Transaction/Metadata`)

## Install and run

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[test]"

export COMPLEAD_CLIENT_ID=<your-client-id>
export COMPLEAD_CLIENT_SECRET=<your-client-secret>
export COMPLEAD_RULE_SET_KEY=<your-rule-set-key>
export COMPLEAD_TRANSACTION_SOURCE=<source-id>
export COMPLEAD_TRANSACTION_CHANNEL=<channel-id>

uvicorn bank.app:app --port 5000
```

The app stops at startup and names the variable when a required one is missing. `python -m bank.app` does the same and reads `PORT` (default 5000).

Run the tests with `pytest`. They replace the SDK API classes with fakes and never call complead.

### complead settings

| Variable | Used for |
|---|---|
| `COMPLEAD_CLIENT_ID`, `COMPLEAD_CLIENT_SECRET` | OAuth client credentials of an API user |
| `COMPLEAD_RULE_SET_KEY` | `triggeredRuleSetKey` of the transactions |
| `COMPLEAD_TRANSACTION_SOURCE`, `COMPLEAD_TRANSACTION_CHANNEL` | The `source` and `channel` ids of your organization |
| `COMPLEAD_API_BASE_URL` | Optional. Default `https://api.complead.ai`; for the sandbox, the API host complead support sends you with your sandbox API user. The OAuth token URL is `<api base>/oauth/token`, also for Signals. |
| `COMPLEAD_SIGNALS_BASE_URL` | Optional. Default `https://signals.complead.ai`, EU `https://signals-eu.complead.ai`, sandbox `https://sandbox-signals.complead.ai` |

### Bank settings

| Variable | Used for |
|---|---|
| `PORT` | Port for `python -m bank.app`. Default `5000` |
| `BANK_ALLOWED_ORIGIN` | The one origin allowed by CORS. Default `http://localhost:5173` |

## Endpoints

| Method, path | Request | Success | Errors |
|---|---|---|---|
| `POST /customers` | `{ fullName, username, password, birthDate?, nationality? }`, header `X-Session-Id` (optional) | `201 { customerNumber, status, screeningReference, riskLevelId }` (`status` is `active` or `in_review`) | `409 username_taken`; complead 400 -> `422 { error, message }`; complead unavailable -> `503 complead_unavailable` |
| `POST /login` | `{ username, password }`, header `X-Session-Id` | `200 { token, customerNumber }` | `401 invalid_credentials` |
| `POST /logout` | `Authorization: Bearer <token>`, `X-Session-Id` | `204` | `401` |
| `POST /transfers` | `Authorization: Bearer <token>`, `X-Session-Id`; `{ toIban, toName, amount, currency }` | `200 { transferId, status, triggeredAlarm, totalScore }` (`status` is `approved`, `in_review`, `held` or `blocked`) | `401`; `422`; `503` |

## The flows

| Flow | File | What it does |
|---|---|---|
| Onboarding | [`bank/onboarding.py`](bank/onboarding.py) | `ScanApi.scan_name` (Individual, the bank's customer number as `out_reference_number`), then `CustomerApi.create` to get the `customer_guid`. Any match (`total_profile_count > 0`) stores the customer as `in_review`. |
| Transfers | [`bank/transfers.py`](bank/transfers.py) | `TransactionApi.create` with the transfer id as `transaction_id`, the session id, the originator and the rule set. `decision` (Approve, Review, Hold, Block) becomes the transfer status. |
| Signals events | [`bank/signals_events.py`](bank/signals_events.py) | `SignalsApi.send_server_event` with a new `event_id`, `ts` in UTC, the caller's IP and User-Agent. |
| Endpoints, errors | [`bank/app.py`](bank/app.py) | Routes, bearer token check, mapping of complead errors to the table above. |

Rules the examples follow:

- **No blind retry** of a call that creates a record or spends credits. After a timeout or network error of `create`, the backend reads the record first (`TransactionApi.get` by transfer id, `CustomerApi.get` by customer number) and sends it again only when complead answers 404 (`TXN1009` for a transaction). Screening is never repeated.
- **A 400 is a business error**: the `errorCode` and `errorMessage` of the `ApiException` body are returned as `422`, nothing is retried. Any other complead failure answers `503`.
- **Signals never blocks a request.** The call itself waits at most 2 seconds (the first call also fetches the OAuth token from the API host, which has its own timeout); a failure is logged and the login or transfer goes on. A request without `X-Session-Id` skips the event.
- `login_failed` carries `customerGuid` and `customerNumber` only when the username exists, because the API refuses a GUID it does not know.
- The client IP sent as `endUserIp` is the address uvicorn sees. Behind a proxy or load balancer start uvicorn with `--proxy-headers` and `--forwarded-allow-ips=<your proxy address>` so it is the customer's address. IPv4-mapped IPv6 addresses (`::ffff:1.2.3.4`) are sent as IPv4.

## Documentation

- SDKs: https://docs.complead.ai/sdks/
- Check a transaction: https://docs.complead.ai/check-a-transaction/
- Signals backend: https://docs.complead.ai/signals-backend/
- Create a customer: https://docs.complead.ai/create-a-customer/

## Other examples

- [complead-dotnet-examples](https://github.com/compleadai/complead-dotnet-examples)
- [complead-node-examples](https://github.com/compleadai/complead-node-examples)
- [complead-java-examples](https://github.com/compleadai/complead-java-examples)
- [complead-python-examples](https://github.com/compleadai/complead-python-examples)
- [complead-signals-web-examples](https://github.com/compleadai/complead-signals-web-examples)
- [complead-signals-android-examples](https://github.com/compleadai/complead-signals-android-examples)

## License

Apache-2.0, see [LICENSE](LICENSE).
