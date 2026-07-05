# -*- coding: utf-8 -*-
"""能耗與碳排計算常數與函式。

常數證據等級（fable-mind 三級標註）：
[已驗證]  EF_KGCO2E_PER_KWH = 0.474
          113年度電力排碳係數，經濟部能源署 114-04-14 公告
          https://www.moeaea.gov.tw/ecw/populace/content/ContentDesc.aspx?menu_id=26678
[公開資料·近似] CORRIDOR_KM = 103
          縱貫線基隆—新竹營業里程約 103 公里（臺鐵營業里程表）
[假設·待校正] KWH_PER_CAR_KM = 2.5
          走停密集之通勤電聯車牽引能耗常見文獻區間約 2~4 kWh/車公里，
          MVP 取中間偏保守值；決賽可用桃捷「列車運行資料（電力系統）」
          或臺鐵實測值校正。
[假設·待校正] CAP_PER_CAR = 150
          每車廂容量（座位+立位）假設值；EMU900 實際值依臺鐵公告校正。
"""

EF_KGCO2E_PER_KWH = 0.474      # [已驗證] 113年度電力排碳係數
CORRIDOR_KM = 103.0            # [公開資料·近似] 基隆—新竹
KWH_PER_CAR_KM = 2.5           # [假設·待校正]
CAP_PER_CAR = 150              # [假設·待校正]

CONSISTS = {                   # 編組選項：名稱 → 車廂數 [公開資料：臺鐵現役車型級距]
    "6輛（EMU900半編組級）": 6,
    "8輛（EMU800級）": 8,
    "12輛（EMU3000級）": 12,
}


def trip_energy_kwh(cars: int, km: float = CORRIDOR_KM) -> float:
    """單一班次（單向走完全程）牽引能耗"""
    return km * KWH_PER_CAR_KM * cars


def kwh_to_co2e_kg(kwh: float) -> float:
    return kwh * EF_KGCO2E_PER_KWH


def gco2e_per_pkm(total_kwh: float, passengers: float, avg_trip_km: float = 35.0) -> float:
    """每延人公里碳排放（gCO2e/pkm）。avg_trip_km 為平均旅次長 [假設]。"""
    pkm = max(passengers * avg_trip_km, 1e-9)
    return kwh_to_co2e_kg(total_kwh) * 1000.0 / pkm
