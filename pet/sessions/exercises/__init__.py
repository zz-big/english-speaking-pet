"""Exercise types. Importing the package registers the built-in ones."""
from . import choose, fill, flash, order, say  # noqa: F401
from .base import EXERCISES, MISSED, RIGHT, Exercise, Outcome, Typing, register, reviews  # noqa: F401
