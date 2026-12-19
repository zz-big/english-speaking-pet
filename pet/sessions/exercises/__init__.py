"""Exercise types. Importing the package registers the built-in ones."""
from . import choose, fill, flash, order, say  # noqa: F401
from .base import (EXERCISES, KNOWN, MISSED, REPORTED, RIGHT, UNJUDGED, Exercise, Graded, Known,  # noqa: F401
                   Outcome, Reported, Typing, Unjudged, register, reviews)
