"""Spoken sentences and notification texts. Pure Python."""
from __future__ import annotations

from datetime import datetime

from .const import (
    STATUS_AVAILABLE_FOR_PICKUP,
    STATUS_DELIVERED,
    STATUS_EXCEPTION,
    STATUS_INFO_RECEIVED,
    STATUS_IN_TRANSIT,
    STATUS_NOT_FOUND,
    STATUS_OUT_FOR_DELIVERY,
)
from .packages import Change, Package


def describe(pkg: Package, say_names: bool) -> str:
    """'your new headphones', 'a UPS package' or 'a package'."""
    if say_names and pkg.name:
        return pkg.name
    if pkg.carrier:
        # "an Amazon package", but "a UPS package": capitals are read out letter by letter
        article = "an" if pkg.carrier[:1] in "AEIOU" and not pkg.carrier.isupper() else "a"
        return f"{article} {pkg.carrier} package"
    return "a package"


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def change_sentence(change: Change, say_names: bool) -> str:
    """What to say when one package moves, in the way Alexa announces deliveries."""
    what = describe(change.package, say_names)
    if change.new_status == STATUS_DELIVERED:
        return f"Your delivery has arrived. {_cap(what)} was delivered."
    if change.new_status == STATUS_OUT_FOR_DELIVERY:
        return f"{_cap(what)} is out for delivery and should arrive today."
    if change.new_status == STATUS_AVAILABLE_FOR_PICKUP:
        return f"{_cap(what)} is ready for pickup."
    if change.new_status == STATUS_EXCEPTION:
        return f"There is a problem with the delivery of {what}."
    if change.new_status in (STATUS_INFO_RECEIVED, STATUS_IN_TRANSIT):
        return f"{_cap(what)} is on the way."
    return f"{_cap(what)} is being tracked."


def join_sentences(sentences: list[str]) -> str:
    return " ".join(s.strip() for s in sentences if s.strip())


def _count(n: int, word: str) -> str:
    return f"{'one' if n == 1 else n} {word}{'' if n == 1 else 's'}"


def summary_sentence(packages: list[Package], say_names: bool, today: datetime) -> str:
    """'What's arriving?' answer: out for delivery, delivered today, pickup, on the way, problems."""
    out = [p for p in packages if p.status == STATUS_OUT_FOR_DELIVERY]
    pickup = [p for p in packages if p.status == STATUS_AVAILABLE_FOR_PICKUP]
    moving = [p for p in packages if p.status in (STATUS_INFO_RECEIVED, STATUS_IN_TRANSIT)]
    waiting = [p for p in packages if p.status == STATUS_NOT_FOUND]
    problems = [p for p in packages if p.status == STATUS_EXCEPTION]
    delivered = [
        p for p in packages
        if p.status == STATUS_DELIVERED and p.delivered_at
        and datetime.fromisoformat(p.delivered_at).astimezone(today.tzinfo).date() == today.date()
    ]
    names = lambda items, n=4: ", ".join(describe(p, say_names) for p in items[:n])  # noqa: E731
    parts = []
    if out:
        parts.append(f"{_cap(_count(len(out), 'package'))} out for delivery today: {names(out)}.")
    if delivered:
        parts.append(f"{_cap(_count(len(delivered), 'package'))} delivered today: {names(delivered)}.")
    if pickup:
        parts.append(f"{_cap(_count(len(pickup), 'package'))} ready for pickup: {names(pickup)}.")
    if moving:
        parts.append(f"{_cap(_count(len(moving), 'package'))} on the way.")
    if waiting:
        parts.append(f"{_cap(_count(len(waiting), 'package'))} waiting for the carrier.")
    if problems:
        parts.append(f"{_cap(_count(len(problems), 'delivery'))} with a problem: {names(problems, 3)}.")
    if not parts:
        return "You have no packages on the way."
    return join_sentences(parts)


def notification_title(change: Change) -> str:
    return {
        STATUS_DELIVERED: "Package delivered",
        STATUS_OUT_FOR_DELIVERY: "Out for delivery",
        STATUS_AVAILABLE_FOR_PICKUP: "Ready for pickup",
        STATUS_EXCEPTION: "Delivery problem",
        STATUS_NOT_FOUND: "Now tracking",
    }.get(change.new_status, "Package on the way")


def tracking_link(pkg: Package) -> str:
    """Where tapping a notification goes: the package on 17TRACK."""
    return f"https://t.17track.net/en#nums={pkg.tracking_number}"
