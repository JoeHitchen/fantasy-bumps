from dataclasses import dataclass, field
from copy import copy
from functools import lru_cache
from itertools import accumulate
from typing import TypedDict

from core.tests import exists

from ..constants import Genders, money, CoachingCompetitions, Blades
from .. import models, utils
from .game_advance import create_payout_matrix


@dataclass
class SelectedCrew:

    class Json(TypedDict):
        crew: models.Crew.Json
        price: int
        result: utils.Payout

    crew: models.Crew
    price: int
    result: utils.Payout

    def json(self) -> SelectedCrew.Json:
        return {'crew': self.crew.json(), 'price': self.price, 'result': self.result}


@dataclass
class PartSelection:
    cost: int
    reward: int
    crews: list[SelectedCrew]

    def __add__(self, other: 'PartSelection') -> 'PartSelection':
        """Performs addition per property."""

        return PartSelection(
            cost = self.cost + other.cost,
            reward = self.reward + other.reward,
            crews = self.crews + other.crews,
        )


class FinalSelection(PartSelection):

    class Json(TypedDict):
        starting_budget: int
        closing_budget: int
        cost: int
        reward: int
        crews: list[SelectedCrew.Json]

    starting_budget: int

    def __init__(self, selection: PartSelection, budget: int) -> None:
        self.starting_budget = budget
        self.cost = selection.cost
        self.reward = selection.reward
        self.crews = selection.crews


    @property
    def closing_budget(self) -> int:
        """The resulting budget after making this crew selection and receiving the payouts."""
        return self.starting_budget + self.reward


    def json(self) -> FinalSelection.Json:
        """Returns a JSON-compatible representation of a day's best selection and finances."""
        return {
            'starting_budget': self.starting_budget,
            'closing_budget': self.closing_budget,
            'cost': self.cost,
            'reward': self.reward,
            'crews': [selected_crew.json() for selected_crew in self.crews],
        }


@dataclass
class Coach:

    class Json(TypedDict):
        type: str
        crew: models.Crew.Json
        results: list[int]

    competition: CoachingCompetitions
    crew: models.Crew
    results: list[int]

    def json(self) -> Coach.Json:
        """Returns a JSON-compatible representation of the coach and their daily results."""
        return {
            'type': self.competition.value,
            'crew': self.crew.json(),
            'results': self.results,
        }


@dataclass
class Campaign:

    class Json(TypedDict):
        crew_lists: list[FinalSelection.Json]
        coach: Coach.Json | None
        final_budget: int

    coach: Coach | None
    crew_lists: list[FinalSelection] = field(default_factory = list)

    @property
    def final_budget(self) -> int:
        """The budget at the end of the campaign, including the last day's coaching payout."""

        if not self.crew_lists:
            return money.INITIAL_BALANCE

        final_budget = self.crew_lists[-1].closing_budget
        if self.coach:
            final_budget += self.coach.results[-1]
        return final_budget


    def json(self) -> Campaign.Json:
        """Returns a JSON-compatible representation of an event's best selections and coach."""
        return {
            'crew_lists': [crew_list.json() for crew_list in self.crew_lists],
            'coach': self.coach.json() if self.coach else None,
            'final_budget': self.final_budget,
        }


def filter_optimal_selections(selections: list[PartSelection]) -> list[PartSelection]:
    """The set of crews selections that:
        * Reward more than anything cheaper
        * Cost less than anything which rewards more.

        Ordered by increasing cost.
    """

    def sort_key(selection: PartSelection) -> tuple[int, int]:
        """Increasing cost then decreasing reward

        This ensures that the first selection reached at a given price-point is the one that gives
        the highest payout.
        """
        return (selection.cost, -selection.reward)

    selections.sort(key = sort_key)

    filtered_selections: list[PartSelection] = []
    for selection in selections:
        if not filtered_selections or selection.reward > filtered_selections[-1].reward:
            filtered_selections.append(selection)

    return filtered_selections


def double_selection_size(selections: list[PartSelection], budget: int) -> list[PartSelection]:
    """The set of combinations of the selections provided with themselves.

        Filtered to remove:
          * Duplicate combinations
          * Combinations that leave insufficient budget remaining to complete the crew
    """

    max_crabs = budget - money.PRICE_MIN * (9 - 2 * len(selections[0].crews))

    merged_selections = []
    for index, bow_selection in enumerate(selections):
        for stern_selection in selections[index:]:
            if bow_selection.cost + stern_selection.cost > max_crabs:
                continue
            merged_selections.append(bow_selection + stern_selection)

    return merged_selections


@lru_cache(maxsize = 20)
def get_best_singles(day: models.Day, gender: Genders) -> list[PartSelection]:
    """The best picks for a single seat on the given day, for the given gender.

    These do not depend on the budget, so are cached. The list returned must not be modified.
    """

    ranks = dict(day.ranking.values_list('crew_id', 'rank'))
    possible_crews = [
        SelectedCrew(crew, utils.pricing_by_day_gender(ranks[crew.id], day, gender), payout)
        for crew, payout in create_payout_matrix(day).items() if crew.gender == gender
    ]
    return filter_optimal_selections([
        PartSelection(crew.price, crew.result['total_gain'], [crew])
        for crew in possible_crews
    ])


def get_optimal_crew(day: models.Day, gender: Genders, budget: int) -> FinalSelection:
    """Picks the best crew for the given day & gender, constrained by the budget provided."""

    best_singles = get_best_singles(day, gender)

    # Determine the best set of eight rowers
    best_rowers = best_singles
    for _ in range(0, 3):
        best_rowers = double_selection_size(best_rowers, budget)
        best_rowers = filter_optimal_selections(best_rowers)

    # Complete the crew by finding the best cox still affordable
    best_crew = None
    for rowers in best_rowers:
        for cox in best_singles[::-1]:
            if rowers.cost + cox.cost > budget:
                continue

            crew = rowers + cox
            if not best_crew or crew.reward > best_crew.reward:
                best_crew = crew

            break

    assert best_crew
    return FinalSelection(best_crew, budget)


def get_refund_payouts(position_changes: list[int], event_complete: bool) -> list[int]:
    """The refund a coach earns each day, for the places their crew dropped."""
    return [utils.coaching_refund_value(change) for change in position_changes]


def get_blades_payouts(position_changes: list[int], event_complete: bool) -> list[int]:
    """The bonus a coach earns, on the last day, if their crew has won blades."""

    won_blades = utils.blades_status_by_changes(position_changes, event_complete) == Blades.WON
    return [0] * (len(position_changes) - 1) + [money.BLADES_BONUS if won_blades else 0]


def get_possible_coaches(
    days: list[models.Day],
    gender: Genders,
    competition: CoachingCompetitions,
) -> list[Coach]:
    """Generates the list of coaches worth considering for a campaign.

    Excludes any coach that any one coach has matched or bettered in running payout total on every
    day, because they can never finish with a higher budget than that coach.
    """

    def compare_all(this: list[int], prev: list[int]) -> bool:
        return all(_this <= _prev for _this, _prev in zip(this, prev))

    payouts_function = {
        CoachingCompetitions.BLADES: get_blades_payouts,
        CoachingCompetitions.REFUND: get_refund_payouts,
    }[competition]

    possible_coaches = []
    for start_position in days[0].ranking.filter(crew__gender = gender).select_related('crew'):
        payouts = payouts_function(
            [create_payout_matrix(day)[start_position.crew]['position_change'] for day in days],
            days[-1] == days[-1].event.last_racing_day,
        )
        possible_coaches.append(Coach(competition, start_position.crew, payouts))

    # Highest running totals first, so that a coach is only ever dominated by one before them
    possible_coaches.sort(key = lambda coach: [-total for total in accumulate(coach.results)])

    surviving_running_totals: list[list[int]] = []
    for possible_coach in copy(possible_coaches):

        dominated = False
        running_totals = list(accumulate(possible_coach.results))
        for prev in surviving_running_totals:
            dominated = compare_all(running_totals, prev)
            if dominated:
                possible_coaches.remove(possible_coach)
                break

        if not dominated:
            surviving_running_totals.append(running_totals)

    return possible_coaches


def get_optimal_campaign(event: models.Event, gender: Genders) -> Campaign:
    """Picks the best crews across a whole event, including the best coaching pick."""

    days = list(event.days.filter(first_race_time__isnull = False, advanced = True))
    if not days:
        raise ValueError('No days of this event have results yet')

    # Short circuit events without a coaching competition
    if not event.coaching_competition:
        budget = money.INITIAL_BALANCE
        campaign = Campaign(coach = None)
        for day in days:
            campaign.crew_lists.append(get_optimal_crew(day, gender, budget))
            budget = campaign.crew_lists[-1].closing_budget
        return campaign

    # Full search for events with a coaching competition
    competition = CoachingCompetitions(event.coaching_competition)
    possible_coaches: list[Coach] = get_possible_coaches(days, gender, competition)

    best_campaign = None
    best_budgets = [0] * len(days)
    for coach in possible_coaches:

        budget = money.INITIAL_BALANCE
        campaign = Campaign(coach = coach)
        for index, day in enumerate(days):

            campaign.crew_lists.append(get_optimal_crew(day, gender, budget))
            budget = campaign.crew_lists[-1].closing_budget + coach.results[index]

            if budget + sum(coach.results[index + 1:]) < best_budgets[index]:
                break

        else:  # Loop completes
            if not best_campaign or budget > best_campaign.final_budget:

                best_campaign = campaign
                best_budgets = [
                    crew.closing_budget + coach_payout
                    for crew, coach_payout
                    in zip(campaign.crew_lists, coach.results)
                ]

    return exists(best_campaign)

