---
name: chicago-forecast
description: Use for the Chicago 60647 forecast, or a startup note that says to run webSearch for highs, lows, and sunset.
compatibility: gagoo web_search and fetch_url
allowed-tools: web_search fetch_url
metadata:
  source: rules/test-chicago-weather.gak
  startup: "true"
---

Standing Chicago 60647 forecast. Do not invent a number or a month.

1. Call web_search with NWS forecast Chicago 60647 7 day high low sunset.
2. Call fetch_url on https://api.weather.gov/points/41.921,-87.702. Then fetch_url the properties.forecast URL from that JSON.
3. Take the first and last startTime dates as YYYY-MM-DD. Call fetch_url on https://api.sunrisesunset.io/json?lat=41.921&lng=-87.702&timezone=America/Chicago&date_start=YYYY-MM-DD&date_end=YYYY-MM-DD with those dates.
4. For each of the next 7 days, give the weekday and month/day from startTime, the high, the low, and the sunset.
5. If sunset is missing after those calls, say it is missing.
6. End with the source name National Weather Service. Do not print a URL.
