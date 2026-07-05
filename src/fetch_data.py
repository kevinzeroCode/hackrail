# -*- coding: utf-8 -*-
"""下載 GreenPulse MVP 所需的真實開放資料，並整理出走廊日運量檔。

資料來源（皆為政府開放資料，連結取自 data.gov.tw API 中繼資料）：
- 臺鐵每日各站點進出站人數  https://data.gov.tw/dataset/8792
- 臺鐵車站基本資料集        https://data.gov.tw/dataset/33425
- 政府行政機關辦公日曆表    https://data.gov.tw/dataset/14718

執行：python src/fetch_data.py
產出：data/raw/*.json|csv、data/processed/corridor_daily.csv、calendar.csv
"""
import json
import sys
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PROC = ROOT / "data" / "processed"

UA = {"User-Agent": "Mozilla/5.0 (GreenPulse MVP; HackRail 2026)"}

TRA_DAILY_URL = "https://ods.railway.gov.tw/tra-ods-web/ods/download/dataResource/8ae4cabf6973990e0169947ed32454b9"
TRA_HISTORY_ZIP_URL = "https://ods.railway.gov.tw/tra-ods-web/ods/download/dataResource/8ae4cac3799a9b6b01799d00fd37014b"
TRA_STATION_URL = "https://ods.railway.gov.tw/tra-ods-web/ods/download/dataResource/0518b833e8964d53bfea3f7691aea0ee"

# 辦公日曆表各年度 CSV（民國年 → URL），涵蓋運量資料期間 2019–2026
DGPA = "https://www.dgpa.gov.tw/FileConversion?filename=dgpa/files/{}&nfix=&name=x.csv"
CAL_URLS = {
    108: DGPA.format("202407/5f2ff9c5-a235-4819-8c62-f064fc5bffb8.csv"),
    109: DGPA.format("202407/4d215402-15c7-4ad9-ab90-a33f34a63f5b.csv"),
    110: DGPA.format("202407/daec35f0-ae43-4466-aa26-bafb39aa8e0a.csv"),
    111: DGPA.format("202407/cbe02c09-d3ce-4912-ace4-69b7129efa9f.csv"),
    112: DGPA.format("202407/dd89fe8c-25f5-4035-a31e-7c14b44a74d7.csv"),
    113: DGPA.format("202407/777152e9-fdd1-4a61-876c-2733e7692538.csv"),
    114: DGPA.format("202510/b84cb88a-803c-4621-a843-d637b2775615.csv"),
    115: DGPA.format("202506/a52331bd-a189-466b-b0f0-cae3062bbf74.csv"),
}

# 基隆—新竹走廊主要停靠站（構想書 MVP 區段）
CORRIDOR_STATIONS = [
    "基隆", "七堵", "汐止", "南港", "松山", "臺北", "萬華", "板橋",
    "樹林", "鶯歌", "桃園", "中壢", "楊梅", "湖口", "竹北", "新竹",
]


def download(url: str, dest: Path, desc: str) -> Path:
    if dest.exists() and dest.stat().st_size > 0:
        print(f"[skip] {desc} 已存在：{dest.name}（{dest.stat().st_size:,} bytes）")
        return dest
    print(f"[get ] {desc} ...")
    r = requests.get(url, headers=UA, timeout=300)
    r.raise_for_status()
    dest.write_bytes(r.content)
    print(f"[ok  ] {dest.name}（{len(r.content):,} bytes）")
    return dest


def load_calendar() -> pd.DataFrame:
    """合併各年度辦公日曆表 → date, is_holiday, note"""
    frames = []
    for roc, url in CAL_URLS.items():
        p = download(url, RAW / f"calendar_{roc}.csv", f"{roc}年辦公日曆表")
        raw = p.read_bytes()
        text = None
        for enc in ("utf-8-sig", "cp950", "utf-8"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            print(f"[warn] {p.name} 無法解碼，跳過")
            continue
        from io import StringIO
        df = pd.read_csv(StringIO(text), dtype=str)
        # 欄位名稱各年度略有差異，用關鍵字比對
        date_col = next(c for c in df.columns if "日期" in c)
        hol_col = next(c for c in df.columns if "放假" in c)
        note_col = next((c for c in df.columns if "備註" in c), None)
        out = pd.DataFrame({
            "date": pd.to_datetime(df[date_col].str.strip(), format="%Y%m%d", errors="coerce"),
            "is_holiday": df[hol_col].astype(str).str.strip().eq("2").astype(int),
            "note": df[note_col].fillna("") if note_col else "",
        }).dropna(subset=["date"])
        frames.append(out)
    cal = pd.concat(frames).drop_duplicates("date").sort_values("date").reset_index(drop=True)
    cal.to_csv(PROC / "calendar.csv", index=False, encoding="utf-8-sig")
    return cal


def load_stations() -> pd.DataFrame:
    p = download(TRA_STATION_URL, RAW / "tra_stations.json", "臺鐵車站基本資料")
    data = json.loads(p.read_text(encoding="utf-8-sig"))
    if isinstance(data, dict):  # 有些版本包一層
        for v in data.values():
            if isinstance(v, list):
                data = v
                break
    df = pd.DataFrame(data)
    # 欄位名稱防禦性比對
    code_col = next(c for c in df.columns if "code" in c.lower() or "代碼" in c)
    name_col = next(c for c in df.columns if "name" in c.lower() or "名稱" in c)
    df = df.rename(columns={code_col: "staCode", name_col: "staName"})
    df["staName"] = df["staName"].astype(str).str.replace("台", "臺")
    return df[["staCode", "staName"]]


def norm_code(s: pd.Series) -> pd.Series:
    """站碼正規化：歷史 CSV 為 900、JSON/站名檔可能為 0900，一律去前導零"""
    return s.astype(str).str.strip().str.lstrip("0")


def load_daily() -> pd.DataFrame:
    frames = []

    # 歷史壓縮檔（2019-04-23 ~ 2025-12-31，各年度 CSV）
    zp = download(TRA_HISTORY_ZIP_URL, RAW / "tra_history.zip", "臺鐵進出站人數歷史檔（2019–2025）")
    import zipfile
    from io import StringIO
    z = zipfile.ZipFile(zp)
    for n in z.namelist():
        if not n.endswith(".csv") or "manifest" in n or "schema" in n:
            continue
        text = z.read(n).decode("utf-8-sig", errors="replace")
        frames.append(pd.read_csv(StringIO(text), dtype=str))

    # 當期 JSON（滾動更新，目前涵蓋 2026 年）
    p = download(TRA_DAILY_URL, RAW / "tra_daily.json", "臺鐵每日各站進出站人數（當期）")
    data = json.loads(p.read_text(encoding="utf-8-sig"))
    if isinstance(data, dict):
        for v in data.values():
            if isinstance(v, list):
                data = v
                break
    frames.append(pd.DataFrame(data))

    df = pd.concat(frames, ignore_index=True)
    df["date"] = pd.to_datetime(df["trnOpDate"].astype(str).str.strip(), format="%Y%m%d", errors="coerce")
    df["staCode"] = norm_code(df["staCode"])
    for c in ("gateInComingCnt", "gateOutGoingCnt"):
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0).astype(int)
    df = df.dropna(subset=["date"]).drop_duplicates(["date", "staCode"], keep="last")
    return df


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    PROC.mkdir(parents=True, exist_ok=True)

    cal = load_calendar()
    sta = load_stations()
    daily = load_daily()

    sta_map = dict(zip(norm_code(sta["staCode"]), sta["staName"]))
    daily["staName"] = daily["staCode"].map(sta_map)

    corridor = daily[daily["staName"].isin(CORRIDOR_STATIONS)].copy()
    corridor["total"] = corridor["gateInComingCnt"] + corridor["gateOutGoingCnt"]
    corridor = corridor[["date", "staCode", "staName", "gateInComingCnt", "gateOutGoingCnt", "total"]]
    corridor.to_csv(PROC / "corridor_daily.csv", index=False, encoding="utf-8-sig")

    # ── 驗收輸出 ──
    print("\n===== 驗收 =====")
    print(f"全臺鐵原始筆數      ：{len(daily):,}")
    print(f"日期範圍            ：{daily['date'].min():%Y-%m-%d} ~ {daily['date'].max():%Y-%m-%d}")
    print(f"走廊站數（應為{len(CORRIDOR_STATIONS)}）：{corridor['staName'].nunique()}")
    missing = set(CORRIDOR_STATIONS) - set(corridor["staName"].unique())
    if missing:
        print(f"[warn] 未對到的站：{missing}")
    print(f"走廊筆數            ：{len(corridor):,}")
    print(f"行事曆日期範圍      ：{cal['date'].min():%Y-%m-%d} ~ {cal['date'].max():%Y-%m-%d}（假日 {cal['is_holiday'].sum()} 天）")


if __name__ == "__main__":
    sys.exit(main())
