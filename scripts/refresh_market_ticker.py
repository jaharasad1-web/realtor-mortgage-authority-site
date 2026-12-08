import csv
import io
import json
import math
import re
import urllib.request
from datetime import datetime, timedelta
from html import unescape
from pathlib import Path
from zoneinfo import ZoneInfo

MND = "https://www.mortgagenewsdaily.com/mortgage-rates/mnd"
TREASURY = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv"
MORTGAGE_SERIES = {
    "MORTGAGE30US": "30 Yr. Fixed",
    "MORTGAGE15US": "15 Yr. Fixed",
    "MORTGAGEFHA": "30 Yr. FHA",
    "MORTGAGEVA": "30 Yr. VA",
}


def download(url):
    request = urllib.request.Request(url, headers={"User-Agent": "TRMM Market Ticker/1.0"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8-sig")


def mortgage_rates(page):
    text = re.sub(r"<[^>]+>", " ", page)
    text = " ".join(unescape(text).split())
    for table in re.finditer(r"Average Rates\s+Current\b(.*?)Last Updated:\s*(\d{1,2}/\d{1,2}/(?:\d{4}|\d{2}))\b", text, re.I):
        values = {}
        for key, label in MORTGAGE_SERIES.items():
            pattern = re.escape(label).replace(r"\.", r"\.?")
            match = re.search(pattern + r"\s+(\d+(?:\.\d+)?)\s*%", table[1], re.I)
            if match:
                values[key] = float(match[1])
        if len(values) == len(MORTGAGE_SERIES):
            year_format = "%Y" if len(table[2].split("/")[-1]) == 4 else "%y"
            day = datetime.strptime(table[2], "%m/%d/" + year_format).date()
            return {key: {"date": day.isoformat(), "value": value} for key, value in values.items()}
    raise ValueError("Could not read the dated Mortgage News Daily rate-index table")


def treasury_rates(text, today):
    observations = []
    for row in csv.DictReader(io.StringIO(text)):
        try:
            day = datetime.strptime(row["Date"], "%m/%d/%Y").date()
            pair = (float(row["2 Yr"]), float(row["10 Yr"]))
        except (ValueError, KeyError, TypeError):
            continue
        if day <= today and all(math.isfinite(value) for value in pair):
            observations.append((day, pair))
    if not observations:
        raise ValueError("No complete Treasury observations")
    day, pair = max(observations, key=lambda observation: observation[0])
    return {key: {"date": day.isoformat(), "value": value} for key, value in zip(("DGS2", "DGS10"), pair)}


def main():
    today = datetime.now(ZoneInfo("America/New_York")).date()
    rates = mortgage_rates(download(MND))
    treasury = f"{TREASURY}/{today.year}/all?type=daily_treasury_yield_curve&field_tdr_date_value={today.year}&_format=csv"
    try:
        rates.update(treasury_rates(download(treasury), today))
    except ValueError:
        if not (today.month == 1 and today.day <= 7):
            raise
        previous = str(today.year - 1)
        rates.update(treasury_rates(download(treasury.replace(str(today.year), previous)), today))
    for key, row in rates.items():
        day = datetime.fromisoformat(row["date"]).date()
        if not today - timedelta(days=7) <= day <= today:
            raise ValueError(f"Missing a recent observation for {key}: {day}")
    output = {"source": "Mortgage News Daily Rate Index / U.S. Treasury", "rates": rates}
    Path("market-ticker.json").write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
