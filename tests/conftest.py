import os

# bank.app builds the real app on import, which reads the settings.
os.environ.setdefault("COMPLEAD_CLIENT_ID", "test-client-id")
os.environ.setdefault("COMPLEAD_CLIENT_SECRET", "test-client-secret")
os.environ.setdefault("COMPLEAD_RULE_SET_KEY", "00000000-0000-0000-0000-000000000001")
os.environ.setdefault("COMPLEAD_TRANSACTION_SOURCE", "1")
os.environ.setdefault("COMPLEAD_TRANSACTION_CHANNEL", "2")
