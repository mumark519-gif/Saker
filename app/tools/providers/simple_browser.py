from app.services import work_browser
from app.tools.providers.browser_base import (
    BrowserProvider,
)


class SimpleBrowserProvider(
    BrowserProvider
):

    def read_page(
        self,
        url: str,
    ):
        return work_browser.fetch(url).text
