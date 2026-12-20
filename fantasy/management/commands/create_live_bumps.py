from typing import TypedDict
from argparse import ArgumentParser
import logging

from django.core.management.base import BaseCommand
from typing_extensions import Unpack

from integrations import live_bumps

from ...constants import Locations
from . import parsers

logging.basicConfig(level = logging.INFO)
logger = logging.getLogger('fantasy.create_live_bumps')

series_reverser = {
    series.label.lower(): series
    for series, location in parsers.series_location_map.items()
    if location == Locations.OXFORD
}

# Live Bumps is the destination, so cannot also be a source
start_order_sources = parsers.location_event_sources_map[Locations.OXFORD].copy()
start_order_sources.remove(parsers.Sources.LIVE)

crew_list_sources = parsers.location_crew_list_sources_map[Locations.OXFORD].copy()
crew_list_sources.remove(parsers.Sources.LIVE)


class CreateArgs(TypedDict):
    series: str
    year: int
    source: str
    crew_lists: str


class Command(BaseCommand):
    help = 'Creates an event on Live Bumps, with its start order and crew lists.'

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument(
            'series',
            choices = series_reverser.keys(),
            help = "The event's series",
        )
        parser.add_argument(
            'year',
            type = int,
            help = "The event's year.",
        )
        parser.add_argument(
            '--source',
            choices = [source.value for source in start_order_sources],
            default = start_order_sources[0].value,
            help = 'The source of start order data (default: {})'.format(
                start_order_sources[0].value,
            ),
        )
        parser.add_argument(
            '--crew-lists',
            choices = [source.value for source in crew_list_sources],
            default = crew_list_sources[0].value,
            help = 'The source of crew list data (default: {})'.format(
                crew_list_sources[0].value,
            ),
        )


    def handle(self, **kwargs: Unpack[CreateArgs]) -> None:

        # Parse series data source inputs
        series = series_reverser[kwargs['series']]
        event_source = parsers.get_validated_start_order_source(Locations.OXFORD, kwargs['source'])
        crew_list_source = parsers.get_validated_crew_list_source(
            Locations.OXFORD,
            kwargs['crew_lists'],
        )

        logger.info('Creating {} {} on Live Bumps using `{}` and `{}` as sources'.format(
            series.label,
            kwargs['year'],
            event_source['source'],
            crew_list_source['source'],
        ))

        # Create event and load data
        live_bumps.create_event(
            series,
            kwargs['year'],
            event_source['function'](series, kwargs['year'], 1),
        )
        live_bumps.write_crew_lists(
            series,
            kwargs['year'],
            crew_list_source['function'](series, kwargs['year']),
        )

