"""test_idle.py - Tests that a forgotten tab pauses but a busy one never does."""

import re
import subprocess
from pathlib import Path

import pytest
import requests
from playwright.sync_api import Page, expect
from requests.adapters import HTTPAdapter, Retry

URL = "http://localhost:8502"
PAUSED = re.compile("/paused$")


@pytest.fixture(scope="module", autouse=True)
def idle_page():
    """Start the small test page and close it when the tests finish."""
    page = Path(__file__).with_name("idle_page.py")
    server = subprocess.Popen(
        ["streamlit", "run", page, "--server.port=8502", "--server.headless=true"]
    )
    with requests.Session() as session:
        retries = Retry(connect=10, backoff_factor=0.2)
        session.mount("http://", HTTPAdapter(max_retries=retries))
        session.get(f"{URL}/_stcore/health", timeout=5)
    yield
    server.terminate()
    server.wait(timeout=10)


@pytest.fixture
def tab(page: Page):
    """Open the test page with a pretend clock."""
    page.clock.install()
    page.goto(URL)
    page.wait_for_function("window.idleTimer !== undefined")
    return page


def leave_alone(tab: Page, minutes: int) -> None:
    """Pretend nobody touched the page for this many minutes."""
    tab.clock.fast_forward(minutes * 60 * 1000)
    tab.wait_for_timeout(500)


def type_comment(tab: Page) -> None:
    """Type a comment without sending it."""
    tab.get_by_label("Comment").press_sequentially("Late")


def type_date(tab: Page) -> None:
    """Change a date without leaving the box."""
    tab.get_by_role("spinbutton").first.press("ArrowUp")


def open_edit(tab: Page) -> None:
    """Open the pop-up that has a Save button."""
    tab.get_by_role("button", name="Edit").click()
    expect(tab.get_by_role("button", name="Save")).to_be_visible()


def open_reject(tab: Page) -> None:
    """Open the box that asks for a reason."""
    tab.get_by_role("button", name="Reject").click()
    expect(tab.get_by_label("Reason")).to_be_visible()


def start_upload(tab: Page) -> None:
    """Start an upload that never finishes."""
    tab.route("**/upload_file/**", lambda _route: None)
    sheet = {"name": "sheet.xlsx", "mimeType": "", "buffer": b"flying"}
    tab.locator("input[type=file]").set_input_files(sheet)


def pick_template(tab: Page) -> None:
    """Choose a template but forget to store it."""
    tab.locator("input[type=file]").set_input_files(__file__)
    expect(tab.get_by_role("button", name="Store template")).to_be_visible()


def test_code_box_waits_half_an_hour(tab):
    """Someone waiting for an emailed code gets 30 minutes."""
    tab.get_by_role("button", name="Email code").click()
    expect(tab.get_by_label("Code")).to_be_visible()
    leave_alone(tab, 28)
    expect(tab).not_to_have_url(PAUSED)
    leave_alone(tab, 3)
    expect(tab).to_have_url(PAUSED)


def test_idle_tab_pauses_after_15_minutes(tab):
    """Moving the mouse starts the 15 minutes again."""
    leave_alone(tab, 14)
    tab.mouse.move(100, 100)
    leave_alone(tab, 14)
    expect(tab).not_to_have_url(PAUSED)
    leave_alone(tab, 2)
    expect(tab).to_have_url(PAUSED)


@pytest.mark.parametrize(
    "busy",
    [type_comment, type_date, open_edit, open_reject, start_upload, pick_template],
)
def test_busy_tab_never_pauses(tab, busy):
    """Unsaved changes and running uploads keep the tab open."""
    busy(tab)
    leave_alone(tab, 60)
    expect(tab).not_to_have_url(PAUSED)
