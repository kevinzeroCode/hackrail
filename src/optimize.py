# -*- coding: utf-8 -*-
"""班距最佳化引擎（MVP：時段獨立枚舉）。

策略「不增班的 right-sizing」：
- 尖峰時段：班距固定為現行值（服務水準不降級），僅優化編組。
- 離峰/夜間：允許放寬班距（≥現行）或縮小編組，於載客率約束下最小化
  「牽引能耗 + λ×旅客等候成本」。
- 若需求高到現行班距＋最大編組仍不可行（如假日、大型活動），才建議
  加密班距並標記「需加開班次」。
時段彼此獨立，枚舉即為全域最佳；再生制動協同與車隊銜接為 ROADMAP
升級項（屆時上 MILP）。

執行自測：python -m src.optimize
"""
from dataclasses import dataclass

from .carbon import CAP_PER_CAR, CONSISTS, kwh_to_co2e_kg, trip_energy_kwh
from .features import HOURLY_PROFILE_HOLIDAY, HOURLY_PROFILE_WEEKDAY

HEADWAYS_MIN = [10, 12, 15, 20, 30, 40, 60]   # 可選班距（分鐘）
MAX_LOAD_FACTOR = 0.85                         # 尖峰斷面載客率上限
SECTION_FLOW_RATIO = 0.15                      # 尖峰斷面單向流量/時段搭乘量 [假設·待校正]
                                               # （含斷面重疊率×重方向占比之綜合效果，
                                               #   決賽以臺鐵到離站+票證 OD 資料校正）
LAMBDA_KWH_PER_PAX_MIN = 0.005                 # 等候成本權重（kWh當量/人·分）[政策參數]

# 時段定義：(名稱, 起時, 迄時, 現行班距[常數·可替換], 是否尖峰)
# 現行班距為 v1 簡化班表，以 TDX 定期時刻表替換；現行編組假設全日 12 輛
TIME_BANDS = [
    ("早尖峰", 6, 10, 15, True),
    ("日間離峰", 10, 16, 30, False),
    ("晚尖峰", 16, 20, 15, True),
    ("夜間", 20, 24, 40, False),
]
CUR_CARS = 12                                  # 現行固定編組假設 [常數·可替換]


@dataclass
class BandPlan:
    band: str
    hours: int
    demand: float          # 時段總搭乘量（人）
    peak_hourly: float     # 時段內最大單小時搭乘量（人/時）
    cur_headway: int
    headway: int
    consist: str
    cars: int
    load_factor: float
    energy_kwh: float      # 建議方案時段牽引能耗
    cur_energy_kwh: float  # 現行班表時段牽引能耗
    extra_service: bool    # 需加開班次（超出現行運能）

    @property
    def wait_min(self) -> float:
        return self.headway / 2.0

    @property
    def saving_kwh(self) -> float:
        return self.cur_energy_kwh - self.energy_kwh

    @property
    def saving_co2_kg(self) -> float:
        return kwh_to_co2e_kg(self.saving_kwh)


def band_energy(headway_min: int, cars: int, hours: int) -> float:
    """時段能耗：雙向、每方向每小時 60/headway 班"""
    trains_per_hour = 60.0 / headway_min
    return hours * trains_per_hour * 2 * trip_energy_kwh(cars)


def load_factor(headway_min: int, cars: int, peak_hourly_demand: float) -> float:
    cap_per_hour = (60.0 / headway_min) * cars * CAP_PER_CAR
    return peak_hourly_demand * SECTION_FLOW_RATIO / cap_per_hour


def _pick(cands, band_demand, lambda_wait, nhours):
    """在候選 (headway, consist, cars) 中挑成本最小的可行解"""
    best = None
    for h, consist, cars, lf in cands:
        energy = band_energy(h, cars, nhours)
        cost = energy + lambda_wait * band_demand * (h / 2.0)
        if best is None or cost < best[0]:
            best = (cost, h, consist, cars, lf, energy)
    return best


def optimize_day(daily_boardings: float, is_holiday: bool,
                 lambda_wait: float = LAMBDA_KWH_PER_PAX_MIN,
                 demand_multiplier: float = 1.0) -> list[BandPlan]:
    profile = HOURLY_PROFILE_HOLIDAY if is_holiday else HOURLY_PROFILE_WEEKDAY
    total = daily_boardings * demand_multiplier
    plans = []
    for band, h0, h1, cur_h, is_peak in TIME_BANDS:
        hours = list(range(h0, h1))
        nh = len(hours)
        band_demand = total * sum(profile.get(h, 0.0) for h in hours)
        peak_hourly = total * max((profile.get(h, 0.0) for h in hours), default=0.0)

        # 允許的班距：尖峰固定現行；離峰可放寬（≥現行）
        allowed = [cur_h] if is_peak else [h for h in HEADWAYS_MIN if h >= cur_h]

        def feasible_cands(headways):
            out = []
            for h in headways:
                for consist, cars in CONSISTS.items():
                    lf = load_factor(h, cars, peak_hourly)
                    if lf <= MAX_LOAD_FACTOR:
                        out.append((h, consist, cars, lf))
            return out

        cands = feasible_cands(allowed)
        extra = False
        if not cands:  # 現行運能不足 → 放寬到全部班距（加開班次）
            cands = feasible_cands(HEADWAYS_MIN)
            extra = True
        if not cands:  # 連 10min+12輛 都不夠 → 取最大運能並如實回報
            h = min(HEADWAYS_MIN)
            consist, cars = max(CONSISTS.items(), key=lambda kv: kv[1])
            cands = [(h, consist, cars, load_factor(h, cars, peak_hourly))]
            extra = True

        _, h, consist, cars, lf, energy = _pick(cands, band_demand, lambda_wait, nh)
        cur_energy = band_energy(cur_h, CUR_CARS, nh)

        plans.append(BandPlan(
            band=band, hours=nh, demand=band_demand, peak_hourly=peak_hourly,
            cur_headway=cur_h, headway=h, consist=consist, cars=cars,
            load_factor=lf, energy_kwh=energy, cur_energy_kwh=cur_energy,
            extra_service=extra,
        ))
    return plans


def summarize(plans: list[BandPlan]) -> dict:
    e_new = sum(p.energy_kwh for p in plans)
    e_cur = sum(p.cur_energy_kwh for p in plans)
    return {
        "energy_new_kwh": e_new,
        "energy_cur_kwh": e_cur,
        "saving_kwh": e_cur - e_new,
        "saving_pct": (e_cur - e_new) / e_cur * 100 if e_cur else 0.0,
        "saving_co2_kg": kwh_to_co2e_kg(e_cur - e_new),
    }


if __name__ == "__main__":
    base = 250_000  # 近似走廊平日搭乘量（forecast.csv 實際值約 24~27 萬）
    print("===== 自測 =====")
    for mult, label in [(0.5, "需求 ÷2"), (1.0, "基準"), (2.0, "需求 ×2")]:
        plans = optimize_day(base, is_holiday=False, demand_multiplier=mult)
        hs = {p.band: f"{p.headway}min/{p.cars}輛" + ("(加開)" if p.extra_service else "")
              for p in plans}
        s = summarize(plans)
        print(f"{label:8s} → {hs}")
        print(f"{'':8s}    省電 {s['saving_kwh']:,.0f} kWh（{s['saving_pct']:.1f}%）"
              f"＝減碳 {s['saving_co2_kg']/1000:.2f} tCO2e/日")

    # 方向性：離峰時段（index 1,3）需求↑班距不變疏、需求↓班距不變密
    p05 = [p.headway for p in optimize_day(base, False, demand_multiplier=0.5)]
    p10 = [p.headway for p in optimize_day(base, False, demand_multiplier=1.0)]
    p20 = [p.headway for p in optimize_day(base, False, demand_multiplier=2.0)]
    for i in (1, 3):
        assert p05[i] >= p10[i] >= p20[i], f"時段{i} 班距方向性錯誤：{p05[i]},{p10[i]},{p20[i]}"
    # 基準日應有正的節能（right-sizing 效益存在）
    s = summarize(optimize_day(base, False))
    assert s["saving_kwh"] > 0, "基準日節能應為正"
    print("自測通過：離峰班距方向性正確、基準日節能為正")
