"""
simulate.py - builds data_raw.csv for the FlyArystan delay-propagation project.

What is real (see reference/sources.csv):
  * fleet of 28 A320-family aircraft: 15 A320-200 (180 seats), 13 A320neo (188 seats)  [S7, S8]
  * bases Almaty, Astana, Aktau and the route network (domestic + international)       [S8, S10]
  * minimum 30 minutes between two flights of the same aircraft                          [S6]
  * ~68% of primary delays caused by factors outside the airline                        [S6]
  * monthly on-time performance (OTP, departure <= 15 min late) targets                 [S1, S2]
  * block time formula calibrated on FS7052 Astana-Almaty, 82 min                       [S11]

What is simulated (seed 2026):
  * the daily rotation of each aircraft (up to 3 out-and-back pairs from its base, day ends by 01:00)
  * scheduled ground times at outstations: 30-75 min, weights below
  * primary (first-cause) delays: probability per month is calibrated by bisection so that
    the simulated monthly OTP matches reference/otp_targets.csv; size ~ lognormal
  * knock-on delay: an aircraft cannot leave before inbound actual arrival + actual turnaround
    (actual turnaround ~ Normal(33, 4) min, never below 30)
  * one sampled operating day per week (every Wednesday), 6 Jan 2025 - 26 Aug 2026

The script then "dirties" the file the way real exported logs look: mixed RU/EN/IATA city names,
several date and time formats, text in delay cause, duplicates, missing and impossible values.
Run:  python simulate.py   -> data_raw.csv  (same file every time)
"""
import math
import numpy as np
import pandas as pd

SEED = 2026
REF = "reference/"
MIN_TURN = 30  # minutes, source S6

air = pd.read_csv(REF + "airports.csv").set_index("iata")
otp = pd.read_csv(REF + "otp_targets.csv").set_index("month")


def dist_km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, [air.lat[a], air.lon[a], air.lat[b], air.lon[b]])
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def block_min(a, b):
    # calibrated on FS7052 NQZ-ALA: ~970 km -> 82 min
    return max(40, int(round((12 + dist_km(a, b) / 830 * 60) / 5) * 5))  # 40 min floor for very short hops


# routes flown from each base, with weights (Almaty-Astana is the busiest pair)
ROUTES = {
    "ALA": {"NQZ": 10, "CIT": 5, "SCO": 4, "GUW": 3, "AKX": 2, "KGF": 3, "KZO": 2, "URA": 2, "HSA": 2,
            "UKK": 3, "PLX": 2, "PWQ": 2, "KSN": 2, "TAS": 2, "SKD": 1, "URC": 2, "XIY": 1, "KUT": 1,
            "IKU": 2, "GOX": 1},
    "NQZ": {"ALA": 10, "CIT": 4, "SCO": 3, "GUW": 3, "AKX": 2, "KZO": 2, "UKK": 2, "KUT": 2,
            "BUS": 2, "GZP": 2, "TAS": 1, "GOX": 1},
    "SCO": {"ALA": 4, "NQZ": 3, "AKX": 1, "GUW": 1, "KUT": 2, "TAS": 1},
}
# 28 aircraft: 14 Almaty, 10 Astana, 4 Aktau
BASES = ["ALA"] * 14 + ["NQZ"] * 10 + ["SCO"] * 4
TYPES = ["A320-200"] * 15 + ["A320neo"] * 13
GROUND_OPTS = np.array([30, 35, 40, 45, 50, 60, 75])
GROUND_W = np.array([0.10, 0.18, 0.22, 0.18, 0.14, 0.12, 0.06])


def in_season(iata, month):
    s = air.season[iata]
    if s == "summer":
        return 6 <= month <= 10
    if s == "winter":
        return month in (11, 12, 1, 2, 3)
    return True


def build_schedule(day, rng):
    """Scheduled legs for one operating day, all 28 aircraft."""
    rows = []
    for k in range(28):
        base, actype = BASES[k], TYPES[k]
        ac = f"AC{k+1:02d}"
        t = pd.Timestamp(day) + pd.Timedelta(minutes=int(rng.choice([360, 380, 400, 420, 450])))
        dests = {d: w for d, w in ROUTES[base].items() if in_season(d, day.month)}
        names, w = list(dests), np.array(list(dests.values()), float)
        leg = 0
        for pair in range(3):
            dest = rng.choice(names, p=w / w.sum())
            bt = block_min(base, dest)
            if pair > 0:  # stop the day if this pair would end after 01:00 (night rest for the aircraft)
                end = rows[-1]["sta"] + pd.Timedelta(minutes=60 + 2 * bt + 45)
                if end > pd.Timestamp(day) + pd.Timedelta(hours=25):
                    break
            for (o, d) in [(base, dest), (dest, base)]:
                leg += 1
                if leg > 1:
                    if o == base:  # ground time at home base, more slack
                        g = int(rng.choice([40, 45, 50, 60, 75, 90, 120]))
                    else:
                        g = int(rng.choice(GROUND_OPTS, p=GROUND_W))
                    t = rows[-1]["sta"] + pd.Timedelta(minutes=g)
                else:
                    g = np.nan
                rows.append(dict(date=day, aircraft=ac, ac_type=actype, base=base, leg=leg,
                                 origin=o, dest=d, std=t, sta=t + pd.Timedelta(minutes=bt),
                                 block=bt, ground=g))
    return pd.DataFrame(rows)


CAUSES_EXT = ["Weather", "ATC / airport slot", "Airport ground services", "De-icing"]
CAUSES_INT = ["Technical", "Crew", "Boarding / handling (airline)"]


def operate(sched, p_primary, rng, winter):
    """Turn a schedule into actual times. Delays propagate along each aircraft's rotation."""
    out = sched.copy()
    n = len(out)
    has_primary = rng.random(n) < p_primary
    prim = np.where(has_primary, np.clip(rng.lognormal(3.0, 0.75, n), 3, 600), 0.0)
    ext = rng.random(n) < 0.68  # source S6
    pool_ext = CAUSES_EXT if winter else CAUSES_EXT[:3]
    cause = np.where(has_primary,
                     np.where(ext, rng.choice(pool_ext, n), rng.choice(CAUSES_INT, n)), "")
    turn = np.maximum(MIN_TURN, rng.normal(33, 4, n))
    enroute = rng.normal(-4, 5, n)  # schedules carry a little padding
    std = out["std"].values.astype("datetime64[m]").astype(np.int64).astype(float)
    sta = out["sta"].values.astype("datetime64[m]").astype(np.int64).astype(float)
    legs, blk = out.leg.values, out.block.values.astype(float)
    atd, ata, inb = np.empty(n), np.empty(n), np.full(n, np.nan)
    for i in range(n):
        if legs[i] == 1:
            ready = std[i]
        else:
            ready = ata[i - 1] + turn[i]
            inb[i] = ata[i - 1] - sta[i - 1]
        atd[i] = max(std[i], ready) + prim[i]
        ata[i] = atd[i] + blk[i] + enroute[i]
    to_ts = lambda a: pd.to_datetime(np.round(a).astype(np.int64), unit="m")
    atd, ata = to_ts(atd), to_ts(ata)
    out["atd"], out["ata"], out["inbound_delay"] = atd, ata, inb
    out["prim"], out["cause"] = prim, cause
    # label the delay cause: knock-on if it was late mainly because the plane came in late
    dep_delay = (out.atd - out["std"]).dt.total_seconds() / 60
    knock = (dep_delay > 0) & (dep_delay - out.prim > out.prim)
    out.loc[knock, "cause"] = "Late inbound aircraft"
    return out


def month_otp(df):
    d = (df.atd - df["std"]).dt.total_seconds() / 60
    return (d <= 15).mean()


def simulate_month(days, p, seed):
    rng = np.random.default_rng(seed)
    parts = []
    for day in days:
        s = build_schedule(day, rng)
        parts.append(operate(s, p, rng, winter=day.month in (11, 12, 1, 2, 3)))
    return pd.concat(parts, ignore_index=True)


def main():
    days = pd.date_range("2025-01-01", "2026-08-31", freq="W-WED")
    frames = []
    for m, grp in pd.Series(days).groupby(pd.Series(days).dt.strftime("%Y-%m")):
        target = otp.target_otp[m]
        seed = SEED + int(m.replace("-", ""))
        lo, hi = 0.0, 0.6
        for _ in range(18):  # bisection on primary-delay probability
            mid = (lo + hi) / 2
            if month_otp(simulate_month(grp, mid, seed)) > target:
                lo = mid
            else:
                hi = mid
        df = simulate_month(grp, (lo + hi) / 2, seed)
        print(m, "target", target, "simulated", round(month_otp(df), 3), "p_primary", round((lo + hi) / 2, 3))
        frames.append(df)
    truth = pd.concat(frames, ignore_index=True)
    # one flight number per aircraft line and leg (rotation number), e.g. FS7013 = AC01, leg 3
    truth["flight_no"] = "FS" + (7000 + truth.aircraft.str[2:].astype(int) * 10 + truth.leg).astype(str)
    dirty(truth).to_csv("data_raw.csv", index=False)


# ------------------------------------------------------------------ dirtying
RU = {"ALA": "Алматы", "NQZ": "Астана", "SCO": "Актау", "CIT": "Шымкент", "GUW": "Атырау",
      "AKX": "Актобе", "KGF": "Караганда", "KZO": "Кызылорда", "URA": "Уральск", "HSA": "Туркестан",
      "UKK": "Усть-Каменогорск", "PLX": "Семей", "PWQ": "Павлодар", "KSN": "Костанай",
      "TAS": "Ташкент", "SKD": "Самарканд", "KUT": "Кутаиси", "URC": "Урумчи", "XIY": "Сиань",
      "BUS": "Батуми", "GZP": "Газипаша", "IKU": "Иссык-Куль", "GOX": "Гоа"}
OLD = {"NQZ": "Nur-Sultan", "CIT": "Chimkent", "UKK": "Oskemen", "URA": "Oral"}


def dirty(t):
    rng = np.random.default_rng(SEED + 1)
    n = len(t)

    def city(code):
        r = rng.random()
        if r < 0.45:
            return code
        if r < 0.70:
            return air.city_en[code]
        if r < 0.90:
            return RU[code]
        if r < 0.95 and code in OLD:
            return OLD[code]
        return " " + air.city_en[code].lower() + " "

    def dfmt(d):
        r = rng.random()
        return d.strftime("%Y-%m-%d") if r < 0.6 else d.strftime("%d.%m.%Y") if r < 0.85 else d.strftime("%d %b %Y")

    def tfmt(ts):
        r = rng.random()
        return ts.strftime("%H:%M") if r < 0.7 else ts.strftime("%H.%M") if r < 0.85 else ts.strftime("%H%M")

    typ = {"A320-200": ["A320-200", "A320", "a320ceo"], "A320neo": ["A320neo", "A320 NEO", "a320n"]}
    raw = pd.DataFrame({
        "flight_no": t.flight_no.where(rng.random(n) > 0.1, t.flight_no.str.replace("FS", "FS ")),
        "flight_date": [dfmt(d) for d in t.date],
        "aircraft": t.aircraft,
        "ac_type": [rng.choice(typ[x]) for x in t.ac_type],
        "from": [city(c) for c in t.origin],
        "to": [city(c) for c in t.dest],
        "std_local": [tfmt(x) for x in t["std"]],
        "sta_local": [tfmt(x) for x in t.sta],
        "atd_local": [tfmt(x) for x in t.atd],
        "ata_local": [tfmt(x) for x in t.ata],
        "delay_reason": t.cause.replace("", "-"),
        "pax": (np.where(t.ac_type == "A320neo", 188, 180) * rng.uniform(0.70, 0.98, n)).round().astype(int),
    })
    # missing values written in different ways
    miss = rng.random(n) < 0.015
    raw.loc[miss, "atd_local"] = rng.choice(["", "н/д", "-", "N/A"], miss.sum())
    miss2 = rng.random(n) < 0.01
    raw.loc[miss2, "pax"] = -1
    # impossible values: typing errors in times (e.g. 25:70) and pax above seats
    bad = rng.choice(n, 25, replace=False)
    raw.loc[bad[:12], "atd_local"] = "25:70"
    raw.loc[bad[12:], "pax"] = 1880
    # reason text in Russian sometimes
    rr = {"Late inbound aircraft": "позднее прибытие ВС", "Weather": "метеоусловия", "Technical": "техн. причина"}
    sw = rng.random(n) < 0.2
    raw.loc[sw, "delay_reason"] = raw.loc[sw, "delay_reason"].replace(rr)
    # duplicates: exact copies + the same flight exported twice in a different format
    dup = raw.sample(frac=0.02, random_state=SEED)
    dup2 = raw.sample(frac=0.01, random_state=SEED + 2).copy()
    dup2["from"] = [c.upper() if isinstance(c, str) else c for c in dup2["from"]]
    raw = pd.concat([raw, dup, dup2]).sample(frac=1, random_state=SEED).reset_index(drop=True)
    return raw


if __name__ == "__main__":
    main()
