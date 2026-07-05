# -*- coding: utf-8 -*-
"""特徵工程：走廊日運量序列 + 行事曆/滯後特徵"""
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data" / "processed"


def load_corridor_series() -> pd.DataFrame:
    """走廊層級日進站人數（搭乘需求 proxy）"""
    df = pd.read_csv(PROC / "corridor_daily.csv", parse_dates=["date"])
    s = df.groupby("date")["gateInComingCnt"].sum().rename("boardings").reset_index()
    return s


def load_calendar() -> pd.DataFrame:
    cal = pd.read_csv(PROC / "calendar.csv", parse_dates=["date"])
    cal["is_holiday"] = cal["is_holiday"].astype(int)
    return cal


def build_features(s: pd.DataFrame, cal: pd.DataFrame) -> pd.DataFrame:
    """輸入走廊日序列，輸出含特徵之 DataFrame（含未來7日之特徵列，boardings 為 NaN）"""
    future = pd.DataFrame({
        "date": pd.date_range(s["date"].max() + pd.Timedelta(days=1), periods=7)
    })
    df = pd.concat([s, future], ignore_index=True)
    df = df.merge(cal[["date", "is_holiday", "note"]], on="date", how="left")
    df["is_holiday"] = df["is_holiday"].fillna(df["date"].dt.dayofweek.isin([5, 6]).astype(int))

    df["dow"] = df["date"].dt.dayofweek
    df["month"] = df["date"].dt.month
    df["day"] = df["date"].dt.day
    # 連假結構：明日是否放假（收假前夕/返鄉日效應）、昨日是否放假
    df["holiday_tmr"] = df["is_holiday"].shift(-1).fillna(0)
    df["holiday_yst"] = df["is_holiday"].shift(1).fillna(0)
    # 滯後與移動平均（7日以上 → 對未來7日一次性預測仍全部可得）
    df["lag7"] = df["boardings"].shift(7)
    df["lag14"] = df["boardings"].shift(14)
    df["roll7"] = df["boardings"].shift(7).rolling(7).mean()
    df["roll28"] = df["boardings"].shift(7).rolling(28).mean()
    return df


FEATURES = ["dow", "month", "day", "is_holiday", "holiday_tmr", "holiday_yst",
            "lag7", "lag14", "roll7", "roll28"]


# 分時需求分布【模擬·標註】：開放資料僅日粒度，以典型通勤雙峰曲線拆分。
# 決賽時以競賽釋出之分時運量資料（北捷/新北捷/高鐵分時、臺鐵到離站）替換本表。
HOURLY_PROFILE_WEEKDAY = {
    6: 0.045, 7: 0.110, 8: 0.115, 9: 0.055, 10: 0.040, 11: 0.040,
    12: 0.040, 13: 0.035, 14: 0.035, 15: 0.040, 16: 0.065, 17: 0.100,
    18: 0.110, 19: 0.070, 20: 0.040, 21: 0.040, 22: 0.015, 23: 0.005,
}
HOURLY_PROFILE_HOLIDAY = {
    6: 0.030, 7: 0.050, 8: 0.065, 9: 0.075, 10: 0.080, 11: 0.070,
    12: 0.055, 13: 0.055, 14: 0.060, 15: 0.065, 16: 0.075, 17: 0.080,
    18: 0.080, 19: 0.065, 20: 0.045, 21: 0.030, 22: 0.015, 23: 0.005,
}

assert abs(sum(HOURLY_PROFILE_WEEKDAY.values()) - 1.0) < 1e-9
assert abs(sum(HOURLY_PROFILE_HOLIDAY.values()) - 1.0) < 1e-9
