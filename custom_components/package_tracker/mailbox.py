"""Read new emails from an IMAP mailbox. Blocking (Python's imaplib): run it in the executor.

The folder is opened read-only and bodies are fetched with BODY.PEEK, so nothing is marked read,
moved or deleted. Where it got to is remembered by IMAP UID, so every email is read once.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
import imaplib
import re
import socket
import ssl

TIMEOUT = 30
MAX_PER_CHECK = 50
MAX_BYTES = 2_000_000  # a shipping email is far smaller; this skips the rest of huge attachments
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


class MailboxError(Exception):
    """The mailbox could not be read."""


class MailboxAuthError(MailboxError):
    """The server refused the username or password."""


class MailboxFolderError(MailboxError):
    """The folder does not exist."""


@dataclass
class Fetched:
    uidvalidity: int
    last_uid: int
    messages: list[tuple[int, bytes]] = field(default_factory=list)


def _quote(folder: str) -> str:
    if re.fullmatch(r"[\w./-]+", folder):
        return folder
    return '"' + folder.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _imap_date(day: date) -> str:
    return f"{day.day:02d}-{_MONTHS[day.month - 1]}-{day.year}"


def _open(host: str, port: int, username: str, password: str, folder: str) -> imaplib.IMAP4:
    try:
        if int(port) == 143:
            conn = imaplib.IMAP4(host, 143, timeout=TIMEOUT)
            conn.starttls(ssl_context=ssl.create_default_context())
        else:
            conn = imaplib.IMAP4_SSL(host, int(port), ssl_context=ssl.create_default_context(), timeout=TIMEOUT)
    except (OSError, socket.timeout, imaplib.IMAP4.error, ssl.SSLError) as err:
        raise MailboxError(f"Cannot reach the mail server {host}:{port}: {err}") from err
    try:
        conn.login(username, password)
    except imaplib.IMAP4.error as err:
        _close(conn)
        raise MailboxAuthError(f"The mail server refused the login for {username}") from err
    except OSError as err:
        _close(conn)
        raise MailboxError(f"Lost the connection to {host}: {err}") from err
    try:
        typ, _ = conn.select(_quote(folder), readonly=True)
    except (imaplib.IMAP4.error, OSError) as err:
        _close(conn)
        raise MailboxFolderError(f"Cannot open the folder {folder}: {err}") from err
    if typ != "OK":
        _close(conn)
        raise MailboxFolderError(f"There is no folder called {folder}")
    return conn


def _close(conn: imaplib.IMAP4) -> None:
    try:
        conn.logout()
    except (imaplib.IMAP4.error, OSError):
        pass


def check_login(host: str, port: int, username: str, password: str, folder: str) -> None:
    """Raises a MailboxError when the mailbox cannot be read."""
    _close(_open(host, port, username, password, folder))


def _int(data) -> int:
    try:
        return int((data or [b"0"])[0] or 0)
    except (TypeError, ValueError):
        return 0


def fetch_new(host: str, port: int, username: str, password: str, folder: str,
              uidvalidity: int, last_uid: int, first_days: int = 7) -> Fetched:
    """Emails that arrived after last_uid. The first time (or when the server renumbered the folder),
    emails from the last first_days days."""
    conn = _open(host, port, username, password, folder)
    try:
        now_validity = _int(conn.response("UIDVALIDITY")[1])
        fresh = not last_uid or now_validity != uidvalidity
        if fresh:
            since = _imap_date(date.today() - timedelta(days=first_days))
            typ, data = conn.uid("SEARCH", None, "SINCE", since)
        else:
            typ, data = conn.uid("SEARCH", None, f"UID {last_uid + 1}:*")
        if typ != "OK":
            raise MailboxError("The mail server did not answer the search")
        uids = sorted(int(u) for u in (data[0] or b"").split())
        if not fresh:
            uids = [u for u in uids if u > last_uid]  # "n:*" always returns the newest email
        newest = max(uids, default=0 if fresh else last_uid)
        if fresh:
            typ, data = conn.status(_quote(folder), "(UIDNEXT)")
            match = re.search(rb"UIDNEXT (\d+)", data[0] or b"") if typ == "OK" and data else None
            if match:
                newest = max(newest, int(match.group(1)) - 1)
        messages: list[tuple[int, bytes]] = []
        for uid in uids[-MAX_PER_CHECK:]:
            typ, data = conn.uid("FETCH", str(uid), f"(BODY.PEEK[]<0.{MAX_BYTES}>)")
            raw = next((part[1] for part in data or [] if isinstance(part, tuple) and part[1]), None)
            if typ == "OK" and raw:
                messages.append((uid, raw))
        return Fetched(uidvalidity=now_validity, last_uid=newest, messages=messages)
    except (imaplib.IMAP4.error, OSError) as err:
        raise MailboxError(f"Reading {folder} failed: {err}") from err
    finally:
        _close(conn)
