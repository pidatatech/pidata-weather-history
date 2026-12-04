from pathlib import Path

import pandas as pd
import requests
import matplotlib

matplotlib.use("Agg")                      # draw into a file, not a window
import matplotlib.pyplot as plt

# ---- the lines you change ----
CITY = "Eucha"                 # any city in the world
PLAN = "city trip"              # one of the plans below
PLANS = {   # the high of the day (°F), no rain, hours of sun
    "city trip": {"high": (63, 81), "dry": True, "sun": 0},
    "beach":     {"high": (79, 93), "dry": True, "sun": 9},
    "hiking":    {"high": (50, 72), "dry": True, "sun": 0},
}
# ------------------------------

YEARS = 30                                 # plan with the last 30 years
FIRST_YEAR, LAST_YEAR = 1976, 2025         # the same download as yesterday
GEOCODING_API = "https://geocoding-api.open-meteo.com/v1/search"
ARCHIVE_API = "https://archive-api.open-meteo.com/v1/archive"
VARIABLES = ("temperature_2m_mean,temperature_2m_max,temperature_2m_min,"
             "precipitation_sum,sunshine_duration")


def find_city(name):
    """The latitude, longitude and full location name of a city."""
    answer = requests.get(GEOCODING_API, params={"name": name, "count": 1, "language": "en"},
                          timeout=30).json()
    if not answer.get("results"):
        raise SystemExit(f"No city called {name!r}. Check the spelling.")
    place = answer["results"][0]
    location = ", ".join(part for part in
                         (place["name"], place.get("admin1"), place["country"]) if part)
    return place["latitude"], place["longitude"], location


def download_weather(latitude, longitude):
    """One row per day, from FIRST_YEAR to LAST_YEAR."""
    params = {
        "latitude": latitude, "longitude": longitude,
        "start_date": f"{FIRST_YEAR}-01-01", "end_date": f"{LAST_YEAR}-12-31",
        "daily": VARIABLES, "timezone": "auto", "models": "era5",
        "temperature_unit": "fahrenheit",
    }
    response = requests.get(ARCHIVE_API, params=params, timeout=300)
    if response.status_code == 429:
        raise SystemExit("The weather server got too many requests today. Please try again later.")
    response.raise_for_status()
    weather = pd.DataFrame(response.json()["daily"])
    weather["time"] = pd.to_datetime(weather["time"])
    return weather.set_index("time")


def load_weather(city):
    """Download the weather of a city once, then read it from the saved file."""
    path = Path(f"weather_{city.lower().replace(' ', '_')}_fahrenheit.csv")
    if not path.exists():
        latitude, longitude, _ = find_city(city)
        download_weather(latitude, longitude).to_csv(path)
    return pd.read_csv(path, index_col="time", parse_dates=True)


def good_days(weather, rules):
    """True for every day that follows all the rules of the plan."""
    low, high = rules["high"]
    good = weather["temperature_2m_max"].between(low, high)
    if rules["dry"]:
        good &= weather["precipitation_sum"] < 1          # less than 1 mm of rain
    good &= weather["sunshine_duration"] / 3600 >= rules["sun"]   # seconds to hours
    return good


def describe(rules):
    """The rules of a plan in words, e.g. "high of 63 to 81 °F, no rain"."""
    low, high = rules["high"]
    words = f"high of {low} to {high} °F"
    if rules["dry"]:
        words += ", no rain"
    if rules["sun"]:
        words += f", {rules['sun']}+ hours of sun"
    return words


def week_dates(week):
    """The dates of a week, e.g. "Sep 24 to Sep 30". Week 52 ends on Dec 31."""
    start = pd.Timestamp("2025-01-01") + pd.Timedelta(days=7 * (week - 1))
    end = pd.Timestamp("2025-12-31") if week == 52 else start + pd.Timedelta(days=6)
    return f"{start:%b} {start.day} to {end:%b} {end.day}"


def save_calendar(weeks, best, place, plan, rules, path="best_weeks.png"):
    """A bar for every week of the year, the best weeks in yellow."""
    fig, ax = plt.subplots(figsize=(15, 6.5), facecolor="#1e1e2e")
    ax.set_facecolor("#1e1e2e")
    colors = ["#febc2e" if w in best else "#5b5b78" for w in weeks.index]
    ax.bar(weeks.index, weeks["good"], color=colors, width=0.8)
    # One label per month, under the week the month starts in
    months = pd.date_range("2025-01-01", "2025-12-01", freq="MS")
    ax.set_xticks([(m.dayofyear - 1) // 7 + 1 for m in months], [f"{m:%b}" for m in months])
    ax.set_ylim(0, 100)
    ax.set_ylabel("good days in the week (%)", color="#f0f0f8", fontsize=13)
    ax.tick_params(colors="#f0f0f8", labelsize=13)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#5b5b78")
    ax.set_title(f"{place}: good days for a {plan}, week by week\n"
                 f"{describe(rules)}, {LAST_YEAR - YEARS + 1} to {LAST_YEAR}",
                 color="white", fontsize=17, pad=14)
    plt.tight_layout()
    plt.savefig(path, dpi=120, facecolor=fig.get_facecolor())
    print(f"\nSaved {path}")


def main():
    rules = PLANS[PLAN]
    _, _, place = find_city(CITY)
    weather = load_weather(CITY)
    weather = weather[weather.index.year > LAST_YEAR - YEARS]          # the last 30 years

    # Week 1 is Jan 1 to Jan 7, and so on. The last day or two of the year
    # go into week 52, so every year has exactly 52 weeks.
    week = pd.Series((weather.index.dayofyear - 1) // 7 + 1, index=weather.index).clip(upper=52)
    weeks = pd.DataFrame({
        "good": good_days(weather, rules).groupby(week).mean() * 100,
        "high": weather["temperature_2m_max"].groupby(week).median(),
        "rainy": (weather["precipitation_sum"] >= 1).groupby(week).mean() * 100,
    })
    best = weeks["good"].nlargest(5).index

    print(f"{place}: the best weeks for a {PLAN}")
    print(f"A good day: {describe(rules)}")
    print(f"Checked {len(weather):,} days, from {weather.index[0].date()} to {weather.index[-1].date()}\n")

    print("THE 5 BEST WEEKS\n")
    print(f"   {'':<16}{'good days':>11}{'typical high':>15}{'rainy days':>13}")
    for w in best:
        row = weeks.loc[w]
        print(f"   {week_dates(w):<16}{row['good']:>10.0f}%{row['high']:>12.0f} °F{row['rainy']:>12.0f}%")

    print("\nGOOD DAYS PER MONTH\n")
    monthly = good_days(weather, rules).groupby(weather.index.month).mean() * 100
    for first in (1, 5, 9):                # three rows of four months
        print("  " + "".join(f"   {pd.Timestamp(2025, m, 1):%b} {monthly[m]:>3.0f}%"
                             for m in range(first, first + 4)))

    save_calendar(weeks, best, place, PLAN, rules)


if __name__ == "__main__":
    main()