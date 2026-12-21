from typing import TypedDict
from argparse import ArgumentParser

from django.core.management.base import BaseCommand
from typing_extensions import Unpack

from integrations import live_bumps

from . import parsers


class WipeArgs(TypedDict):
    series: str
    year: int


class Command(BaseCommand):
    help = 'Wipes an event on Live Bumps.'

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument(
            'series',
            choices = parsers.oxford_series_reverser.keys(),
            help = "The target event's series",
        )
        parser.add_argument(
            'year',
            type = int,
            help = "The target event's year.",
        )


    def handle(self, **kwargs: Unpack[WipeArgs]) -> None:
        live_bumps.wipe_positions(parsers.oxford_series_reverser[kwargs['series']], kwargs['year'])

