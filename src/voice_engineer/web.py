"""What everything that uses the internet needs."""

import ssl

import certifi


def ssl_context() -> ssl.SSLContext:
    """The system certificates may be incomplete: Windows adds them on demand, and
    Python on macOS may have none.
    """
    context = ssl.create_default_context()
    context.load_verify_locations(certifi.where())
    return context
