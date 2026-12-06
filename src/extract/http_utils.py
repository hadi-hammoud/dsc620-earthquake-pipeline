"""Polite HTTP requests shared by the two extractors."""
import logging
import time

import requests

from src import config

log = logging.getLogger(__name__)

# Status codes that are worth trying again: rate limit and server errors
RETRY_STATUS_CODES = {429, 500, 502, 503, 504}


def make_session():
    """Create a session that sends an honest User-Agent with every request."""
    session = requests.Session()
    session.headers["User-Agent"] = config.USER_AGENT
    return session


def wait_time(response, attempt):
    """Seconds to wait before the next try.

    If the server sends a Retry-After header we follow it, otherwise we wait
    1, 2, 4 seconds and so on (exponential backoff).
    """
    retry_after = response.headers.get("Retry-After") if response is not None else None
    if retry_after and retry_after.isdigit():
        return int(retry_after)
    return 2 ** (attempt - 1)


def get_with_retry(session, url, params=None, max_retries=config.MAX_RETRIES,
                   pause=config.REQUEST_PAUSE_SECONDS):
    """Send a GET request and return the response.

    Network errors and the answers 429, 500, 502, 503 and 504 are tried up to
    max_retries times in all.
    Any other error (for example 400 Bad Request) is raised at once because
    trying again would give the same answer. After a good answer we wait
    `pause` seconds so we never send requests back to back.
    """
    for attempt in range(1, max_retries + 1):
        try:
            response = session.get(url, params=params,
                                   timeout=config.REQUEST_TIMEOUT_SECONDS)
        except (requests.ConnectionError, requests.Timeout) as error:
            if attempt == max_retries:
                raise
            seconds = wait_time(None, attempt)
            log.warning("Network error on %s (%s). Try %d failed, waiting %d s",
                        url, error, attempt, seconds)
            time.sleep(seconds)
            continue

        if response.status_code in RETRY_STATUS_CODES and attempt < max_retries:
            seconds = wait_time(response, attempt)
            log.warning("HTTP %d on %s. Try %d failed, waiting %d s",
                        response.status_code, url, attempt, seconds)
            time.sleep(seconds)
            continue

        response.raise_for_status()
        time.sleep(pause)
        return response
