from . import views
from .page import Page
from ..core.ports import DownloadError, ModelFiles


def fetch(page: Page, files: ModelFiles):
    """Before anything else: every page needs the models. Closing the app leaves what has come for the next time."""
    page.open()
    page.show(views.fetch_ask(files.missing()))
    while True:
        while page.wait("fetch", "back").name != "fetch":
            pass
        shown = None
        try:
            for have, total in files.fetch():
                if shown != (shown := round(have / 1e8)):
                    page.show(views.fetching(have, total))
                page.poll("back")
            return
        except DownloadError as e:
            page.show(views.fetch_failed(e))
