"""Exercise types. Importing the package registers the built-in ones."""
from . import choose, fill, flash, order, say  # noqa: F401
from .base import (EXERCISES, KNOWN, MISSED, REPORTED, RIGHT, UNJUDGED, Exercise, Score, Known,  # noqa: F401
                   Settled, Reported, Typing, Unjudged, register, reviews)
