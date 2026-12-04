from django.test import TestCase

from core.tests import exists

from ..constants import Genders, CoachingCompetitions, money
from .. import models
from .game_advance import create_payout_matrix
from .optimal_crews import get_best_singles, get_optimal_crew, get_optimal_campaign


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
