"""The page in a real browser. See Site in conftest.py: nothing here uses the internet."""

import re

import pytest
from playwright.sync_api import Error, expect

from tests.helpers import empty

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
    expect(page.locator("#buoys tbody").get_by_role("row")).to_have_count(4)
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
    expect(page.get_by_text("Latest")).to_have_count(0)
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


def test_screen_readers_hear_the_headline_only_when_it_changes(site):
    page = site.open()
    expect(page.get_by_role("heading", level=1)).to_have_text("Rough off St. John's")
    page.evaluate("""
      window.changes = 0;
      new MutationObserver((all) => { changes += all.length; })
        .observe(document.querySelector("[aria-live]"), { childList: true, subtree: true });
    """)
    page.clock.run_for(4 * 60 * 1000)
    assert page.evaluate("changes") == 0
    page.locator("#buoys").get_by_role("button", name="MAMKA").click()
    page.wait_for_function("changes > 0")


# --- charts ---


def charts(page):
    return page.get_by_role("figure")


def chart(page, title):
    return charts(page).filter(has_text=title)


def plot(page, title):
    return chart(page, title).get_by_role("slider")


def line_pieces(page, name):
    """How many separate pieces a line is drawn in."""
    return page.locator(f"[data-line={name}]").get_attribute("d").count("M")


def test_three_charts_for_the_chosen_buoy(site):
    page = site.open()
    expect(page.get_by_role("heading", name="Readings from St. John's")).to_be_visible()
    expect(charts(page)).to_have_count(3)
    expect(chart(page, "Wave height")).to_contain_text("Latest 3.7 m")
    expect(chart(page, "Wind speed")).to_contain_text("Latest 11 km/h")
    expect(chart(page, "Temperature")).to_contain_text("Air 1.5 °C")
    expect(chart(page, "Temperature")).to_contain_text("Water 3.4 °C")


def test_the_note_says_what_each_point_is(site):
    page = site.open()
    for button, note in [
        ("24 hours", "Every reading"),
        ("3 days", "Highest in each hour"),
        ("7 days", "Highest in each 3 hours"),
        ("30 days", "Highest in each 12 hours"),
    ]:
        page.get_by_role("button", name=button).click()
        expect(page.get_by_text(note, exact=True)).to_be_visible()
        expect(page.get_by_role("button", name=button)).to_have_attribute("aria-pressed", "true")


def test_an_empty_group_is_a_gap_in_the_line(site):
    page = site.open()
    expect(charts(page)).to_have_count(3)
    assert line_pieces(page, "wave_height_m") == 1
    site.changes["holyrood"] = lambda point, number: number == 20 and empty(point)
    page.get_by_role("button", name="Holyrood").click()
    expect(page.get_by_role("heading", name="Readings from Holyrood")).to_be_visible()
    assert line_pieces(page, "wave_height_m") == 2


def test_a_long_pause_is_a_gap_when_every_reading_is_shown(site):
    def pause(point, number):
        if "2026-12-11T12:00:00Z" < point["time"] < "2026-12-11T14:31:00Z":
            point["time"] = "2026-12-11T12:00:00Z"  # no reading came in between

    site.changes["st-johns"] = pause
    page = site.open()
    page.get_by_role("button", name="24 hours").click()
    expect(page.get_by_text("Every reading", exact=True)).to_be_visible()
    assert line_pieces(page, "wave_height_m") == 2


def test_pointing_at_one_chart_shows_that_time_on_all_three(site):
    page = site.open()
    expect(charts(page)).to_have_count(3)
    plot(page, "Wave height").hover()
    times = charts(page).locator("time")
    expect(times).to_have_count(3)
    assert len(set(times.all_inner_texts())) == 1
    assert re.search(r"\d+:30 [ap]\.m\. to \d+:30 [ap]\.m\.", times.first.inner_text())
    expect(chart(page, "Wave height")).to_contain_text(re.compile(r"tallest \d\.\d m"))
    expect(chart(page, "Wind speed")).to_contain_text(re.compile(r"gusts \d+ km/h"))
    page.mouse.move(0, 0)
    expect(times).to_have_count(0)


def test_arrow_keys_move_the_pointer(site):
    page = site.open()
    waves = plot(page, "Wave height")
    waves.focus()
    page.keyboard.press("ArrowLeft")
    first = charts(page).locator("time").first.inner_text()
    page.keyboard.press("ArrowLeft")
    earlier = charts(page).locator("time").first.inner_text()
    assert earlier != first
    page.keyboard.press("ArrowRight")
    expect(charts(page).locator("time").first).to_have_text(first)
    expect(waves).to_have_attribute("aria-valuetext", re.compile(re.escape(first)))


@pytest.mark.browser_context_args(has_touch=True)
def test_tapping_a_chart_shows_that_time(site):
    page = site.open()
    expect(charts(page)).to_have_count(3)
    plot(page, "Wave height").tap()
    expect(charts(page).locator("time")).to_have_count(3)
    page.wait_for_timeout(200)
    expect(charts(page).locator("time")).to_have_count(3)  # still there after lifting the finger
    page.get_by_role("button", name="Holyrood").tap()
    expect(charts(page).locator("time")).to_have_count(0)


def test_the_latest_reading_is_always_the_last_point(site):
    """On the hour, a new group starts before any reading has come in for it."""
    site.buoy("st-johns")["last_reading_at"] = "2026-12-12T03:30:00Z"
    site.changes["st-johns"] = lambda point, number: (
        point["time"] >= "2026-12-12T04:00:00Z" and empty(point)
    )
    page = site.open()
    page.get_by_role("button", name="3 days").click()
    expect(page.get_by_text("Highest in each hour", exact=True)).to_be_visible()
    page.get_by_text("Show as a table").click()
    rows = page.get_by_role("table", name="Readings").locator("tbody").get_by_role("row")
    expect(rows.nth(0)).to_contain_text("Sat 12 Dec, 12:00 a.m.")
    expect(rows.nth(1)).to_contain_text("11:30 p.m. to 12:30 a.m.")
    assert line_pieces(page, "wave_height_m") == 1


def test_charts_can_be_read_as_a_table(site):
    page = site.open()
    page.get_by_text("Show as a table").click()
    table = page.get_by_role("table", name="Readings")
    expect(table.get_by_role("columnheader")).to_have_text(
        ["Time", "Waves (m)", "Tallest wave (m)", "Wind (km/h)", "Gusts (km/h)", "Air (°C)",
         "Water (°C)"]
    )  # fmt: skip
    newest = table.locator("tbody").get_by_role("row").first
    expect(newest).to_contain_text("12:30 a.m.")
    expect(newest).to_contain_text("3.7")
    expect(newest).to_contain_text("11")


def test_a_silent_buoy_says_when_it_last_reported(site):
    page = site.open()
    page.get_by_role("button", name="Red Island Shoal").click()
    message = "No readings in this period. The last one was on 23 January 2026."
    expect(page.get_by_text(message)).to_be_visible()
    expect(charts(page)).to_have_count(0)
    expect(page.get_by_text("Show as a table")).to_be_hidden()
    page.get_by_role("button", name="St. John's").click()
    expect(charts(page)).to_have_count(3)


def test_a_missing_sensor_leaves_the_rest_of_the_chart(site):
    site.changes["holyrood"] = lambda point, number: point.update(water_temp_c=None)
    page = site.open()
    page.get_by_role("button", name="Holyrood").click()
    expect(chart(page, "Temperature")).to_contain_text("Water no reading")
    assert line_pieces(page, "air_temp_c") == 1


def test_a_late_answer_never_replaces_a_newer_choice(site):
    page = site.open()
    expect(charts(page)).to_have_count(3)
    site.held["holyrood"] = None
    with page.expect_request("**/holyrood/readings*"):
        page.get_by_role("button", name="Holyrood").click()
    page.get_by_role("button", name="MAMKA").click()
    mamka = page.get_by_role("heading", name="Readings from MAMKA")
    expect(mamka).to_be_visible()
    try:
        site.held["holyrood"]()
    except Error:
        pass  # the browser had already cancelled it, which is the point
    page.wait_for_timeout(300)
    expect(mamka).to_be_visible()


def test_charts_that_fail_to_load_say_so(site):
    page = site.open()
    expect(charts(page)).to_have_count(3)
    site.broken.add("holyrood")
    page.get_by_role("button", name="Holyrood").click()
    message = page.get_by_text("We couldn't load the charts for Holyrood.")
    expect(message).to_be_visible()
    expect(charts(page)).to_have_count(0)
    site.broken.clear()
    page.get_by_role("button", name="Try again").click()
    expect(page.get_by_role("heading", name="Readings from Holyrood")).to_be_visible()
    expect(message).to_be_hidden()


@pytest.mark.browser_context_args(viewport={"width": 360, "height": 740})
def test_labels_fit_on_a_small_phone(site):
    page = site.open()
    expect(charts(page)).to_have_count(3)
    for label in page.locator("figure svg text").all():
        box = label.bounding_box()
        assert 0 <= box["x"] and box["x"] + box["width"] <= 360 - 16, label.inner_html()
    expect(chart(page, "Wave height").get_by_text("Very rough")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth") == 360


def test_charts_are_drawn_only_once(site):
    site.page.add_init_script("""
      window.drawings = 0;
      new MutationObserver((changes) => {
        for (const { addedNodes } of changes)
          for (const node of addedNodes) if (node.parentNode?.matches?.(".plot")) drawings++;
      }).observe(document, { childList: true, subtree: true });
    """)
    page = site.open()
    expect(charts(page)).to_have_count(3)
    page.wait_for_timeout(500)
    assert page.evaluate("drawings") == 3
    page.set_viewport_size({"width": 700, "height": 800})
    page.wait_for_function("drawings === 6")  # a new width does need a new drawing


def test_side_labels_never_cover_the_lines_or_each_other(site):
    site.changes["st-johns"] = lambda point, number: point.update(
        air_temp_c=-3.0 if number < 20 else 0.2, water_temp_c=0.5
    )
    st_johns = next(b for b in site.all_buoys["buoys"] if b["id"] == "st-johns")
    st_johns["latest"].update(air_temp_c=0.2, water_temp_c=0.5)
    page = site.open()
    temperature = chart(page, "Temperature").locator("svg")
    line_end = temperature.locator("[data-line=air_temp_c]").bounding_box()
    boxes = []
    for word in ["Water", "Air", "0 °C"]:
        boxes.append(temperature.get_by_text(word, exact=True).bounding_box())
        assert boxes[-1]["x"] >= line_end["x"] + line_end["width"], word
    boxes.sort(key=lambda box: box["y"])
    for upper, lower in zip(boxes, boxes[1:], strict=False):
        assert upper["y"] + upper["height"] <= lower["y"] + 1


@pytest.mark.browser_context_args(viewport={"width": 360, "height": 740})
def test_pointing_never_moves_the_chart_on_a_phone(site):
    page = site.open()
    expect(charts(page)).to_have_count(3)
    for title in ["Wave height", "Wind speed", "Temperature"]:
        before = plot(page, title).evaluate("e => e.getBoundingClientRect().top + scrollY")
        plot(page, title).hover()
        expect(charts(page).locator("time")).to_have_count(3)
        assert plot(page, title).evaluate("e => e.getBoundingClientRect().top + scrollY") == before


# --- map ---

# Just enough of MapLibre to put our labels on the page. The real one needs the internet.
FAKE_MAPLIBRE = """
window.maplibregl = {
  Map: class {
    constructor(options) {
      this.options = options;
      this.event = window.mapEvents?.shift() ?? "style.load"; // what happens to this map
      window.fakeMap = this;
    }
    once(event, then) { if (event === this.event) then({}); }
    getStyle() { return { layers: [] }; }
    addControl() {}
    remove() { this.options.container.replaceChildren(); }
  },
  NavigationControl: class {},
  Marker: class {
    constructor({ element }) { this.element = element; }
    setLngLat() { return this; }
    addTo(map) { map.options.container.append(this.element); return this; }
  },
};
"""


def map_label(page, name):
    return page.locator("#map").get_by_role("button", name=name)


def test_the_page_works_without_the_map(site):
    page = site.open()
    expect(page.locator("#map")).to_have_text("The map couldn't load.")
    page.locator("#buoys").get_by_role("button", name="Holyrood").click()
    expect(page.get_by_role("heading", name="Readings from Holyrood")).to_be_visible()


def test_a_changed_map_library_is_never_run(site):
    site.map_library = "window.tampered = true"
    page = site.open()
    expect(page.locator("#map")).to_have_text("The map couldn't load.")
    assert page.evaluate("window.tampered") is None


def test_a_map_without_its_style_says_so(site):
    site.page.add_init_script(FAKE_MAPLIBRE + "window.mapEvents = ['error', 'error'];")
    page = site.open()
    expect(page.locator("#map")).to_have_text("The map couldn't load.")


def test_a_map_that_never_answers_says_so(site):
    site.page.add_init_script(FAKE_MAPLIBRE + "window.mapEvents = ['never', 'never'];")
    page = site.open()
    expect(charts(page)).to_have_count(3)
    for _ in range(2):  # it tries twice
        page.clock.run_for(20_000)
    expect(page.locator("#map")).to_have_text("The map couldn't load.")


def test_the_map_recovers_when_graphics_reset(site):
    site.page.add_init_script(FAKE_MAPLIBRE + "window.mapEvents = ['webglcontextlost'];")
    page = site.open()
    expect(page.locator("#map").get_by_role("button")).to_have_count(4)


def test_every_buoy_has_a_map_label(site):
    site.page.add_init_script(FAKE_MAPLIBRE)
    page = site.open()
    expect(page.locator("#map").get_by_role("button")).to_have_count(4)
    st_johns = map_label(page, "St. John's, rough, waves 3.7 m")
    expect(st_johns).to_have_attribute("aria-pressed", "true")
    expect(st_johns).to_contain_text("3.7 m")
    silent = map_label(page, "Red Island Shoal, not reporting")
    assert not re.search(r"\d", silent.inner_text() + silent.get_attribute("aria-label"))


def test_picking_a_map_label_selects_that_buoy(site):
    site.page.add_init_script(FAKE_MAPLIBRE)
    page = site.open()
    label = map_label(page, "MAMKA")
    label.focus()
    page.keyboard.press("Enter")
    expect(page.get_by_role("heading", name="Readings from MAMKA")).to_be_visible()
    expect(label).to_have_attribute("aria-pressed", "true")
    expect(label).to_be_focused()
    expect(map_label(page, "St. John's")).to_have_attribute("aria-pressed", "false")


def test_map_labels_drop_numbers_that_became_too_old(site):
    site.page.add_init_script(FAKE_MAPLIBRE)
    page = site.open()
    expect(map_label(page, "St. John's")).to_contain_text("3.7 m")
    site.api_works = False
    page.clock.run_for(5 * 60 * 60 * 1000)
    expect(map_label(page, "St. John's, updates delayed")).to_be_visible()
    expect(map_label(page, "St. John's")).not_to_contain_text("3.7")


def test_scrolling_the_page_never_moves_the_map(site):
    site.page.add_init_script(FAKE_MAPLIBRE)
    page = site.open()
    expect(page.locator("#map").get_by_role("button")).to_have_count(4)
    assert page.evaluate("fakeMap.options.scrollZoom") is False
    assert page.evaluate("fakeMap.options.cooperativeGestures") is True  # touch needs two fingers


@pytest.mark.parametrize("width", [1000, 1120, 1280])
def test_the_table_fits_beside_the_map(site, width):
    site.page.set_viewport_size({"width": width, "height": 800})
    page = site.open()
    expect(row(page, "St. John's")).to_contain_text("3.7 m")
    fits = "e => e.scrollWidth <= e.clientWidth"
    column = page.locator("#conditions > div").first
    assert column.evaluate(fits)
    site.api_works = False
    page.clock.run_for(5 * 60 * 60 * 1000)  # now every row has its longest words
    expect(row(page, "St. John's")).to_contain_text("Updates delayed")
    assert column.evaluate(fits)


def test_about_says_the_wind_limits_are_rounded(site):
    page = site.open()
    expect(page.locator("#meanings")).to_contain_text("under about 37 km/h")
    expect(page.locator("#meanings")).to_contain_text("is about 63 km/h")
