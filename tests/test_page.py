"""The page in a real browser. See Site in conftest.py: nothing here uses the internet."""

import re

import pytest
from playwright.sync_api import expect

FORECAST = "https://weather.gc.ca/marine/region_e.html?mapID=14"


def headline(page):
    return page.get_by_role("heading", level=1)


def row(page, name):
    return page.get_by_role("row").filter(has=page.get_by_role("button", name=name))


def make_very_rough(site, buoy_id):
    site.buoy(buoy_id)["sea_state"] = "very_rough"


def test_starts_with_st_johns(site):
    page = site.open()
    expect(headline(page)).to_have_text("Rough off St. John's")
    sentence = page.get_by_text("Waves are 3.7 m, even though the wind is only 11 km/h.")
    expect(sentence).to_be_visible()
    expect(page.get_by_text("Measured 12:30 a.m.", exact=True)).to_be_visible()
    expect(page.locator("tbody").get_by_role("row")).to_have_count(4)
    st_johns = row(page, "St. John's")
    for text in ("Rough", "3.7 m", "11 km/h", "from WSW", "3.4 °C"):
        expect(st_johns).to_contain_text(text)


def test_picking_a_buoy_with_the_mouse(site):
    page = site.open()
    expect(page.get_by_role("button", name="St. John's")).to_have_attribute("aria-pressed", "true")
    row(page, "Holyrood").get_by_text("Settled").click()  # anywhere in the row works
    expect(headline(page)).to_have_text("Settled at Holyrood")
    expect(page.get_by_role("button", name="Holyrood")).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_role("button", name="St. John's")).to_have_attribute("aria-pressed", "false")


def test_picking_a_buoy_with_the_keyboard(site):
    page = site.open()
    button = page.get_by_role("button", name="Holyrood")
    button.focus()
    page.keyboard.press("Enter")
    expect(headline(page)).to_have_text("Settled at Holyrood")
    expect(button).to_be_focused()


def test_no_red_bar_when_nothing_is_very_rough(site):
    page = site.open()
    expect(headline(page)).to_have_text("Rough off St. John's")
    expect(page.get_by_text("Very rough seas")).to_have_count(0)


def test_the_red_bar_names_every_very_rough_buoy(site):
    make_very_rough(site, "st-johns")
    make_very_rough(site, "mamka")
    page = site.open()
    bar = page.get_by_text("Very rough seas: St. John's and MAMKA")
    expect(bar).to_be_visible()
    page.get_by_role("button", name="Holyrood").click()
    expect(headline(page)).to_have_text("Settled at Holyrood")
    expect(bar).to_be_visible()


def test_a_missing_value_says_so(site):
    expect(row(site.open(), "Holyrood")).to_contain_text("No reading")


def test_a_silent_buoy_shows_no_numbers(site):
    page = site.open()
    silent = row(page, "Red Island Shoal")
    expect(silent).to_contain_text("Not reporting")
    expect(silent).to_contain_text("Since 23 January 2026")
    assert not re.search(r"\d\s*(m|km/h|°C)\b", silent.inner_text())
    page.get_by_role("button", name="Red Island Shoal").click()
    expect(page.get_by_text("Measured 5:27 a.m. on 23 January 2026")).to_be_visible()


def test_a_delayed_buoy_gives_its_last_reading(site):
    site.buoy("mamka").update(
        reporting="delayed", sea_state=None, latest=None, last_reading_at="2026-12-11T23:00:00Z"
    )
    delayed = row(site.open(), "MAMKA")
    expect(delayed).to_contain_text("Updates delayed")
    expect(delayed).to_contain_text("Last reading 7:30 p.m. on 11 December 2026")


def test_a_buoy_we_have_never_heard_from(site):
    site.buoy("mamka").update(
        reporting="not_reporting", sea_state=None, latest=None, last_reading_at=None
    )
    expect(row(site.open(), "MAMKA")).to_contain_text("No readings yet")


def test_says_when_our_updates_are_late(site):
    site.all_buoys.update(updates_late=True, last_checked_at="2026-12-12T00:30:00Z")
    expect(site.open().locator("body")).to_contain_text(
        "Our updates are running late. Last checked at 9:00 p.m. on 11 December 2026."
    )


def test_a_failed_first_load_can_be_tried_again(site):
    site.api_works = False
    page = site.open()
    expect(headline(page)).to_have_text("We can't load the readings")
    site.api_works = True
    page.get_by_role("button", name="Try again").click()
    expect(headline(page)).to_have_text("Rough off St. John's")
    expect(page.get_by_role("button", name="Try again")).to_be_hidden()


def test_a_failed_refresh_keeps_the_readings(site):
    page = site.open()
    expect(headline(page)).to_have_text("Rough off St. John's")
    site.api_works = False
    page.clock.run_for("05:01")
    notice = page.get_by_text("Couldn't refresh. These readings are from 12:30 a.m.")
    expect(notice).to_be_visible()
    expect(row(page, "St. John's")).to_contain_text("3.7 m")
    site.api_works = True
    page.clock.run_for("05:01")
    expect(notice).to_be_hidden()


def test_a_refresh_shows_new_readings(site):
    page = site.open()
    expect(headline(page)).to_have_text("Rough off St. John's")
    site.buoy("st-johns")["headline"] = "Settled off St. John's"
    page.clock.run_for("05:01")
    expect(headline(page)).to_have_text("Settled off St. John's")


def test_readings_over_four_hours_old_are_taken_down(site):
    make_very_rough(site, "st-johns")
    page = site.open()
    expect(page.get_by_text("Very rough seas")).to_be_visible()
    site.api_works = False
    page.clock.fast_forward("03:32:00")  # the reading was already half an hour old
    expect(headline(page)).to_have_text("Waiting for new readings from St. John's")
    expect(page.get_by_text("The last reading we have is from 12:30 a.m.")).to_be_visible()
    expect(page.get_by_text("Very rough seas")).to_have_count(0)
    assert not re.search(r"\d\s*(m|km/h|°C)\b", row(page, "St. John's").inner_text())


@pytest.mark.browser_context_args(timezone_id="Asia/Tokyo")
def test_times_are_newfoundland_times_everywhere(site):
    expect(site.open().get_by_text("Measured 12:30 a.m.", exact=True)).to_be_visible()


@pytest.mark.browser_context_args(viewport={"width": 360, "height": 740})
def test_fits_a_small_phone(site):
    make_very_rough(site, "st-johns")
    site.all_buoys["updates_late"] = True
    page = site.open()
    expect(headline(page)).to_have_text("Rough off St. John's")
    assert page.evaluate("document.documentElement.scrollWidth") == 360
    expect(row(page, "St. John's")).to_contain_text("3.4 °C")


def test_points_to_the_official_forecast(site):
    footer = site.open().get_by_role("contentinfo")
    expect(footer).to_contain_text("Not for navigation or safety decisions")
    expect(footer.get_by_role("link", name="marine forecast")).to_have_attribute("href", FORECAST)


def test_text_from_the_api_is_never_run_as_code(site):
    site.buoy("st-johns")["headline"] = "<img src=x onerror=alert(1)>"
    page = site.open()
    expect(headline(page)).to_have_text("<img src=x onerror=alert(1)>")
