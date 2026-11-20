from datetime import time, timedelta
from xml.etree import ElementTree as ET
from typing import cast
from unittest.mock import Mock
from urllib.parse import urlencode

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from django.db import models as db
from django import template

from core.tests import exists

from .. import models
from .. import patching
from ..constants import Genders, Clubs, money, Blades
from . import fantasy_tags as tags, fantasy_tags_types as types



def parser(string: str) -> ET.Element:
    return ET.fromstring('''
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN"
  "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd"
  [<!ENTITY nbsp ' '> <!ENTITY minus '-'> <!ENTITY plus '+'>]
>
''' + string)


class Test__Market_Status_Box(TestCase):
    fixtures = ['dev_event']

    event: models.Event

    @classmethod
    def setUpTestData(cls) -> None:
        cls.event = exists(models.Event.objects.first())


    def setUp(self) -> None:
        self.day = self.event.days.create(
            name = 'Status 1',
            date = timezone.localtime().date(),
            first_race_time = time(hour = 12),
            last_race_time = time(hour = 18, minute = 30),
        )
        self.next_day = self.event.days.create(
            name = 'Status 2',
            date = timezone.localtime().date() + timedelta(2),  # Ensure market never opens today
            first_race_time = time(hour = 12),
            last_race_time = time(hour = 18, minute = 30),
        )


    @patching.market_opens(timezone.localtime() + timedelta(days = 2))
    def test__opens_in_two_days(self, opens_mock: Mock) -> None:
        """Returns a non-dismissable danger alert."""

        # Call and test method
        props = tags.market_status_box(self.day)

        self.assertEqual(props['style'], 'danger')
        self.assertFalse(props['dismissable'])
        self.assertEqual(
            props['message'],
            'The market is closed, and will open at {0:%H:%M} on {0:%A}.'.format(
                opens_mock.return_value,
            ),
        )


    @patching.market_opens(timezone.localtime() + timedelta(days = 1))
    def test__opens_tomorrow(self, opens_mock: Mock) -> None:
        """Returns a non-dismissable danger alert."""

        # Call and test method
        props = tags.market_status_box(self.day)

        self.assertEqual(props['style'], 'danger')
        self.assertFalse(props['dismissable'])
        self.assertEqual(
            props['message'],
            'The market is closed, and will open at {:%H:%M} tomorrow.'.format(
                opens_mock.return_value,
            ),
        )


    @patching.market_opens(timezone.localtime() + timedelta(minutes = 5))
    def test__opens_later_today(self, opens_mock: Mock) -> None:
        """Returns a non-dismissable danger alert."""

        # Call and test method
        props = tags.market_status_box(self.day)

        self.assertEqual(props['style'], 'danger')
        self.assertFalse(props['dismissable'])
        self.assertEqual(
            props['message'],
            'The market is closed, and will open at {:%H:%M} today.'.format(
                opens_mock.return_value,
            ),
        )


    @patching.market_opens(timezone.localtime() - timedelta(minutes = 5))
    @patching.market_closes(timezone.localtime() + timedelta(days = 2))
    def test__open_for_two_days(self, closes_mock: Mock, opens_mock: Mock) -> None:
        """Returns a dismissable info alert."""

        # Call and test method
        props = tags.market_status_box(self.day)

        self.assertEqual(props['style'], 'info')
        self.assertTrue(props['dismissable'])
        self.assertEqual(
            props['message'],
            'The market is open until {0:%H:%M} on {0:%A}.'.format(
                closes_mock.return_value,
            ),
        )


    @patching.market_opens(timezone.localtime() - timedelta(minutes = 5))
    @patching.market_closes(timezone.localtime() + timedelta(days = 1))
    def test__open_until_tomorrow(self, closes_mock: Mock, opens_mock: Mock) -> None:
        """Returns a dismissable info alert."""

        # Call and test method
        props = tags.market_status_box(self.day)

        self.assertEqual(props['style'], 'info')
        self.assertTrue(props['dismissable'])
        self.assertEqual(
            props['message'],
            'The market is open until {:%H:%M} tomorrow.'.format(
                closes_mock.return_value,
            ),
        )


    @patching.market_opens(timezone.localtime() - timedelta(minutes = 5))
    @patching.market_closes(timezone.localtime() + timedelta(minutes = 5))
    def test__open_until_later(self, closes_mock: Mock, opens_mock: Mock) -> None:
        """Returns a dismissable info alert."""

        # Call and test method
        props = tags.market_status_box(self.day)

        self.assertEqual(props['style'], 'warning')
        self.assertTrue(props['dismissable'])
        self.assertEqual(
            props['message'],
            'The market is open until {:%H:%M} today.'.format(
                closes_mock.return_value,
            ),
        )


    @patching.market_opens(timezone.localtime() - timedelta(minutes = 5))
    @patching.market_closes(timezone.localtime() + timedelta(minutes = 5))
    def test__open_until_later_no_dismiss(self, closes_mock: Mock, opens_mock: Mock) -> None:
        """Returns a non-dismissable info alert."""

        # Call and test method
        props = tags.market_status_box(self.day, False)

        self.assertEqual(props['style'], 'warning')
        self.assertFalse(props['dismissable'])
        self.assertEqual(
            props['message'],
            'The market is open until {:%H:%M} today.'.format(
                closes_mock.return_value,
            ),
        )


    @patching.market_opens(timezone.localtime() - timedelta(minutes = 5))
    @patching.market_closes(timezone.localtime() - timedelta(minutes = 2))
    def test__after_close(self, closes_mock: Mock, opens_mock: Mock) -> None:
        """Returns a non-dismissable danger alert."""

        # Call and test method
        props = tags.market_status_box(self.day)

        self.assertEqual(props['style'], 'danger')
        self.assertFalse(props['dismissable'])
        self.assertEqual(
            props['message'],
            'The market is closed.',
        )


    @patching.market_opens(timezone.localtime() + timedelta(minutes = 500))  # Affects second day
    def test__after_close_with_next(self, opens_mock: Mock) -> None:
        """Returns a non-dismissable danger alert with the open time for the next day.

        WARNING: Contains non-standard mocking. May not fail if other code changes.
        """

        # Non-standard mocking of first day market times
        self.day.market_opens = timezone.localtime() - timedelta(minutes = 5)
        self.day.market_closes = timezone.localtime() - timedelta(minutes = 2)

        # Call and test method
        props = tags.market_status_box(self.day)

        self.assertEqual(props['style'], 'danger')
        self.assertFalse(props['dismissable'])

        if opens_mock.return_value.date() == timezone.localtime().date():
            today_tomorrow = 'today'
        else:
            today_tomorrow = 'tomorrow'
        self.assertEqual(
            props['message'],
            'The market is closed, and will open at {:%H:%M} {}.'.format(
                opens_mock.return_value,
                today_tomorrow,
            ),
        )


    def test__last_day(self) -> None:
        """Returns a non-dismissable info alert."""

        # Alter test setup
        self.day.first_race_time = None
        self.day.last_race_time = None
        self.day.save()
        self.next_day.delete()

        # Call and test method
        props = tags.market_status_box(self.day)

        self.assertEqual(props['style'], 'info')
        self.assertFalse(props['dismissable'])
        self.assertEqual(
            props['message'],
            'This event has concluded.',
        )


    @patching.market_opens(timezone.localtime() - timedelta(minutes = 5))
    @patching.market_closes(timezone.localtime() + timedelta(minutes = 5))
    def test__held_closed(self, closes_mock: Mock, opens_mock: Mock) -> None:
        """Returns a non-dismissable danger alert."""

        # Alter test setup
        self.day.event.market_held_closed = True

        # Call and test method
        props = tags.market_status_box(self.day)

        self.assertEqual(props['style'], 'danger')
        self.assertFalse(props['dismissable'])
        self.assertEqual(
            props['message'],
            'The market is being held closed for technical reasons.',
        )


    @patching.market_opens(timezone.localtime() - timedelta(minutes = 5))
    @patching.market_closes(timezone.localtime() + timedelta(minutes = 5))
    def test__previous_no_advance(self, closes_mock: Mock, opens_mock: Mock) -> None:
        """Returns a non-dismissable danger alert."""

        # Alter test setup
        self.day.event.days.create(
            name = 'Previous',
            date = self.day.date - timedelta(1),
            first_race_time = self.day.first_race_time,
            last_race_time = self.day.last_race_time,
            advanced = False,
        )

        # Call and test method
        props = tags.market_status_box(self.day)

        self.assertEqual(props['style'], 'danger')
        self.assertFalse(props['dismissable'])
        self.assertEqual(
            props['message'],
            'The market is being held closed for technical reasons.',
        )



class Test__Avatar(TestCase):

    def test__string(self) -> None:
        """Puts the received text in the middle of a avatar span."""

        self.assertHTMLEqual(
            tags.avatar('C'),
            '<span class="avatar flex-shrink-0">C</span>',
        )


    def test__int(self) -> None:
        """Will accept an integer value."""

        self.assertHTMLEqual(
            tags.avatar(7),
            '<span class="avatar flex-shrink-0">7</span>',
        )


    def test__with_club(self) -> None:
        """Converts the second argument into an additional class."""

        self.assertHTMLEqual(
            tags.avatar(7, 'newc'),
            '<span class="avatar club-newc flex-shrink-0">7</span>',
        )



class Test__Out_Of(TestCase):

    def test__out_of(self) -> None:
        """Formats the rank as an ordinal, out of the total."""

        self.assertEqual(tags.out_of(12, 340), '12th of 340')
        self.assertEqual(tags.out_of(1, 2), '1st of 2')



class Test__Trophy_Styles(TestCase):

    def test__every_trophy_has_a_style(self) -> None:
        """Every event trophy and general trophy has a swan style."""

        for trophy in [*models.EventTrophy.Types, *models.GeneralTrophy]:
            with self.subTest(trophy = trophy):
                self.assertIn(trophy, tags.trophy_styles)



class Test__Display_Trophies(TestCase):
    fixtures = ['dev_event', 'dev_team']

    team: models.Team

    @classmethod
    def setUpTestData(cls) -> None:
        cls.team = exists(models.Team.objects.first())


    def test__no_trophies(self) -> None:
        """Shows nothing for a team without any trophies."""

        self.assertEqual(tags.display_trophies(self.team), '')


    def test__veteran_swans(self) -> None:
        """Shows a swan for each veteran trophy held."""

        self.team.oxford_veteran = True
        self.assertIn('Oxford Veteran', tags.display_trophies(self.team))
        self.assertNotIn('Cambridge Veteran', tags.display_trophies(self.team))

        self.team.cambridge_veteran = True
        self.assertIn('Oxford Veteran', tags.display_trophies(self.team))
        self.assertIn('Cambridge Veteran', tags.display_trophies(self.team))


    def test__top_five(self) -> None:
        """Shows only the Top Five swan to a team that also holds the Top Ten flag."""

        self.team.top_five_finisher = True
        self.team.top_ten_finisher = True

        output = tags.display_trophies(self.team)
        self.assertIn('Top Five Finisher', output)
        self.assertNotIn('Top Ten Finisher', output)


    def test__top_ten(self) -> None:
        """Shows the Top Ten swan to a team that has not reached the top five."""

        self.team.top_ten_finisher = True

        self.assertIn('Top Ten Finisher', tags.display_trophies(self.team))


    def test__event_trophy(self) -> None:
        """Shows the event trophy in place of the Top Five and Top Ten swans."""

        self.team.top_five_finisher = True
        self.team.trophies.create(
            event = exists(models.Event.objects.first()),
            type = models.EventTrophy.Types.GOLDEN_SWAN,
        )

        output = tags.display_trophies(self.team)
        self.assertIn('Golden Swan', output)
        self.assertNotIn('Top Five Finisher', output)



class Test__Misc(TestCase):
    fixtures = ['dev_event', 'dev_days', 'dev_crews', 'dev_start_day1', 'dev_team', 'seats']

    team: models.Team
    day: models.Day
    crew: models.Crew
    seat: models.Seat
    position: types.PositionWithPopularity

    @classmethod
    def setUpTestData(cls) -> None:
        cls.team = exists(models.Team.objects.first())
        cls.day = exists(models.Day.objects.first())
        cls.crew = exists(models.Crew.objects.first())
        cls.seat = exists(models.Seat.objects.first())

        position_annotations = {'bungline': db.Value(1), 'popularity': db.Value(0.)}
        cls.position = cast(  # Auto-detection of annotation appears to be broken
            types.PositionWithPopularity,
            cls.crew.positions.annotate(**position_annotations).get(day = cls.day),
        )


    @staticmethod
    def buy_button(position: types.PositionWithPopularity, disabled: bool = False) -> str:
        """A helper function that renders a buy button."""
        return (
            template
            .Template('{% load fantasy_tags %}{% buy_button position disabled %}')
            .render(template.Context({'position': position, 'disabled': disabled}))
        )


    @staticmethod
    def hire_button(position: types.PositionWithPopularity) -> str:
        """A helper function that renders a hire button."""
        return (
            template
            .Template('{% load fantasy_tags %}{% hire_button position %}')
            .render(template.Context({'position': position}))
        )


    @staticmethod
    def market_row(
        position: types.PositionWithPopularity,
        balance: int,
        show_crew_actions: bool = True,
        show_coach_hire: bool = False,
    ) -> str:
        """A helper function that renders a market row."""
        return (
            template
            .Template((
                '{% load fantasy_tags %}'
                + '{% market_row position balance show_crew_actions show_coach_hire %}'
            ))
            .render(template.Context({
                'position': position,
                'balance': balance,
                'show_crew_actions': show_crew_actions,
                'show_coach_hire': show_coach_hire,
            }))
        )


    def test__currency_filter__positive(self) -> None:
        """Renders the amount with currency symbol."""

        html = tags.currency(100)
        self.assertEqual(html, '100&nbsp;🦀')


    def test__currency_filter__negative(self) -> None:
        """Renders the amount with currency symbol."""

        html = tags.currency(-100)
        self.assertEqual(html, '-100&nbsp;🦀')


    def test__currency_filter__positive_with_sign(self) -> None:
        """Renders the amount with currency symbol."""

        html = tags.currency(100, leading_plus = True)
        self.assertEqual(html, '+100&nbsp;🦀')


    def test__buy_button__standard(self) -> None:
        """Renders a styled button with associated data."""

        html = self.buy_button(self.position, disabled = False)
        button = parser(html)

        self.assertEqual(button.tag, 'button')

        classes = button.get('class', '').split()
        self.assertIn('btn', classes)
        self.assertIn('btn-sm', classes)
        self.assertIn('btn-buy', classes)
        self.assertNotIn('disabled', classes)

        self.assertEqual(button.get('data-day'), str(self.day.id))
        self.assertEqual(button.get('data-crew'), str(self.crew.id))

        self.assertInHTML('Buy ' + tags.currency(self.crew.value(self.day)), html)


    def test__buy_button__disabled(self) -> None:
        """Includes the disabled class and does not have any data."""

        html = self.buy_button(self.position, disabled = True)
        button = parser(html)

        self.assertEqual(button.tag, 'button')

        classes = button.get('class', '').split()
        self.assertIn('btn', classes)
        self.assertIn('btn-sm', classes)
        self.assertIn('btn-buy', classes)
        self.assertIn('disabled', classes)

        self.assertFalse('data-day' in button.attrib)
        self.assertFalse('data-crew' in button.attrib)

        self.assertInHTML('Buy ' + tags.currency(self.crew.value(self.day)), html)


    def test__hire_button__standard(self) -> None:
        """Renders a styled button with associated data."""

        html = self.hire_button(self.position)
        button = parser(html)

        self.assertEqual(button.tag, 'button')

        classes = button.get('class', '').split()
        self.assertIn('btn', classes)
        self.assertIn('btn-sm', classes)
        self.assertIn('btn-hire', classes)

        self.assertEqual(button.get('data-crew'), str(self.crew.id))

        self.assertInHTML('Hire Coach', html)


    def test__market_row__standard(self) -> None:
        """Renders a styled div, that contains an avatar, crew box, and buy button."""

        html = self.market_row(self.position, 675)

        # Test root
        row = parser(html)
        self.assertEqual(row.tag, 'div')
        self.assertIn('market-row', row.get('class', '').split())

        # Test containments
        avatar = tags.avatar(self.position.bungline, self.crew.club)
        self.assertInHTML(avatar, html)

        crew = '<div class="flex-grow-1">{}</div>'.format(self.crew)
        self.assertInHTML(crew, html)

        buy_button = self.buy_button(self.position)
        self.assertInHTML(buy_button, html)

        self.assertNotIn('btn-hire', html)


    def test__market_row__cant_afford(self) -> None:
        """Renders a styled div, that contains an avatar, crew box, and disabled buy button."""

        html = self.market_row(self.position, 1)

        # Test root
        row = parser(html)
        self.assertEqual(row.tag, 'div')
        self.assertIn('market-row', row.get('class', '').split())

        # Test containments
        avatar = tags.avatar(self.position.bungline, self.crew.club)
        self.assertInHTML(avatar, html)

        crew = '<div class="flex-grow-1">{}</div>'.format(self.crew)
        self.assertInHTML(crew, html)

        buy_button = self.buy_button(self.position, disabled = True)
        self.assertInHTML(buy_button, html)

        self.assertNotIn('btn-hire', html)


    def test__market_row__show_crew_actions__false(self) -> None:
        """Renders a styled div, that contains an avatar and crew box, but not a buy button.

        N.B. View passes 'balance' is an empty string if missing.
        """

        html = self.market_row(self.position, 0, show_crew_actions = False)

        # Test containments
        self.assertNotIn('btn-buy', html)


    def test__market_row__show_coach_hire__true(self) -> None:
        """Renders a styled div, that contains a hire button.

        N.B. View passes 'balance' is an empty string if missing.
        """

        html = self.market_row(self.position, 0, show_coach_hire = True)

        # Test containments
        hire_button = self.hire_button(self.position)
        self.assertInHTML(hire_button, html)



class Test__Crew_List(TestCase):
    fixtures = ['dev_event', 'dev_days', 'dev_crews', 'dev_start_day1', 'dev_team', 'seats']

    day: models.Day
    crew: models.Crew
    seat: models.Seat
    seats: db.QuerySet[models.Seat]

    team: models.Team
    purchase: models.Purchase

    @classmethod
    def setUpTestData(cls) -> None:
        cls.team = exists(models.Team.objects.first())
        cls.day = exists(models.Day.objects.first())
        cls.crew = exists(models.Crew.objects.first())
        cls.seat = exists(models.Seat.objects.first())
        cls.seats = models.Seat.objects.all()

        cls.purchase = cls.team.purchases.create(
            day = cls.day,
            seat = cls.seat,
            crew = cls.crew,
        )


    @staticmethod
    def sell_button(purchase: models.Purchase) -> str:
        """A helper function that renders a sell button."""
        return (
            template
            .Template('{% load fantasy_tags %}{% sell_button purchase %}')
            .render(template.Context({'purchase': purchase}))
        )


    @staticmethod
    def fire_button() -> str:
        """A helper function that renders a fire coach button."""
        return (
            template
            .Template('{% load fantasy_tags %}{% fire_button %}')
            .render(template.Context({}))
        )


    @staticmethod
    def crew_list_row_container(
        seat: models.Seat,
        purchase_or_crew: models.Purchase | models.Crew | None,
        name: str | None = None,
        inner_content: str = '',
    ) -> ET.Element:
        """A helper function that renders the fantasy_containers crew row tag."""

        if name:
            component = '{% crew_list_row seat purchase_or_crew name %}'
        else:
            component = '{% crew_list_row seat purchase_or_crew %}'

        return parser((
            template
            .Template('''
                {% load fantasy_containers %}
                ''' + component + '''
                      {{ inner_content|safe }}
                {% end_crew_list_row %}
            ''')
            .render(template.Context({
                'seat': seat,
                'purchase_or_crew': purchase_or_crew,
                'name': name,
                'inner_content': inner_content,
            }))
        ))


    def test__sell_button__standard(self) -> None:
        """Renders a styled button with associated data."""

        html = self.sell_button(self.purchase)
        button = parser(html)

        self.assertEqual(button.tag, 'button')

        classes = button.get('class', '').split()
        self.assertIn('btn', classes)
        self.assertIn('btn-sm', classes)
        self.assertIn('btn-sell', classes)

        self.assertEqual(button.get('data-purchase'), str(self.purchase.id))

        self.assertInHTML('Sell ' + tags.currency(self.crew.value(self.day)), html)


    def test__sell_button__preset_price(self) -> None:
        """Uses the preset purchase.price attribute if available."""

        self.purchase.price = 999
        html = self.sell_button(self.purchase)
        button = parser(html)

        self.assertEqual(button.tag, 'button')

        classes = button.get('class', '').split()
        self.assertIn('btn', classes)
        self.assertIn('btn-sm', classes)
        self.assertIn('btn-sell', classes)

        self.assertEqual(button.get('data-purchase'), str(self.purchase.id))

        self.assertInHTML('Sell ' + tags.currency(999), html)


    def test__sell_button__query_count__standard(self) -> None:
        """Expect:
            (1) Purchased crew's position
            (1) Event details (for total number of crews)
        """

        with self.assertNumQueries(2):
            self.sell_button(self.purchase)


    def test__sell_button__preset_price__query_count(self) -> None:
        """Expect:
            No queries
        """

        self.purchase.price = 999
        with self.assertNumQueries(0):
            self.sell_button(self.purchase)


    def test__fire_button__standard(self) -> None:
        """Renders a styled button with associated data."""

        html = self.fire_button()
        button = parser(html)

        self.assertEqual(button.tag, 'button')

        classes = button.get('class', '').split()
        self.assertIn('btn', classes)
        self.assertIn('btn-sm', classes)
        self.assertIn('btn-fire', classes)

        self.assertInHTML('Fire Coach', html)


    def test__crew_list_row_container__empty_state(self) -> None:
        """Renders a red-tinted row when no crew is provided."""

        row = self.crew_list_row_container(self.seat, None)

        self.assertIn('list-group-item-danger', row.get('class', '').split())

        children = list(row)
        self.assertEqual(len(children), 1)

        avatar = parser(tags.avatar(self.seat.short))
        self.assertEqual(children[0].tag, avatar.tag)
        self.assertEqual(children[0].attrib, avatar.attrib)
        self.assertEqual(children[0].text, avatar.text)


    def test__crew_list_row_container__purchase_no_athlete(self) -> None:
        """Renders the crew but no name when a purchase without an athlete is provided."""

        purchase = self.team.purchases.create(day = self.day, seat = self.seat, crew = self.crew)
        row = self.crew_list_row_container(self.seat, purchase)

        self.assertNotIn('list-group-item-danger', row.get('class', '').split())

        children = list(row)
        self.assertEqual(len(children), 2)

        avatar = parser(tags.avatar(self.seat.short, self.crew.club))
        self.assertEqual(children[0].tag, avatar.tag)
        self.assertEqual(children[0].attrib, avatar.attrib)
        self.assertEqual(children[0].text, avatar.text)

        athlete_classes = children[1].get('class', '').split()
        self.assertIn('flex-grow-1', athlete_classes)
        self.assertNotIn('crew-row-athlete', athlete_classes)

        athlete_children = list(children[1])
        self.assertEqual(len(athlete_children), 1)
        self.assertEqual(athlete_children[0].text, str(self.crew))


    def test__crew_list_row_container__purchase_with_athlete(self) -> None:
        """Renders the athlete name above the crew when one is attached to the purchase."""

        athlete = self.crew.crew_lists.create(
            event = self.day.event,
            seat = self.seat,
            name = 'Test Athlete',
        )
        purchase = self.team.purchases.create(
            day = self.day,
            seat = self.seat,
            crew = self.crew,
            athlete = athlete,
        )
        row = self.crew_list_row_container(self.seat, purchase)

        self.assertNotIn('list-group-item-danger', row.get('class', '').split())

        children = list(row)
        self.assertEqual(len(children), 2)

        avatar = parser(tags.avatar(self.seat.short, self.crew.club))
        self.assertEqual(children[0].tag, avatar.tag)
        self.assertEqual(children[0].attrib, avatar.attrib)
        self.assertEqual(children[0].text, avatar.text)

        athlete_classes = children[1].get('class', '').split()
        self.assertIn('flex-grow-1', athlete_classes)
        self.assertIn('crew-row-athlete', athlete_classes)

        athlete_children = list(children[1])
        self.assertEqual(len(athlete_children), 2)
        self.assertEqual(athlete_children[0].text, athlete.name)
        self.assertEqual(athlete_children[1].text, str(self.crew))


    def test__crew_list_row_container__crew_no_name(self) -> None:
        """Renders the crew but no name when a crew is provided without a name."""

        row = self.crew_list_row_container(self.seat, self.crew, None)

        self.assertNotIn('list-group-item-danger', row.get('class', '').split())

        children = list(row)
        self.assertEqual(len(children), 2)

        avatar = parser(tags.avatar(self.seat.short, self.crew.club))
        self.assertEqual(children[0].tag, avatar.tag)
        self.assertEqual(children[0].attrib, avatar.attrib)
        self.assertEqual(children[0].text, avatar.text)

        athlete_classes = children[1].get('class', '').split()
        self.assertIn('flex-grow-1', athlete_classes)
        self.assertNotIn('crew-row-athlete', athlete_classes)

        athlete_children = list(children[1])
        self.assertEqual(len(athlete_children), 1)
        self.assertEqual(athlete_children[0].text, str(self.crew))


    def test__crew_list_row_container__crew_with_name(self) -> None:
        """Renders the crew and name when a crew with a name is provided."""

        row = self.crew_list_row_container(self.seat, self.crew, 'Coach Name')

        self.assertNotIn('list-group-item-danger', row.get('class', '').split())

        children = list(row)
        self.assertEqual(len(children), 2)

        avatar = parser(tags.avatar(self.seat.short, self.crew.club))
        self.assertEqual(children[0].tag, avatar.tag)
        self.assertEqual(children[0].attrib, avatar.attrib)
        self.assertEqual(children[0].text, avatar.text)

        athlete_classes = children[1].get('class', '').split()
        self.assertIn('flex-grow-1', athlete_classes)
        self.assertIn('crew-row-athlete', athlete_classes)

        athlete_children = list(children[1])
        self.assertEqual(len(athlete_children), 2)
        self.assertEqual(athlete_children[0].text, 'Coach Name')
        self.assertEqual(athlete_children[1].text, str(self.crew))


    def test__crew_list_row_container__inner_content(self) -> None:
        """Renders any inner content provided inside the container."""

        purchase = self.team.purchases.create(day = self.day, seat = self.seat, crew = self.crew)
        row = self.crew_list_row_container(
            self.seat,
            purchase,
            inner_content = '<strong>Some HTML</strong>',
        )

        self.assertNotIn('list-group-item-danger', row.get('class', '').split())

        children = list(row)
        self.assertEqual(len(children), 3)

        inner_content = children[2]
        self.assertEqual(inner_content.tag, 'strong')
        self.assertEqual(inner_content.text, 'Some HTML')



class Test__Result_Components(TestCase):

    crew: models.Crew

    @staticmethod
    def currency(value: int) -> str:
        return tags.currency(value, leading_plus = True).replace('&nbsp;', ' ')

    @classmethod
    def setUpTestData(cls) -> None:
        cls.crew = models.Crew.objects.create(club = Clubs.WOLF, gender = Genders.WOMEN, rank = 1)


    def test__bump_arrow__bump_up_single(self) -> None:
        """Displays a green arrow pointing upwards."""

        arrow = parser(tags.bump_arrow({
            'position_change': 1,
            'headship': False,
            'value_change': 0,
            'payout': 0,
            'total_gain': 0,
        }))

        classes = arrow.get('class', '').split(' ')
        self.assertIn('oi-arrow-thick-top', classes)
        self.assertIn('text-success', classes)

        self.assertEqual(arrow.get('title'), 'Gained one place')


    def test__bump_arrow__bump_up_multiple(self) -> None:
        """Displays a green arrow pointing upwards."""

        arrow = parser(tags.bump_arrow({
            'position_change': 3,
            'headship': False,
            'value_change': 0,
            'payout': 0,
            'total_gain': 0,
        }))

        classes = arrow.get('class', '').split(' ')
        self.assertIn('oi-arrow-thick-top', classes)
        self.assertIn('text-success', classes)

        self.assertEqual(arrow.get('title'), 'Gained three places')


    def test__bump_arrow__bump_down_single(self) -> None:
        """Displays a red arrow pointing down."""

        arrow = parser(tags.bump_arrow({
            'position_change': -1,
            'headship': False,
            'value_change': 0,
            'payout': 0,
            'total_gain': 0,
        }))

        classes = arrow.get('class', '').split(' ')
        self.assertIn('oi-arrow-thick-bottom', classes)
        self.assertIn('text-danger', classes)

        self.assertEqual(arrow.get('title'), 'Lost one place')


    def test__bump_arrow__bump_down_multiple(self) -> None:
        """Displays a red arrow pointing down."""

        arrow = parser(tags.bump_arrow({
            'position_change': -3,
            'headship': False,
            'value_change': 0,
            'payout': 0,
            'total_gain': 0,
        }))

        classes = arrow.get('class', '').split(' ')
        self.assertIn('oi-arrow-thick-bottom', classes)
        self.assertIn('text-danger', classes)

        self.assertEqual(arrow.get('title'), 'Lost three places')


    def test__bump_arrow__row_over(self) -> None:
        """Displays a blue arrow pointing right."""

        arrow = parser(tags.bump_arrow({
            'position_change': 0,
            'headship': False,
            'value_change': 0,
            'payout': 0,
            'total_gain': 0,
        }))

        classes = arrow.get('class', '').split(' ')
        self.assertIn('oi-arrow-thick-right', classes)
        self.assertIn('text-info', classes)

        self.assertEqual(arrow.get('title'), 'Rowed over')


    def test__bump_arrow__headship_row_over(self) -> None:
        """Displays a orange ("gold") arrow pointing right."""

        arrow = parser(tags.bump_arrow({
            'position_change': 0,
            'headship': True,
            'value_change': 0,
            'payout': 0,
            'total_gain': 0,
        }))

        classes = arrow.get('class', '').split(' ')
        self.assertIn('oi-arrow-thick-right', classes)
        self.assertIn('text-warning', classes)

        self.assertEqual(arrow.get('title'), 'Rowed over as head')


    def test__format_payout__net_positive(self) -> None:
        """Displays the gained amount with a leading plus in the regular colour."""

        payout_text = parser(tags.format_payout({
            'value_change': 10,
            'payout': -5,
            'total_gain': 5,
            'position_change': 0,
            'headship': True,
        }))

        self.assertEqual(payout_text.get('class'), '')
        self.assertEqual(payout_text.text, self.currency(5))


    def test__format_payout__net_negative(self) -> None:
        """Displays the lost amount in red."""

        payout_text = parser(tags.format_payout({
            'value_change': 5,
            'payout': -10,
            'total_gain': -5,
            'position_change': 0,
            'headship': True,
        }))

        classes = payout_text.get('class', '').split(' ')
        self.assertIn('text-danger', classes)
        self.assertEqual(payout_text.text, self.currency(-5))


    def test__blades__won(self) -> None:
        """Displays successful text and the payout amount."""

        blades = parser(tags.coaching_blades(Blades.WON, self.crew))
        self.assertEqual(blades.get('title'), f'{self.crew} won blades')
        self.assertEqual(blades.text, self.currency(money.BLADES_BONUS))


    def test__blades__on_track(self) -> None:
        """Displays hopeful text and a green tick."""

        blades = parser(tags.coaching_blades(Blades.ON, self.crew))

        self.assertEqual(blades.get('title'), f'{self.crew} is on for blades')

        inner_classes = blades[0].get('class', '').split(' ')
        self.assertIn('oi-check', inner_classes)
        self.assertIn('text-success', inner_classes)


    def test__blades__off_track(self) -> None:
        """Displays unhappy text and a red cross."""

        blades = parser(tags.coaching_blades(Blades.OFF, self.crew))
        self.assertEqual(blades.get('title'), f'{self.crew} is not on for blades')

        inner_classes = blades[0].get('class', '').split(' ')
        self.assertIn('oi-x', inner_classes)
        self.assertIn('text-danger', inner_classes)


    def test__blades__lost(self) -> None:
        """Displays unhappy text and a red cross."""

        blades = parser(tags.coaching_blades(Blades.LOST, self.crew))
        self.assertEqual(blades.get('title'), f'{self.crew} did not win blades')

        inner_classes = blades[0].get('class', '').split(' ')
        self.assertIn('oi-x', inner_classes)
        self.assertIn('text-danger', inner_classes)


    def test__refund__bumped_up(self) -> None:

        refund = parser(tags.coaching_refund({
            'position_change': 3,
            'headship': False,
            'value_change': 0,
            'payout': 0,
            'total_gain': 0,
        }, self.crew))

        self.assertEqual(refund.get('title'), f'{self.crew} were not owed a refund')
        self.assertEqual(refund.text, self.currency(0))


    def test__refund__rowed_over(self) -> None:

        refund = parser(tags.coaching_refund({
            'position_change': 0,
            'headship': False,
            'value_change': 0,
            'payout': 0,
            'total_gain': 0,
        }, self.crew))

        self.assertEqual(refund.get('title'), f'{self.crew} were not owed a refund')
        self.assertEqual(refund.text, self.currency(0))


    def test__refund__bumped_down(self) -> None:

        refund = parser(tags.coaching_refund({
            'position_change': -1,
            'headship': False,
            'value_change': 0,
            'payout': 0,
            'total_gain': 0,
        }, self.crew))

        self.assertEqual(refund.get('title'), f'{self.crew} were owed a refund')
        self.assertEqual(refund.text, self.currency(money.TORPIDS_REFUND))


    def test__refund__bumped_down_several_places(self) -> None:

        refund = parser(tags.coaching_refund({
            'position_change': -4,
            'headship': False,
            'value_change': 0,
            'payout': 0,
            'total_gain': 0,
        }, self.crew))

        self.assertEqual(refund.get('title'), f'{self.crew} were owed a big refund')
        self.assertEqual(refund.text, self.currency(4 * money.TORPIDS_REFUND))



class Test__Event_Box(TestCase):
    fixtures = ['dev_event']

    event: types.AugmentedEvent

    @classmethod
    def setUpTestData(cls) -> None:

        crews_ready = {'mens_crew_ready': db.Value(False), 'womens_crew_ready': db.Value(False)}
        cls.event = cast(  # Auto-detection of annotation appears to be broken
            types.AugmentedEvent,
            exists(models.Event.objects.annotate(**crews_ready).first()),
        )
        cls.event.days.create(
            name = 'Day One',
            date = timezone.now().date(),
            first_race_time = time(12, 00),
            last_race_time = time(hour = 18, minute = 30),
        )
        cls.event.days.create(
            name = 'Day Two',
            date = timezone.now().date() + timedelta(1),
            first_race_time = time(12, 00),
            last_race_time = time(hour = 18, minute = 30),
        )
        cls.event.days.create(name = 'Finish', date = timezone.now().date() + timedelta(2))

    @staticmethod
    def crew_ready_button(event: types.AugmentedEvent, gender: Genders) -> str:
        """A helper function that renders a crew row."""
        return (
            template
            .Template('{% load fantasy_tags %}{% crew_ready_button event gender %}')
            .render(template.Context({'event': event, 'gender': gender}))
        )


    def test__crew_ready_button__no_crew_valid_flags(self) -> None:
        """Renders a standard button that directs the user to the sign in page."""

        # Remove crew-ready flags
        del self.event.mens_crew_ready
        del self.event.womens_crew_ready

        # Generate button
        html = self.crew_ready_button(self.event, Genders.WOMEN)

        # Test root
        market_link = reverse('fantasy:women', kwargs = {'event_tag': self.event.tag})
        button = parser(html)
        self.assertEqual(button.tag, 'a')
        self.assertEqual(
            button.get('href'),
            '{}?{}'.format(reverse('login'), urlencode({'next': market_link})),
        )
        self.assertIn('btn-primary', button.get('class', '').split())

        # Test containment
        self.assertInHTML('Sign in to compete', html)


    def test__crew_ready_button__no_crew_valid_flags_after_racing(self) -> None:
        """Renders a standard button that directs the user to the sign in page."""

        # Remove crew-ready flags
        del self.event.mens_crew_ready
        del self.event.womens_crew_ready

        # Generate button
        self.event.days.update(date = db.F('date') - timedelta(2))
        html = self.crew_ready_button(self.event, Genders.WOMEN)

        # Test root
        market_link = reverse('fantasy:women', kwargs = {'event_tag': self.event.tag})
        button = parser(html)
        self.assertEqual(button.tag, 'a')
        self.assertEqual(
            button.get('href'),
            '{}?{}'.format(reverse('login'), urlencode({'next': market_link})),
        )
        self.assertIn('btn-primary', button.get('class', '').split())

        # Test containment
        self.assertInHTML('Sign in for your team', html)


    def test__crew_ready_button__crew_ready(self) -> None:
        """Renders a success message & button that directs the user to the correct market page."""

        # Generate button
        self.event.mens_crew_ready = True
        self.event.womens_crew_ready = True
        html = self.crew_ready_button(self.event, Genders.WOMEN)

        # Test root
        button = parser(html)
        self.assertEqual(button.tag, 'a')
        self.assertEqual(
            button.get('href'),
            reverse('fantasy:women', kwargs = {'event_tag': self.event.tag}),
        )
        self.assertIn('btn-success', button.get('class', '').split())

        # Test containment
        self.assertInHTML('Ready to race', html)


    def test__crew_ready_button__crew_not_ready_day_one(self) -> None:
        """Renders a danger message & button that directs the user to the correct market page."""

        # Generate button
        self.event.mens_crew_ready = True
        self.event.womens_crew_ready = False
        date_shift = timezone.localtime().date() - self.event.first_day.date + timedelta(days = 1)
        self.event.days.update(date = db.F('date') + date_shift)
        html = self.crew_ready_button(self.event, Genders.WOMEN)

        # Test root
        button = parser(html)
        self.assertEqual(button.tag, 'a')
        self.assertEqual(
            button.get('href'),
            reverse('fantasy:women', kwargs = {'event_tag': self.event.tag}),
        )
        self.assertIn('btn-danger', button.get('class', '').split())

        # Test containment
        self.assertInHTML('Entry incomplete', html)


    @patching.localtime_time(time(18, 30), timedelta(minutes = -1))
    def test__crew_ready_button__crew_not_ready_day_two(self, timezone_mock: Mock) -> None:
        """Renders a danger message & button that directs the user to the correct market page.

        Test is possibly fragile and time-dependent, due to changing market status.
        """

        # Generate button
        self.event.mens_crew_ready = True
        self.event.womens_crew_ready = False

        date_shift = timezone.localtime().date() - self.event.first_day.date - timedelta(1)
        self.event.days.update(date = db.F('date') + date_shift)

        html = self.crew_ready_button(self.event, Genders.WOMEN)

        # Test root
        button = parser(html)
        self.assertEqual(button.tag, 'a')
        self.assertEqual(
            button.get('href'),
            reverse('fantasy:women', kwargs = {'event_tag': self.event.tag}),
        )
        self.assertIn('btn-danger', button.get('class', '').split())

        # Test containment
        self.assertInHTML('Subs required', html)


    def test__crew_ready_button__event_finished(self) -> None:
        """Renders a standard button that directs the user to the correct market page."""

        # Generate button
        self.event.days.update(date = db.F('date') - timedelta(2))
        self.event.mens_crew_ready = True
        self.event.womens_crew_ready = False
        html = self.crew_ready_button(self.event, Genders.WOMEN)

        # Test root
        button = parser(html)
        self.assertEqual(button.tag, 'a')
        self.assertEqual(
            button.get('href'),
            reverse('fantasy:women', kwargs = {'event_tag': self.event.tag}),
        )
        self.assertIn('btn-primary', button.get('class', '').split())

        # Test containment
        self.assertInHTML('View final crew', html)



class Test__Display_Entry_Trophies(TestCase):
    fixtures = ['dev_event', 'dev_team']

    event: models.Event
    team: models.Team

    @classmethod
    def setUpTestData(cls) -> None:
        cls.event = exists(models.Event.objects.first())
        cls.team = exists(models.Team.objects.first())
        cls.event.fantasies.create(team = cls.team)


    @staticmethod
    def swan_image(trophy: models.EventTrophy.Types) -> str:
        """A helper function that renders a swan icon."""
        return (
            template
            .Template('{% load fantasy_tags %}{{ trophy|swan_image:label }}')
            .render(template.Context({'trophy': trophy, 'label': trophy.label}))
        )


    def make_entry(
        self,
        overall_rank: int,
        trophies: list[models.EventTrophy.Types] = [],
    ) -> models.GameEntry:
        """A helper function that prepares an entry with trophy & rank information."""

        entry = self.event.fantasies.get(team = self.team)
        entry.overall_rank = overall_rank
        entry.event._team_trophies = [self.team.trophies.create(
            event = self.event,
            type = trophy,
        ) for trophy in trophies]
        return entry


    def test__trophies__specific_trophies(self) -> None:
        """Shows all specific trophies listed, regardless of possible conflicts."""

        entry = self.make_entry(
            overall_rank = 1,
            trophies = [
                models.EventTrophy.Types.GOLDEN_SWAN,
                models.EventTrophy.Types.SILVER_SWAN,  # Normally not awarded with #1
                models.EventTrophy.Types.GOLDEN_COB,
                models.EventTrophy.Types.STEADY_SWAN,
                models.EventTrophy.Types.JESTER_SWAN,
            ],
        )

        output = tags.display_entry_trophies(entry)
        self.assertInHTML(self.swan_image(models.EventTrophy.Types.GOLDEN_SWAN), output)
        self.assertInHTML(self.swan_image(models.EventTrophy.Types.SILVER_SWAN), output)
        self.assertInHTML(self.swan_image(models.EventTrophy.Types.GOLDEN_COB), output)
        self.assertInHTML(self.swan_image(models.EventTrophy.Types.STEADY_SWAN), output)
        self.assertInHTML(self.swan_image(models.EventTrophy.Types.JESTER_SWAN), output)


    def test__trophies__top_five(self) -> None:
        """Shows both the top-5 and top-10 trophy for those finishing in positions 1 -> 5."""

        for overall_ranking in range(1, 6):
            with self.subTest(overall_ranking = overall_ranking):

                entry = self.make_entry(overall_rank = overall_ranking)

                output = tags.display_entry_trophies(entry)
                self.assertIn('Top Five Finisher', output)
                self.assertIn('Top Ten Finisher', output)


    def test__trophies__top_ten(self) -> None:
        """Shows only the top-10 trophy for those finishing in positions 6 -> 10."""

        for overall_ranking in range(6, 11):
            with self.subTest(overall_ranking = overall_ranking):

                entry = self.make_entry(overall_rank = overall_ranking)

                output = tags.display_entry_trophies(entry)
                self.assertNotIn('Top Five Finisher', output)
                self.assertIn('Top Ten Finisher', output)


    def test__trophies__outside_top_ten(self) -> None:
        """Does not show either the top-5 or top-10 trophies for those finishing lower down."""

        entry = self.make_entry(overall_rank = 11)

        output = tags.display_entry_trophies(entry)
        self.assertNotIn('Top Five Finisher', output)
        self.assertNotIn('Top Ten Finisher', output)



class Test__Crew_List_Finances(TestCase):

    finances: types.GenderFinances = {'budget': 1500, 'crew_value': 1200, 'balance': 300}

    def crew_list_finances(self, rank: int | None = None, entries: int | None = None) -> str:
        """A helper function that renders the crew list finances."""
        return (
            template
            .Template((
                '{% load fantasy_tags %}'
                + '{% crew_list_finances title finances rank entries %}'
            ))
            .render(template.Context({
                'title': 'Overall',
                'finances': self.finances,
                'rank': rank,
                'entries': entries,
            }))
        )


    def test__no_rank(self) -> None:
        """Does not display a rank row if no rank is provided."""

        self.assertNotIn('badge', self.crew_list_finances())


    def test__rank(self) -> None:
        """Displays the rank, out of the number of entries, if one is provided."""

        self.assertInHTML(
            '<div class="badge badge-light">15th of 359</div>',
            self.crew_list_finances(15, 359),
        )


    def test__figures(self) -> None:
        """Displays the budget, crew value and balance, each under the title."""

        html = self.crew_list_finances()

        self.assertInHTML('<div class="flex-grow-1"><strong>Overall Budget:</strong></div>', html)
        self.assertInHTML(f'<div><strong>{tags.currency(1500)}</strong></div>', html)
        self.assertInHTML('<div class="flex-grow-1">Overall Crew Value:</div>', html)
        self.assertInHTML(f'<div>{tags.currency(1200)}</div>', html)
        self.assertInHTML('<div class="flex-grow-1">Overall Balance:</div>', html)
        self.assertInHTML(f'<div>{tags.currency(300)}</div>', html)

