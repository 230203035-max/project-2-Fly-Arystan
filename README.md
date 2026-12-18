# Does one late plane make the next flights late? (FlyArystan)

**Data Analytics, Project 2, Task 2.** The bottleneck is aircraft turnaround. The dataset is a flight log simulated on public figures about FlyArystan, and two hypotheses are tested.

> **In one line:** when the plane arrives more than 15 min late, the next flight leaves **22.6 min later** on average (29.2 vs 6.6 min, p < 0.001). Flights with a planned ground time of 35 min or less are late **31% vs 22%** of the time (p < 0.001).

![Results](figures/test_results.png)

> ⚠️ **Simulated data.** FlyArystan does not publish flight-level delays, so the flight log is simulated. It is tuned to the airline's real published OTP and built on its real fleet, bases, routes and turnaround rule. Section 4 lists what is real and what is generated.

---

## 1. Problem

* In June to August 2025 only **73%** of FlyArystan flights left on time. On time (OTP) means at most 15 min after schedule. In June to August 2026 the share rose to **84%** (BES.media, DKNews.kz, Bizmedia.kz, Sept 2026).
* The Civil Aviation Committee fined FlyArystan **1,000 MRP (3,692,000 tenge)** after a delayed Almaty to Astana flight (Kapital.kz, 9 Aug 2024). It issued another 3.6 mln fine after a delayed Almaty to Karaganda flight. It noted that complaints about delays rise every summer (BES.media, 24 Jul 2024).

**What I want to find:** which step of the daily operation turns one delay into many, and how much a short planned ground time adds to it.

## 2. Public evidence

| What | Source |
|---|---|
| OTP 73% (Jun-Aug 2025) → 84% (Jun-Aug 2026); 76% → 81% for Jan-Aug | [BES.media](https://bes.media/news/flyarystan-prevzoshel-v-punktualnosti-evropeyskie-aviakompanii/), [DKNews.kz](https://dknews.kz/en/articles-in-english/404376-flyarystan-posts-its-best-summer-on-time-performance), [Bizmedia.kz](https://bizmedia.kz/2026-09-10-kazahstanu-est-chem-gorditsya-flyarystan-prevzoshel-srednij-pokazatel-punktualnosti-evropejskih-aviakompanij/) |
| Fine of 3.69 mln tenge after a delay; the carrier says one grounded plane causes **cascading delays and cancellations** | [Kapital.kz, 9 Aug 2024](https://kapital.kz/gosudarstvo/128470/flyarystan-vyplatit-shtraf-v-razmere-3-6-mln-tenge.html) |
| Fine of 3.6 mln tenge after a delayed Almaty to Karaganda flight; complaints rise in summer | [BES.media, 24 Jul 2024](https://bes.media/news/flyarystan-i-scat-oshtrafovali-na-36-mln-tenge-za-nenadlezhashee-okazanie-uslug-pri-zaderzhke-reysa-bfdf8c/) |
| Ground director: at least **30 min** between flights of one plane, one late departure carries over, about **68%** of 2025 delays caused outside the airline | [Informburo.kz, 23 Dec 2025](https://informburo.kz/special/zaderzki-reisov-zimoi-interviu-s-direktorom-po-nazemnoi-sluzbe-flyarystan) |
| Fleet of 28 aircraft; up to 13 Group aircraft grounded by engine issues in peak season | [Air Astana Group FY2025 results](https://ir.airastana.com/media/8de80cf11108b40/air-astana-fy2025-results_eng_1103.pdf) |
| Benchmark: in Europe, knock-on (reactionary) delay was 6.8 of 16.0 min average departure delay (June 2025) | [EUROCONTROL CODA](https://www.eurocontrol.int/archive_download/all/node/15394) |

All 12 sources, with access dates, are in `reference/sources.csv`.

## 3. Process and bottleneck

```
Plane lands → passengers off → cleaning, fuel, catering → boarding → doors closed → pushback
   ↑                                                                                  |
   └──────────── same plane, next leg (up to 6 legs a day, ≥ 30 min on the ground) ←──┘
```

**Bottleneck: aircraft turnaround, mainly at outstations.** The plane is the one resource that every leg of its day shares. If it lands late and the planned ground time is short, nothing can absorb the delay, so it passes to every later leg.

**Possible reasons why the turnaround passes delays on** (I tested the first):
1. Planned ground time is too close to the 30-min minimum, so there is no buffer. ← **tested**
2. Ground handling at outstations is slow (staff, buses, fuel truck).
3. Outside causes: weather, de-icing, ATC and airport slots.
4. No spare aircraft: engine groundings leave no plane to swap in.

## 4. Data

* **Real (public):** the fleet (15 A320-200, 13 A320neo), the bases (Almaty, Astana, Aktau), 23 airports in the network, the 30-min minimum turn, the 68% share of outside causes, block times calibrated on FS7052, and the OTP for each published period.
* **Generated (`simulate.py`, seed 2026):** daily rotations, planned ground times, and primary delays. The chance of a primary delay in each month is found by bisection, so that the simulated monthly OTP hits `reference/otp_targets.csv`. A plane cannot leave before inbound arrival + turnaround (at least 30 min). One operating day per week (Wednesday) is simulated, from Jan 2025 to Aug 2026.
* **Check:** the simulated OTP is 72.9% for Jun-Aug 2025 (public: 73%), 76.0% for Jan-Aug 2025 (76%), 81.0% for Jan-Aug 2026 (81%) and 83.9% for Jun-Aug 2026 (84%).

![OTP by month](figures/otp_by_month.png)

* **Raw:** `data_raw.csv`, 14,426 rows. It is written like a messy real export: city names in IATA, English, Russian and old forms; 3 date formats; 3 time formats; duplicates; missing and impossible values.
* **Clean:** `data_clean.csv`, 14,006 rows, 29 columns. Targets are `dep_delay_min` (H0-1) and `delayed_15` (H0-2).

Cleaning steps (all in `analysis.ipynb`):
* fixed 126 city spellings down to 23 airports (e.g. "Алматы", " almaty ", "Nur-Sultan");
* mapped 6 aircraft type labels to 2;
* read 3 date formats and 3 time formats;
* turned 191 missing and 13 impossible (25:70) departure times into empty values, without guessing them;
* removed 420 duplicates: 338 identical lines and 82 copies of the same flight with a different city spelling;
* handled 12 flights after midnight;
* set 134 passenger counts of -1 and 13 counts above the seats to empty;
* translated Russian delay reasons;
* checked 10 delays above 180 min and kept them, with a flag;
* rebuilt each aircraft's day to get the inbound delay and the planned ground time.

## 5. Hypotheses and results

Both hypotheses were fixed **before** running the tests (top of the notebook), with alpha = 0.05 and two-sided tests, on legs 2-6 only.

| | H0 (tested) | Test | Result |
|---|---|---|---|
| 1 | Average departure delay is the same for flights whose plane arrived > 15 min late and for flights whose plane arrived on time | Welch t-test | **H0 rejected:** 29.2 vs 6.6 min, +22.6 min, p < 0.001 |
| 2 | The share of flights leaving > 15 min late is the same for planned ground time ≤ 35 min and > 35 min | Chi-square | **H0 rejected:** 31.3% (616/1,968) vs 21.8% (2,057/9,440), p < 0.001 |

**Robustness checks** (decided in advance):
* (a) Mann-Whitney for H0-1, because delays are skewed: p < 0.001.
* (b) H0-2 by season: summer 30.0% vs 21.4%, winter 33.3% vs 23.9%, shoulder 30.0% vs 19.5%. All have p < 0.001.
* (c) Only flights whose plane came in late: **95.4% vs 52.7%** left late.

**Meaning:** the late share doubles from leg 1 (14%) to leg 6 (27%). A short ground time is where an inbound delay turns into an outbound delay. If tight turns were late as often as longer ones, about **1.4 pp** more flights would be on time. This is an estimate from the association, not a proven effect.

## 6. Recommendation (Goldratt's 5 steps)

1. **Identify:** the turnaround at outstations, on the legs that come back to base (2, 4, 6).
2. **Exploit:** when a plane is running late, the ground team at the outstation waits at the stand with fuel and cleaning ready before it lands.
3. **Subordinate:** no planned ground time under 40 min after legs that often arrive late (afternoon and international). Keep the first wave of the day on time, because it feeds all later legs.
4. **Elevate:** keep one standby aircraft at Almaty in peak summer to break long chains.
5. **Repeat (A/B test):** add 10 min to half of the tight turns for 8 weeks. H0: the late share is the same in both halves.

## 7. Bias and limitations

* **Simulated data.** The knock-on rule was built in from the airline's own description, so the tests are expected to find it. What the data adds is the **size** of the effect when tuned to the real OTP. Proof needs the airline's real operations log, and the notebook runs on it unchanged if the columns match.
* **Assumed months.** OTP for months without a public figure is assumed so that the published period averages hold.
* **Only Wednesdays.** Weekend peaks are missing, so delays may look smaller.
* **No cancellations.** A cancelled flight never appears as late, so delays may look smaller.
* **Mixed years.** The pooled results mix a worse year (2025) and a better one (2026).
* **No personal data.** Aircraft are anonymised as AC01-AC28.

## 8. Files and how to reproduce

| File | What it is |
|---|---|
| `memo.pdf` | 1-page memo: problem, bottleneck, H1, H0, result, advice |
| `data_note.pdf` | Sources, what is real vs simulated, cleaning, what is missing, bias check, misuse warning, data dictionary |
| `data_raw.csv` / `data_clean.csv` | Raw and clean data |
| `data_dictionary.csv` | Meaning, type, unit, range and missing code for every column |
| `simulate.py` | Builds `data_raw.csv` from the reference tables (seed 2026) |
| `analysis.ipynb` | Cleaning, both tests, robustness checks, charts |
| `reference/` | `sources.csv` (12 links), `otp_targets.csv` (public OTP anchors), `airports.csv` (network) |
| `figures/` | Charts |

```
pip install pandas numpy scipy matplotlib jupyter
python simulate.py                                     # rebuilds data_raw.csv (about 30 s)
jupyter nbconvert --to notebook --execute analysis.ipynb   # rebuilds data_clean.csv and the charts
```
