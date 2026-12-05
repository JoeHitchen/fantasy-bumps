from functools import cache
from typing import Callable

from django.test import TestCase

from core.tests import exists

from ..constants import Genders, CoachingCompetitions, money
from .. import models
from .game_advance import create_payout_matrix
from .optimal_crews import (
    get_best_singles,
    get_optimal_crew,
    get_optimal_campaign,
    get_refund_payouts,
    get_blades_payouts,
)


def best_possible_reward(day: models.Day, gender: Genders, budget: int) -> int:
    """Exhaustively finds the highest reward for filling all nine seats within the budget."""

    crew_value_payout_map = {
        crew.value(day): payout['total_gain']
        for crew, payout in create_payout_matrix(day).items() if crew.gender == gender
    }

    running_best_rewards = {0: 0}  # The best rewards for each total cost encountered
    for _ in range(9):
        next_seat_rewards: dict[int, int] = {}  # The best rewards after adding the next seat

        # Add each possible new crew to all possible partial crews
        for existing_cost, existing_reward in running_best_rewards.items():
            for new_price, new_reward in crew_value_payout_map.items():

                total_cost = existing_cost + new_price
                if total_cost <= budget:
                    next_seat_rewards[total_cost] = max(
                        existing_reward + new_reward,
                        next_seat_rewards.get(total_cost, -1000),
                    )

        # Update for next loop
        running_best_rewards = next_seat_rewards

    return max(running_best_rewards.values())


def best_possible_final_campaign_budget(
    event: models.Event,
    gender: Genders,
    coaching_payout_function: Callable[..., list[int]],
) -> int:
    """Exhaustively finds the highest final budget by trying every crew as the coach."""

    days = list(event.days.filter(first_race_time__isnull = False, advanced = True))

    @cache
    def optimal_crew_cache(day: models.Day, budget: int) -> int:
        return get_optimal_crew(day, gender, budget).closing_budget

    best_final_budget = 0
    for coach in models.Crew.objects.filter(gender = gender):
        coaching_payouts = coaching_payout_function(
            [create_payout_matrix(day)[coach]['position_change'] for day in days],
            event_complete = True,
        )

        budget = money.INITIAL_BALANCE
        for day, coaching_payout in zip(days, coaching_payouts):
            budget = optimal_crew_cache(day, budget) + coaching_payout

        best_final_budget = max(best_final_budget, budget)

    return best_final_budget


class Test__Get_Optimal_Crew(TestCase):
    fixtures = [
        'demo_event',
        'demo_days',
        'demo_crews',
        'demo_start_day1',
        'demo_start_day2',
    ]

    day: models.Day

    @classmethod
    def setUpTestData(cls) -> None:
        cls.day = exists(models.Day.objects.first())


    def setUp(self) -> None:
        create_payout_matrix.cache_clear()
        get_best_singles.cache_clear()


    def test__minimum_budget(self) -> None:
        """Every seat can be filled using the cheapest crew."""

        selection = get_optimal_crew(self.day, Genders.WOMEN, 9 * money.PRICE_MIN)

        self.assertEqual(len(selection.crews), 9)
        self.assertEqual(selection.cost, 9 * money.PRICE_MIN)


    def test__selection_totals(self) -> None:
        """The totals and closing budget are the sums of the individual crews' prices and gains."""

        selection = get_optimal_crew(self.day, Genders.WOMEN, money.INITIAL_BALANCE)

        self.assertEqual(selection.starting_budget, money.INITIAL_BALANCE)
        self.assertEqual(selection.cost, sum(crew.price for crew in selection.crews))
        self.assertEqual(
            selection.reward,
            sum(crew.result['total_gain'] for crew in selection.crews),
        )
        self.assertEqual(selection.closing_budget, money.INITIAL_BALANCE + selection.reward)


    def test__optimal_reward(self) -> None:
        """No affordable selection earns more, including those which spend most on the rowers."""

        for budget in [300, 500, 700, money.INITIAL_BALANCE, 2000]:
            with self.subTest(budget = budget):
                selection = get_optimal_crew(self.day, Genders.WOMEN, budget)

                self.assertLessEqual(selection.cost, budget)
                self.assertEqual(
                    selection.reward,
                    best_possible_reward(self.day, Genders.WOMEN, budget),
                )


    def test__query_count(self) -> None:
        """The queries do not depend on the number of crews, and are not repeated for new budgets.

        Expected queries:
            (1) SELECT Day rankings
            (1) SELECT Day's event
            (1) SELECT Next day
            (3) SELECT Crews & prefetch positions
        """

        with self.assertNumQueries(6):
            get_optimal_crew(self.day, Genders.WOMEN, money.INITIAL_BALANCE)

        with self.assertNumQueries(0):
            get_optimal_crew(self.day, Genders.WOMEN, 2000)



class Test__Coaching_Payouts(TestCase):

    def test__refund__per_place_lost(self) -> None:
        """Each place lost is refunded, but there is no refund for a row over or a bump."""

        self.assertEqual(get_refund_payouts([-2, 0, 3], False), [40, 0, 0])


    def test__blades__bump_every_day(self) -> None:
        """A single bonus is paid on the last day."""

        self.assertEqual(get_blades_payouts([1, 2, 1, 3], True), [0, 0, 0, 200])


    def test__blades__event_in_progress(self) -> None:
        """Nothing is paid until the event is complete."""

        self.assertEqual(get_blades_payouts([1, 2, 1, 3], False), [0, 0, 0, 0])


    def test__blades__missed_day(self) -> None:
        """Nothing is paid if a day was a row over or a bump."""

        for position_change in [0, -1]:
            with self.subTest(position_change = position_change):
                self.assertEqual(get_blades_payouts([1, position_change, 1, 3], True), [0] * 4)



class Test__Get_Optimal_Campaign(TestCase):
    fixtures = [
        'demo_event',
        'demo_days',
        'demo_crews',
        'demo_start_day1',
        'demo_start_day2',
        'demo_start_day3',
        'demo_start_day4',
        'demo_start_day5',
    ]

    event: models.Event

    @classmethod
    def setUpTestData(cls) -> None:
        cls.event = exists(models.Event.objects.first())
        cls.event.coaching_competition = CoachingCompetitions.REFUND
        cls.event.save()
        cls.event.days.filter(first_race_time__isnull = False).update(advanced = True)


    def setUp(self) -> None:
        create_payout_matrix.cache_clear()
        get_best_singles.cache_clear()


    def test__no_results(self) -> None:
        """Events without any results cannot have a campaign."""

        self.event.days.update(advanced = False)

        with self.assertRaisesMessage(ValueError, 'No days of this event have results yet'):
            get_optimal_campaign(self.event, Genders.WOMEN)


    def test__coach_payouts(self) -> None:
        """Each day's coaching payout is carried into the next day's budget or the final budget."""

        campaign = get_optimal_campaign(self.event, Genders.WOMEN)
        coaching_results = exists(campaign.coach).results

        self.assertEqual(campaign.crew_lists[0].starting_budget, money.INITIAL_BALANCE)
        for index in range(len(campaign.crew_lists) - 1):
            self.assertEqual(
                campaign.crew_lists[index + 1].starting_budget,
                campaign.crew_lists[index].closing_budget + coaching_results[index],
            )
        self.assertEqual(
            campaign.final_budget,
            campaign.crew_lists[-1].closing_budget + coaching_results[-1],
        )


    def test__optimal_final_budget__refund(self) -> None:
        """No coach gives a higher final budget, including where the search cuts coaches short."""

        campaign = get_optimal_campaign(self.event, Genders.MEN)

        self.assertEqual(
            campaign.final_budget,
            best_possible_final_campaign_budget(self.event, Genders.MEN, get_refund_payouts),
        )


    def test__optimal_final_budget__blades(self) -> None:
        """No coach gives a higher final budget, with a single bonus paid on the last day."""

        self.event.coaching_competition = CoachingCompetitions.BLADES
        self.event.save()

        campaign = get_optimal_campaign(self.event, Genders.WOMEN)

        self.assertEqual(
            campaign.final_budget,
            best_possible_final_campaign_budget(self.event, Genders.WOMEN, get_blades_payouts),
        )


    def test__query_count(self) -> None:
        """The seat picks for each day are only loaded once, however many coaches are tried.

        Trying each coach selects the crews for every day again, which is 20 selections over the
        four days here. Without the cache, every selection after the first for a day would load
        the day's rankings again, giving 16 more queries and a total of 39.

        Expected queries:
            (1) SELECT Racing days with results
            (1) SELECT Day rankings, to list the possible coaches
            (1) SELECT Event's last racing day
            Then, for each of the four days:
            (1) SELECT Day rankings, for the seat picks
            (1) SELECT Next day
            (3) SELECT Crews & prefetch positions

        Once the caches are warm, only the two queries that decide what to calculate remain:
            (1) SELECT Racing days with results
            (1) SELECT Day rankings, to list the possible coaches
        The event's last racing day is not queried again, because the event has now stored it.
        """

        with self.assertNumQueries(23):
            get_optimal_campaign(self.event, Genders.WOMEN)


        with self.assertNumQueries(2):
            get_optimal_campaign(self.event, Genders.WOMEN)
