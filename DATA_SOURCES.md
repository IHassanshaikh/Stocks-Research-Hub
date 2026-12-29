# Data Sources

Last checked: 28 December 2026. Re-check terms before each release.

**This is a commercial project. Do not load real PSX data until the licence is confirmed (Gate 1 in PLAN.md).** PSX prohibits commercial use of its live or delayed data and its announcements without a licence or prior approval. A free library's licence covers its code, not PSX's data.

Source: https://www.psx.com.pk/psx/product-and-services/data-services-vending

| Source | What it gives | Cost | Key needed | Status | Notes |
|---|---|---|---|---|---|
| Made-up sample data | Fictional symbols and prices for development | Free | No | Use now | Never show as real market data |
| Yahoo Finance (`.KA` symbols) | Delayed daily prices, not adjusted for every split | Free | No | In use for the demo | Unofficial, no licence for PSX data. Replace with a licensed source before commercial use |
| PSX direct licence | End-of-day, historical and real-time data, announcements | Ask PSX | Ask PSX | Primary candidate | marketdatarequest@psx.com.pk; fees not published |
| PSX-authorised vendor | Depends on vendor | Ask vendor | Ask vendor | Alternative candidate | Capital Stake, Mettis Global, Mach42, ORCA and Sarmaaya are listed as able to redistribute, subject to PSX approval for each client |
| pypsx (PyPI, 2.9.1) | Historical and intraday data, WebSocket feed | Free key | Yes | Ask first | Proprietary; get written commercial terms and proof of PSX rights |
| psxdata (PyPI, 1.2.0) | Historical prices, quotes, indices, sectors, fundamentals | Free | No | Only with PSX approval | MIT code licence; collects data from PSX's site |
| pypsx-toolkit | Previously the primary choice | n/a | n/a | Dropped | Not found on PyPI on 28 December 2026 |
| PSX website (psx.com.pk) | Market data pages, announcements | Free to view | No | Do not scrape | Commercial use needs PSX approval |
| Business news RSS | Headlines | Free | No | In use for the demo | Business Recorder, Dawn, Express Tribune. Check each feed's terms; store headline and link only, not full articles |

## Rules for this project

1. Keep each source behind an adapter. Swapping a source changes one file.
2. Store the source name and fetch time with every row.
3. Do not store, analyse or display PSX data beyond what the signed agreement allows.
4. Do not store full article text. Store headline, URL, published date, and our own short summary.
5. Mark any series that is not adjusted for splits, bonuses, or rights issues.
6. Keep a copy of each source's terms in this folder with the date read.

## Open checks (Week 1)

Ask PSX and each vendor:
- [ ] Price for end-of-day data, history and announcements
- [ ] Whether public website display, storage and AI processing are allowed
- [ ] Whether calculated indicators count as derived data
- [ ] Whether development and private beta use need a licence
- [ ] How far back history goes for each listed stock
- [ ] Whether prices are adjusted for corporate actions
- [ ] Delivery method, limits and support

Also:
- [ ] Each RSS feed: whether commercial use is allowed
