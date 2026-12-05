from collections import Counter
from functools import lru_cache
from typing import TypedDict, Iterable, Callable
from math import log

from django.db import models as db

from .constants import Genders, money, Blades
from . import models
from . import errors


class Payout(TypedDict):
    position_change: int
    headship: bool
    value_change: int
    payout: int
    total_gain: int


def event_last_day(event_path: str = '') -> db.Max:
    """Finds the date of an event's last day, for annotating the event or a related model."""
    return db.Max(f'{event_path}days__date')


def ordered_events() -> db.QuerySet['models.Event']:
    """Lists events in reverse chronological order."""
    return models.Event.objects.annotate(last_day = event_last_day()).order_by('-last_day')


def has_all_seats(
    purchases: Iterable['models.Purchase'],
    expected_seats: Iterable['models.Seat'],
) -> bool:
    """Checks that a set of purchase objects has every seat filled exactly once."""

    seat_count = Counter(purchase.seat_id for purchase in purchases)
    seats_filled = [seat_count.get(seat.id, 0) for seat in expected_seats]

    if any(count > 1 for count in seats_filled):
        raise errors.DuplicateSeatError

    return all(seats_filled)


def crew_list_by_seat(
    purchases: Iterable['models.Purchase'],
    expected_seats: Iterable['models.Seat'],
) -> dict['models.Seat', 'models.Purchase | None']:
    """Creates a dictionary of seats and the associated purchases (if one exists)."""

    athlete_seats = {athlete.seat: athlete for athlete in purchases}
    return {seat: athlete_seats.get(seat) for seat in expected_seats}


def reverse_gender(gender: Genders) -> Genders:
    """Return opposite gender constant to that provided."""
    return {
        Genders.MEN: Genders.WOMEN,
        Genders.WOMEN: Genders.MEN,
    }[gender]


@lru_cache(maxsize = 20)
def _pricing_gradient(num_crews: int) -> Callable[[int], int]:
    """Returns a function to calculate the rounded pricing gradient at a bungline."""

    def fudge_factor(num_crews: int) -> float:
        """Calculates a fudge-factor to counter error caused by gradient rounding."""

        num_crews_1 = 61  # Women's Torpids
        fudge_1 = 1.004
        num_crews_2 = 92  # Men's Eights
        fudge_2 = 1.002

        top = fudge_2 * (num_crews - num_crews_1) - fudge_1 * (num_crews - num_crews_2)
        return top / (num_crews_2 - num_crews_1)

    ratio = (money.PRICE_MIN / money.PRICE_MAX) ** (1 / (num_crews - 1))
    ratio *= fudge_factor(num_crews)

    def pricing_gradient(position: int) -> int:
        return int(round(money.PRICE_MAX * log(ratio) * ratio ** (position - 1)))

    return pricing_gradient


@lru_cache(maxsize = 2000)
def pricing(bungline: int, num_crews: int) -> int:
    """Iteratively calculates the price of a crew on a given bungline for a given event size."""

    if bungline <= 1:
        return money.PRICE_MAX
    elif bungline >= num_crews:
        return money.PRICE_MIN

    price_delta = _pricing_gradient(num_crews)(bungline)
    return pricing(bungline + 1, num_crews) - min(price_delta, -1)


def pricing_by_day_gender(bungline: int, day: 'models.Day', gender: Genders) -> int:
    """A shallow wrapper around the pricing function to expose a bungline/day/gender interface."""
    return pricing(bungline, day.event.num_crews(gender))


def payout_by_day_gender_positions(
    day: 'models.Day',
    gender: Genders,
    old_position: int,
    new_position: int,
) -> Payout:
    """Calculates the value change and payout for a given day, gender, and pair of positions.

    ToDo: Consider whether this function should accept Position instances.
    """

    position_change = old_position - new_position  # Sign reversed - Lower position is better

    crew_value_old = pricing_by_day_gender(old_position, day, gender)
    crew_value_new = pricing_by_day_gender(new_position, day, gender)

    payout = 0
    value_change = crew_value_new - crew_value_old
    if position_change >= 0:
        headship_bonus = 0.105 if new_position == old_position == 1 else 0
        payout = round((0.14 * position_change + 0.07 + headship_bonus) * crew_value_old)

    return {
        'position_change': position_change,
        'headship': new_position == 1,
        'value_change': value_change,
        'payout': payout,
        'total_gain': value_change + payout,
    }


def blades_status_by_changes(position_changes: list[int], event_complete: bool) -> Blades:
    """Determines the blades status for a crew with the given position changes on each day so far.

    Blades are won by bumping on every day of racing, and headship row overs do not count.
    """

    on_track = all(change > 0 for change in position_changes)
    if event_complete:
        return Blades.WON if on_track else Blades.LOST
    return Blades.ON if on_track else Blades.OFF


def coaching_blades_status(crew: models.Crew, day: models.Day) -> Blades:
    """Determines if a crew has won/lost blades or, during racing, is on/off track to do so."""

    from fantasy.management.game_advance import create_payout_matrix

    position_changes = [
        create_payout_matrix(itr_day)[crew]['position_change']
        for itr_day in day.event.days.filter(date__lte = day.date)
    ]
    return blades_status_by_changes(position_changes, day == day.event.last_racing_day)


def coaching_refund_value(position_change: int) -> int:
    """The refund paid by a coach for a given position change."""
    return max(-money.TORPIDS_REFUND * position_change, 0)

