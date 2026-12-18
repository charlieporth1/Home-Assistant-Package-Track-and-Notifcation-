"""Find tracking numbers in forwarded shipping emails. Pure Python, no Home Assistant imports.

A number is taken only when something vouches for it, so order numbers, phone numbers and prices
are not sent to 17TRACK (each number registered uses up 17TRACK quota):
  1. a link to a carrier or tracking site that carries the number,
  2. a label such as "Tracking number: …",
  3. a shape few other numbers have: UPS 1Z…, Amazon TBA…, and, when their check digit is right,
     USPS 92…/93…/94…/95… and international post (AB123456785US).
FedEx, DHL and other all-digit numbers look like order numbers, so they need 1 or 2.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import email
from email.header import decode_header, make_header
from email.message import Message
from email.utils import getaddresses, parseaddr
import html
import re
from urllib.parse import parse_qs, unquote, urlparse

MAX_NUMBERS_PER_EMAIL = 5
NAME_WORDS = 6


@dataclass
class ShippingEmail:
    """What one email says."""

    numbers: list[str]
    name: str | None
    subject: str
    store: str | None
    # Every address that sent or forwarded it, for the "only accept mail from" option.
    senders: set[str] = field(default_factory=set)
    message_id: str | None = None


# --- check digits --------------------------------------------------------------------------

def _mod10_ok(digits: str) -> bool:
    """USPS Intelligent Mail package barcodes (and FedEx Ground 96…): weights 3,1 from the right."""
    body, check = digits[:-1], int(digits[-1])
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return (10 - total % 10) % 10 == check


def _s10_ok(number: str) -> bool:
    """International post (UPU S10): AB 12345678 5 US."""
    digits = number[2:10]
    total = sum(int(d) * w for d, w in zip(digits, (8, 6, 4, 2, 3, 5, 9, 7)))
    check = 11 - total % 11
    check = {10: 0, 11: 5}.get(check, check)
    return check == int(number[10])


_SHAPES: list[tuple[re.Pattern[str], object]] = [
    (re.compile(r"\b1Z[0-9A-Z]{16}\b"), None),  # UPS: the 1Z shape is distinctive enough
    (re.compile(r"\b(?:420\d{5}(?:\d{4})?)?(9[2-5]\d{18,20})\b"), _mod10_ok),
    (re.compile(r"\b[A-Z]{2}\d{9}[A-Z]{2}\b"), _s10_ok),
    (re.compile(r"\bTBA\d{12}\b"), None),
]

# "Tracking number: 1Z…", "Tracking #: 9400 1000 …", "AWB 1234567890"
_LABEL = re.compile(
    r"(?i:tracking(?:\s+(?:number|no\.?|num|#|id|code))?|waybill(?:\s+number)?|awb)\s*(?:is)?\s*[:#]?\s*"
    r"([A-Z0-9]{2,}(?:[ -]?\d{2,})*)")

_TRACKING_HOSTS = ("ups.com", "usps.com", "fedex.com", "dhl.", "ontrac.com", "lasership.com",
                   "canadapost", "royalmail", "parcelforce", "purolator", "amazon.", "17track.net",
                   "aftership.com", "narvar.com", "parcelsapp.com", "route.com", "wismo", "trackingmore",
                   "shipup", "parcelpanel", "auspost.com", "laposte", "dpd.", "gls-", "hermes", "evri.com",
                   "yanwen", "cainiao", "postnl", "uniuni", "veho", "gofo")
_URL_PARAMS = ("tracknum", "tracknumbers", "tracknumber", "tlabels", "trknbr", "tracking_number",
               "tracking_numbers", "trackingnumber", "trackingnumbers", "tracking", "tracking_id",
               "trackingid", "awb", "nums", "num", "track", "id", "shipmentid", "barcode")
_URL_RE = re.compile(r"https?://[^\s\"'<>)\]]+", re.I)


def _plausible(value: str) -> str | None:
    number = re.sub(r"[\s-]", "", value).upper()
    if re.fullmatch(r"[0-9A-Z]{8,34}", number) and re.search(r"\d{6}", number):
        return number
    return None


def _strip_usps_routing(number: str) -> str:
    """USPS barcodes can start with 420 + the ZIP code; 17TRACK wants the number after it."""
    match = re.fullmatch(r"420\d{5}(?:\d{4})?(9[2-5]\d{18,20})", number)
    return match.group(1) if match else number


def numbers_in_urls(text: str) -> list[str]:
    found: list[str] = []
    for url in _URL_RE.findall(text):
        for candidate in (url, unquote(html.unescape(url))):
            parsed = urlparse(candidate)
            host = parsed.netloc.lower()
            if not any(h in host for h in _TRACKING_HOSTS):
                # Click-tracking links wrap the real one; look inside them too.
                inner = re.search(r"https?://\S+", parsed.query)
                if inner and inner.group(0) != candidate:
                    found += numbers_in_urls(inner.group(0))
                continue
            query = {k.lower(): v for k, v in parse_qs(parsed.query).items()}
            for param in _URL_PARAMS:
                for value in query.get(param, []):
                    for piece in re.split(r"[,;| ]", value):
                        number = _plausible(piece)
                        if number:
                            found.append(_strip_usps_routing(number))
            tail = _plausible(parsed.path.rstrip("/").rsplit("/", 1)[-1])
            if tail and re.search(r"\d{8}", tail) and "track" in (parsed.path + host).lower():
                found.append(_strip_usps_routing(tail))
    return found


def find_numbers(text: str) -> list[str]:
    """Tracking numbers in the text, most trusted first, without repeats."""
    found = numbers_in_urls(text)
    for match in _LABEL.finditer(text):
        number = _plausible(match.group(1))
        if number:
            found.append(_strip_usps_routing(number))
    for pattern, check in _SHAPES:
        for match in pattern.finditer(text):
            number = match.group(1) if match.groups() else match.group(0)
            if check is None or check(number):
                found.append(number)
    out: list[str] = []
    for number in found:
        if number not in out:
            out.append(number)
    return out[:MAX_NUMBERS_PER_EMAIL]


# --- the email --------------------------------------------------------------------------------

def _decode(value: str | None) -> str:
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value)))
    except (UnicodeDecodeError, LookupError, ValueError):
        return value


def html_to_text(markup: str) -> str:
    """Rough text from HTML, keeping line breaks and link targets."""
    markup = re.sub(r"(?is)<(script|style|head)[^>]*>.*?</\1>", " ", markup)
    markup = re.sub(r"(?is)<a\s[^>]*href=[\"']([^\"']+)[\"'][^>]*>", r" \1 ", markup)
    markup = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d|table)>", "\n", markup)
    markup = re.sub(r"(?i)</t[dh]>", " ", markup)
    markup = re.sub(r"(?s)<[^>]+>", " ", markup)
    text = html.unescape(markup)
    text = re.sub(r"[ \t\u00a0\u200c\u200b]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def body_text(msg: Message) -> str:
    """Text of an email: its text and HTML parts (HTML carries the tracking links), and forwarded
    emails attached whole, as Outlook sends them."""
    out: list[str] = []
    for part in msg.walk() if msg.is_multipart() else [msg]:
        ctype = part.get_content_type()
        if ctype == "message/rfc822":
            for inner in part.get_payload() or []:
                if isinstance(inner, Message):
                    out.append(f"From: {_decode(inner.get('From'))}\nSubject: {_decode(inner.get('Subject'))}")
            continue
        if part.get_content_maintype() == "multipart" or (part.get_filename() and ctype not in ("text/plain", "text/html")):
            continue
        try:
            payload = part.get_payload(decode=True)
            if payload is None:
                continue
            text = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
        except (LookupError, AttributeError):
            continue
        if ctype == "text/plain":
            out.append(text)
        elif ctype == "text/html":
            out.append(html_to_text(text))
    return "\n".join(out)


_CARRIER_NAMES = {"ups", "usps", "fedex", "dhl", "ontrac", "lasership", "canada post", "royal mail",
                  "informed delivery", "united states postal service", "17track", "aftership", "narvar",
                  "route", "evri", "dpd", "purolator", "australia post"}
_FORWARD_PREFIX = re.compile(r"^\s*((fwd?|fw|tr|wg|rv|enc)\s*:\s*)+", re.I)
_FORWARDED_FROM = re.compile(r"(?im)^[ >*]*(?:from|von|de|da)\s*:\s*\**\s*(.+?)\s*$")


def clean_store(name: str | None) -> str | None:
    """A store name from a sender name: "Allbirds Customer Service" -> "Allbirds"."""
    if not name:
        return None
    name = re.sub(r"\s*<[^>]*>\s*", "", name)
    name = re.sub(r"\s*\b(customer (service|care)|support|orders?|shipping|shipment[- ]tracking|"
                  r"notifications?|no-?reply|team|updates?)\s*$", "", name, flags=re.I)
    name = name.strip(" \"'-|.")
    return name or None


def _store_from_address(address: str) -> str | None:
    domain = address.rsplit("@", 1)[-1].lower().split(".")
    if len(domain) < 2:
        return None
    word = domain[-3] if len(domain) >= 3 and domain[-2] in ("co", "com") else domain[-2]
    if word in ("gmail", "outlook", "hotmail", "yahoo", "icloud", "me", "aol", "proton", "protonmail", "live"):
        return None
    return word.title()


def _store_in_text(text: str) -> str | None:
    """'Your order from Allbirds is out for delivery' -> 'Allbirds'."""
    match = re.search(r"\b(?:from|by)\s+([A-Z0-9][\w&'’.\- ]{1,40}?)(?=\s+(?:is|has|was|will|are|have|should)\b|[.,!:]|$)",
                      text)
    return match.group(1).strip() if match else None


def _item_in_subject(subject: str) -> str | None:
    """Amazon-style subjects quote the item: Shipped: "Sony WH-1000XM5 Wireless Headphones…" and 1 more item."""
    match = re.search(r"[\"“]([^\"”]{3,120})[\"”]", subject)
    if not match:
        return None
    words = re.sub(r"[.…]+$", "", match.group(1).strip()).split()
    return " ".join(words[:NAME_WORDS]).rstrip(",;:-") or None


def parse_shipping_email(raw: bytes) -> ShippingEmail | None:
    """Tracking numbers and a name from one raw email, or None when it holds no tracking number."""
    msg = email.message_from_bytes(raw)
    subject = _FORWARD_PREFIX.sub("", _decode(msg.get("Subject"))).strip()
    body = body_text(msg)
    numbers = find_numbers(subject + "\n" + body)
    if not numbers:
        return None

    senders = {addr.lower() for _, addr in getaddresses(
        [_decode(msg.get(h)) for h in ("From", "Sender", "Resent-From", "X-Forwarded-For", "X-Original-From")
         if msg.get(h)]) if "@" in addr}

    # The store: the original sender of a forwarded email, else the sender of this one.
    outer_name, outer_addr = parseaddr(_decode(msg.get("From")))
    forwarded = _FORWARDED_FROM.search(body)
    if forwarded:
        name, addr = parseaddr(forwarded.group(1))
        store = clean_store(name) or (_store_from_address(addr) if "@" in addr else clean_store(forwarded.group(1)))
    else:
        store = clean_store(outer_name) or _store_from_address(outer_addr)
    if store and store.lower() in _CARRIER_NAMES:
        store = _store_in_text(subject) or _store_in_text(body[:1000])
        if store and store.lower() in _CARRIER_NAMES:
            store = None

    item = _item_in_subject(subject)
    name = item or (f"Package from {store}" if store else None)
    return ShippingEmail(numbers=numbers, name=name[:80] if name else None, subject=subject[:200],
                         store=store, senders=senders, message_id=(msg.get("Message-ID") or "").strip() or None)


def sender_allowed(found: ShippingEmail, allowed: list[str]) -> bool:
    """True when no list is set, or one of the email's senders or forwarders is on it.

    An entry can be an address (me@example.com) or a whole domain (@example.com)."""
    rules = [a.strip().lower() for a in allowed if a and a.strip()]
    if not rules:
        return True
    for addr in found.senders:
        for rule in rules:
            if addr == rule or (rule.startswith("@") and addr.endswith(rule)):
                return True
    return False
