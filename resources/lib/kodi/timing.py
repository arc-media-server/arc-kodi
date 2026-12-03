"""Small debug records that join browse requests to Kodi's card binding."""

from .log import log


def report_http(label, timings):
    if "sent_at_ms" not in timings:
        return
    log.debug("%s HTTP: sent_at_ms=%s received_at_ms=%s headers_ms=%s body_ms=%s json_ms=%s request_id=%s",
              label, timings["sent_at_ms"], timings.get("received_at_ms", "-"),
              timings.get("headers_ms", "-"), timings.get("body_ms", "-"),
              timings.get("json_ms", "-"), timings.get("request_id", "-"))
