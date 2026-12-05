from typing import Any, Protocol, cast
from urllib.parse import urlencode

from mcp_server import MCPToolset
from django.http import QueryDict

from fantasy.constants import GENDERS_OVERALL, Series, Genders, money
from fantasy import models, views
from fantasy.management import optimal_crews


class _EventJsonView(Protocol):
    """The subset of an `EventBase` view needed to render it to JSON."""

    def __init__(self, **kwargs: Any) -> None:
        ...

    def get_context_data(self) -> views.ContextDict:
        ...

    def convert_to_json(self, context: views.ContextDict) -> views.JsonOutput:
        ...


class FantasyBumpsMCP(MCPToolset):
    """A basic MCP for Fantasy Bumps, mirroring the behaviour of the read-only JSON API"""

    def _get_event_json(
        self,
        view_class: type[_EventJsonView],
        series: Series,
        year: int,
        view_kwargs: dict[str, Any] | None = None,
        get_params: dict[str, str] | None = None,
    ) -> views.JsonOutput:
        """Builds a request for an event view and returns its JSON representation."""

        assert self.request is not None  # Needed for MyPy
        if get_params is not None:
            self.request.GET = QueryDict(urlencode(get_params))

        view = view_class(
            object = models.Event.objects.get(series=series, year=year),
            kwargs = view_kwargs or {},
            request = self.request,
        )
        return view.convert_to_json(view.get_context_data())


    def list_events(self) -> list[views.JsonOutput]:
        """Retrieve a list of all events."""

        assert self.request is not None  # Needed for MyPy
        view = views.IndexView(request = self.request)

        return cast(
            list[views.JsonOutput],
            view.convert_to_json(view.get_context_data())['events'],
        )


    def get_event_details(self, series: Series, year: int) -> views.JsonOutput:
        """Retrieve details and crew popularity for an event, using the series and year."""
        return self._get_event_json(views.EventView, series, year)


    def get_event_market(self, series: Series, year: int, gender: Genders) -> views.JsonOutput:
        """Retrieve current market information for an event, using the series, year, and gender -
        including start order, prices, popularity, and possible payouts."""
        return self._get_event_json(
            views.MarketView,
            series,
            year,
            view_kwargs = {'gender': gender},
        )


    def get_event_leaderboard(
        self,
        series: Series,
        year: int,
        gender: Genders | None = None,
        invalid_entries: bool = True,
        allow_subs: bool = True,
        returners: bool = True,
    ) -> views.JsonOutput:
        """Retrieve the leaderboard data for a given series, year, and set of filters.

        - gender (when specified) ranks teams by their men's or women's performance.
        - gender (when omitted) ranks teams by overall performance (men & women combined).

        - invalid_entries (when false) excludes teams with an incomplete entry on their first day.
        - allow_subs (when false) excludes teams that have used a substitute athlete.
        - returners (when false) excludes teams that entered a previous event.

        The default behaviour is to sort by the overall ranking and include all teams."""
        return self._get_event_json(
            views.LeaderboardView,
            series,
            year,
            view_kwargs = {'gender': gender or GENDERS_OVERALL},
            get_params = {
                'invalid-entries': 'true' if invalid_entries else 'false',
                'allow-subs': 'true' if allow_subs else 'false',
                'returners': 'true' if returners else 'false',
            },
        )


    def get_team_entry_history(self, team_name: str) -> views.JsonOutput:
        """Retrieve a team's entry history across all events - finances, rankings, status, and
        trophies - using the team name. Entries to events still in progress are provisional and
        flagged with event_finished = False. For these events, rankings are not given until after
        the first day of racing and substitute usage is not set until after the second day.
        Trophies are not awarded until the event has finished. Use get_event_team_crews for the
        crew lists of a specific entry and a breakdown of the payouts earned."""

        assert self.request is not None  # Needed for MyPy
        view = views.TeamProfileView(
            object = models.Team.objects.select_related('user').get(user__username = team_name),
            kwargs = {'team_name': team_name},
            request = self.request,
        )
        return view.convert_to_json(view.get_context_data())


    def get_event_team_crews(self, series: Series, year: int, team_name: str) -> views.JsonOutput:
        """Retrieve crew lists, finances, and payouts for a team's entry to an event,
        using the series, year, and team name."""
        return self._get_event_json(
            views.TeamCrewsView,
            series,
            year,
            view_kwargs = {'team_name': team_name},
        )


    def bonus_get_optimal_crew(
        self,
        series: Series,
        year: int,
        day_number: int,
        gender: Genders,
        budget: int = money.INITIAL_BALANCE,
    ) -> optimal_crews.FinalSelection.Json:
        """Calculates the best possible crew picks for a day of racing, using the series, year, day
        number, and budget. Day number should be in the range 1 to 4, except for Lent
        events when 1 to 5 is acceptable. The starting budget, if provided, must be at least 180,
        and if it is not provided, the default starting budget is used. Either way, the value used
        is returned as `starting_budget`. Can only be calculated after the day's results are
        available and cannot be calculated for an event's active day or future days. Coaching
        competition payouts are not included."""

        if budget < 9 * money.PRICE_MIN:
            raise ValueError(f'The budget must be at least {9 * money.PRICE_MIN}')

        event = models.Event.objects.get(series = series, year = year)

        all_days = event.days.filter(first_race_time__isnull = False)
        if not 1 <= day_number <= all_days.count():
            message = f'The day number must be in the range 1 to {all_days.count()} for this event'
            raise ValueError(message)

        days = all_days.filter(advanced = True)
        if day_number > len(days):
            raise ValueError('The requested day does not have results yet')

        return optimal_crews.get_optimal_crew(days[day_number - 1], gender, budget).json()


    def bonus_get_optimal_campaign(
        self,
        series: Series,
        year: int,
        gender: Genders,
    ) -> optimal_crews.Campaign.Json:
        """Calculates the best possible crew selections for each day of an event, using the series,
        year, and gender. Payouts are compounded across the week using the best possible result
        from one day to feed the next day, starting from the standard starting budget. If the
        event has a coaching competition, the best coach to pick is chosen as part of the
        campaign. For events in progress, only days which have already raced are included."""

        event = models.Event.objects.get(series = series, year = year)
        return optimal_crews.get_optimal_campaign(event, gender).json()

