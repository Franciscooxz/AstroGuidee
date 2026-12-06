"""Evita enviar respuestas, cookies y datos de cuenta al monitor externo."""

from urllib.parse import urlsplit, urlunsplit


def scrub_event(event, hint):
    event.pop("user", None)
    event.pop("breadcrumbs", None)
    event.pop("extra", None)
    request = event.get("request", {})
    url = urlsplit(request.get("url", ""))
    event["request"] = {
        "method": request.get("method"),
        "url": urlunsplit((url.scheme, url.netloc, "/", "", "")),
    }
    return event
