"""MCP server: Israeli weather forecast, fetched by driving a real browser.

Flow (each step is a separate tool, called in this order by the LLM):
  1. open_weather_forecast_israel         - open the forecast page
  2. enter_weather_forecast_city_israel   - type a city in the search box
  3. select_weather_forecast_city_israel  - pick the city from the dropdown
  4. get_weather_forecast_content_israel  - return the page content as clean text

Note: with stdio transport, stdout belongs to the MCP protocol. Never print() here.
"""

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeout
from playwright.async_api import async_playwright

try:
    from mcp.server.fastmcp import FastMCP  # mcp 1.x
except ImportError:
    from mcp.server.mcpserver import MCPServer as FastMCP  # mcp 2.x

FORECAST_URL = "https://www.weather2day.co.il/forecast"
HEADLESS = False  # False = we get to watch the browser work
TIMEOUT_MS = 15_000
MAX_CONTENT_CHARS = 12_000

mcp = FastMCP("weather-israel")

# The browser must stay open between tool calls, so it is kept at module level.
_playwright = None
_browser = None
_page = None

NOT_OPEN = "The forecast page is not open. Call open_weather_forecast_israel first."


def _is_open() -> bool:
    return _page is not None and not _page.is_closed()


def _search_box():
    return _page.get_by_role("searchbox").first


def _suggestions():
    """Dropdown rows. The site bolds the matched text, so a row is an element
    next to the search box that has a <strong> directly inside it."""
    return _search_box().locator(
        "xpath=ancestor::*[position()<=2]//*[strong]"
    ).filter(visible=True)


def _choose_index(names: list[str], city: str) -> int:
    """Exact name first, then a name starting with the city, else the first row.

    Simply taking the first row is not enough: searching for Haifa lists a
    beach called "Students Beach, Haifa" above the city itself.
    """
    for i, name in enumerate(names):
        if name == city:
            return i
    for i, name in enumerate(names):
        if name.startswith(city):
            return i
    return 0


async def _dismiss_cookie_banner() -> None:
    try:
        await _page.get_by_role("button", name="לא, תודה").click(timeout=2_000)
    except PlaywrightError:
        pass  # no banner this time


@mcp.tool()
async def open_weather_forecast_israel() -> str:
    """Step 1 of 4 for a weather forecast in Israel.

    Opens a browser on the Israeli weather site. Use for any question about
    weather in a place in Israel. Next: enter_weather_forecast_city_israel.
    """
    global _playwright, _browser, _page
    try:
        if _playwright is None:
            _playwright = await async_playwright().start()
        if _browser is None or not _browser.is_connected():
            _browser = await _playwright.chromium.launch(headless=HEADLESS)
        if not _is_open():
            _page = await _browser.new_page(locale="he-IL")
        # The site carries ads: wait for the DOM, not for the network to go quiet.
        await _page.goto(FORECAST_URL, wait_until="domcontentloaded", timeout=30_000)
        await _search_box().wait_for(state="visible", timeout=TIMEOUT_MS)
    except PlaywrightError as e:
        return f"Failed to open the forecast page: {e}"
    await _dismiss_cookie_banner()
    return "Forecast page is open. Next: call enter_weather_forecast_city_israel."


@mcp.tool()
async def enter_weather_forecast_city_israel(city: str) -> str:
    """Step 2 of 4. Types a city into the search box of the open forecast page.

    Next: select_weather_forecast_city_israel.

    Args:
        city: City name in Israel, written in Hebrew (translate it if needed),
            for example "חיפה" or "תל אביב".
    """
    if not _is_open():
        return NOT_OPEN
    city = city.strip()
    if not city:
        return "City name is empty."
    try:
        box = _search_box()
        await box.fill("")
        # Real key presses, so the site's autocomplete reacts as it does to a user.
        await box.press_sequentially(city, delay=80)
        await _suggestions().first.wait_for(state="visible", timeout=6_000)
        await _page.wait_for_timeout(500)  # let the list settle on the full name
        names = [n.strip() for n in await _suggestions().all_inner_texts()]
    except PlaywrightTimeout:
        return (
            f"No suggestions found for '{city}'. Check the Hebrew spelling and call "
            "this tool again, or if this is a city page, call "
            "open_weather_forecast_israel first."
        )
    except PlaywrightError as e:
        return f"Failed to enter the city: {e}"
    return (
        f"Suggestions: {' | '.join(names)}. "
        "Next: call select_weather_forecast_city_israel."
    )


@mcp.tool()
async def select_weather_forecast_city_israel() -> str:
    """Step 3 of 4. Selects the best match from the city list and opens its forecast.

    Picks the row that matches the typed city, or the first row if none does.
    Next: get_weather_forecast_content_israel.
    """
    if not _is_open():
        return NOT_OPEN
    try:
        rows = _suggestions()
        names = [n.strip() for n in await rows.all_inner_texts()]
        if not names:
            return "The city list is empty. Call enter_weather_forecast_city_israel first."
        city = (await _search_box().input_value()).strip()
        index = _choose_index(names, city)
        old_url = _page.url
        await rows.nth(index).click(timeout=TIMEOUT_MS)
        await _page.wait_for_url(
            lambda url: url != old_url,
            wait_until="domcontentloaded",
            timeout=TIMEOUT_MS,
        )
    except PlaywrightError as e:
        return f"Failed to select the city: {e}"
    return (
        f"Opened the forecast for '{names[index]}'. "
        "Next: call get_weather_forecast_content_israel."
    )


# Runs inside the page. Keeps the forecast and drops menus, ads and footers.
EXTRACT_JS = r"""
() => {
  const clean = s => (s || '').replace(/[\uE000-\uF8FF]/g, '').replace(/\s+/g, ' ').trim();
  const main = document.querySelector('main') || document.body;
  const title = clean(main.querySelector('h1')?.innerText);

  // Current conditions and warnings: visible text above the chart.
  const current = [];
  for (const raw of main.innerText.split('\n')) {
    const line = clean(raw);
    if (/^(ראשון|שני|שלישי|רביעי|חמישי|שישי|שבת) \d\d\/\d\d$/.test(line)
        || line.startsWith('מזג אוויר שעתי')) break;
    if (line && line !== title) current.push(line);
  }

  // Daily chart: the values are in the accessibility labels of its points.
  const daily = [];
  const chart = main.querySelector('figure');
  if (chart) {
    const isDay = s => /^(ראשון|שני|שלישי|רביעי|חמישי|שישי|שבת) \d\d\/\d\d$/.test(s);
    const days = [...chart.querySelectorAll('*')]
      .filter(e => isDay(clean(e.textContent))
                && ![...e.children].some(c => isDay(clean(c.textContent))))
      .map(e => clean(e.textContent));
    const series = key => [...chart.querySelectorAll('[aria-label]')]
      .map(e => e.getAttribute('aria-label'))
      .filter(l => l.trim().endsWith(key + '.'))
      .map(l => (l.match(/(-?[\d.]+)\s*(?:°C|מ"מ)/) || [])[1]);
    const max = series('טמפרטורה מקסימום');
    const min = series('טמפרטורה מינימום');
    const rain = series('משקעים (מ"מ)');
    if (days.length && days.length === max.length && days.length === min.length) {
      days.forEach((d, i) => daily.push(
        `${d}: ${min[i]}-${max[i]}°C` +
        (rain.length === days.length ? `, גשם ${rain[i]} מ"מ` : '')));
      const key = s => { const m = s.match(/(\d\d)\/(\d\d)/); return m[2] + m[1]; };
      // The chart may be drawn right to left; the first hourly day is today.
      const today = clean(main.querySelector('details summary')?.textContent).match(/\d\d\/\d\d/);
      if (today && daily[daily.length - 1].includes(today[0])) daily.reverse();
    }
  }

  // Hourly tables: also read the collapsed days, and the icon descriptions.
  const hourly = [];
  for (const day of main.querySelectorAll('details')) {
    const rows = [...day.querySelectorAll('tr')].map(tr =>
      [...tr.children].map(cell => {
        const icon = cell.querySelector('img[alt], [role=img][aria-label]');
        const hint = cell.querySelector('[title], [aria-label]');
        const text = clean(cell.textContent);
        const iconText = clean(icon?.getAttribute('alt') || icon?.getAttribute('aria-label'));
        const label = clean(hint?.getAttribute('title') || hint?.getAttribute('aria-label'));
        if (iconText) return iconText;
        return label && text && label !== text ? `${label} ${text}` : (text || label);
      }).filter(Boolean).join(', ')).filter(Boolean);
    if (rows.length) hourly.push({day: clean(day.querySelector('summary')?.textContent), rows});
  }
  return {title, current, daily, hourly};
}
"""


@mcp.tool()
async def get_weather_forecast_content_israel() -> str:
    """Step 4 of 4. Returns the text of the open city forecast page.

    Contains current conditions, warnings, a daily forecast and an hourly one.
    Always call this last, and answer the user from the returned text only.
    """
    if not _is_open():
        return NOT_OPEN
    if _page.url.rstrip("/") == FORECAST_URL.rstrip("/"):
        return "No city was selected yet. Call select_weather_forecast_city_israel first."
    try:
        await _page.locator("main h1").first.wait_for(timeout=TIMEOUT_MS)
        try:  # the chart is drawn by JavaScript after the page loads
            await _page.locator("main figure [aria-label*='°C']").first.wait_for(
                state="attached", timeout=5_000
            )
        except PlaywrightTimeout:
            pass  # carry on without the daily summary
        data = await _page.evaluate(EXTRACT_JS)
    except PlaywrightError as e:
        return f"Failed to read the forecast page: {e}"

    parts = [f"# {data['title']}", f"מקור: {_page.url}"]
    if data["current"]:
        parts += ["\n## מצב נוכחי ואזהרות", *data["current"]]
    if data["daily"]:
        parts += ["\n## תחזית יומית", *data["daily"]]
    if data["hourly"]:
        parts.append("\n## תחזית שעתית")
        for day in data["hourly"]:
            parts += [f"\n### {day['day']}", *day["rows"]]
    text = "\n".join(parts)
    if len(text) > MAX_CONTENT_CHARS:
        text = text[:MAX_CONTENT_CHARS].rsplit("\n", 1)[0] + "\n[התוכן קוצר]"
    return text


if __name__ == "__main__":
    mcp.run(transport="stdio")
