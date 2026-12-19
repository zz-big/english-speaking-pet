"""Exercise types. Importing the package registers the built-in ones."""
from . import choose, fill, flash, order, say  # noqa: F401
from .base import (EXERCISES, MISSED, REPORTED, RIGHT, UNJUDGED, Exercise, Graded, Outcome, Reported,  # noqa: F401
                   Typing, Unjudged, register, reviews)
