"""Sentry setup. Every envelope is copied to disk; with SENTRY_DSN set it is also sent to Sentry."""
import json, os

import sentry_sdk
from sentry_sdk.transport import HttpTransport


def init(environment, path):
    live = bool(os.environ.get("SENTRY_DSN"))
    lost = []

    class Tee(HttpTransport):
        def capture_envelope(self, envelope):
            with open(path, "a") as f:
                for item in envelope.items:
                    if item.type == "span":
                        for s in item.payload.json["items"]:
                            f.write(json.dumps(s) + "\n")
            if live:
                super().capture_envelope(envelope)

        def record_lost_event(self, reason, *args, **kw):
            lost.append(reason)
            super().record_lost_event(reason, *args, **kw)

    # With no DSN the SDK records nothing, so give it a dummy one and never send.
    sentry_sdk.init(dsn=os.environ.get("SENTRY_DSN") or "https://local@o0.ingest.sentry.io/0", traces_sample_rate=1.0, environment=environment, transport=Tee, server_name="footnought")
    return live, lost
