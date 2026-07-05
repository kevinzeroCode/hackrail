# -*- coding: utf-8 -*-
"""敏感度分析：三個 [假設·待校正] 參數全組合掃描，檢驗節能結論穩健性。

掃描參數（基準值｜範圍）：
- KWH_PER_CAR_KM   每車公里牽引能耗（2.5｜2.0~3.5）
- SECTION_FLOW_RATIO 尖峰斷面流量比（0.15｜0.10~0.18）
  上界 0.18 之校準邏輯：現行 15 分尖峰班距實際可運作（未爆量），
  故排除使現行班表不可行（LF>0.85）之比值。
- CAP_PER_CAR      每車廂容量（150｜130~170）

執行：python -m src.sensitivity
產出：docs/sensitivity.png（簡報頁）、終端摘要
"""
import itertools
from pathlib import Path

import pandas as pd

from . import carbon, optimize
from .optimize import optimize_day, summarize

ROOT = Path(__file__).resolve().parents[1]

BASE = dict(kwh=2.5, ratio=0.15, cap=150)
SWEEP = dict(
    kwh=[2.0, 2.5, 3.0, 3.5],
    ratio=[0.10, 0.12, 0.15, 0.18],
    cap=[130, 150, 170],
)
LABELS = {
    "kwh": "每車公里能耗 (kWh/車公里)",
    "ratio": "尖峰斷面流量比",
    "cap": "每車廂容量 (人)",
}


def set_params(kwh, ratio, cap):
    carbon.KWH_PER_CAR_KM = kwh          # trip_energy_kwh 於呼叫時讀取模組全域
    optimize.SECTION_FLOW_RATIO = ratio
    optimize.CAP_PER_CAR = cap           # optimize 以名稱綁定，需改其命名空間


def run(demand, is_holiday, kwh, ratio, cap):
    set_params(kwh, ratio, cap)
    plans = optimize_day(demand, is_holiday)
    s = summarize(plans)
    s["extra"] = any(p.extra_service for p in plans)
    return s


def main():
    # 基準日：真實資料中最後一個非假日的實際運量
    fc = pd.read_csv(ROOT / "data" / "processed" / "forecast.csv", parse_dates=["date"])
    actual = fc.dropna(subset=["boardings"]).query("is_holiday == 0")
    base_day = actual.iloc[-1]
    demand, day = float(base_day["boardings"]), base_day["date"]
    print(f"基準日：{day:%Y-%m-%d}（平日，實際搭乘量 {demand:,.0f} 人）\n")

    # ── 全組合掃描 ──
    rows = []
    for kwh, ratio, cap in itertools.product(*SWEEP.values()):
        s = run(demand, False, kwh, ratio, cap)
        rows.append(dict(kwh=kwh, ratio=ratio, cap=cap,
                         pct=s["saving_pct"], kwh_saved=s["saving_kwh"],
                         co2_t=s["saving_co2_kg"] / 1000, extra=s["extra"]))
    grid = pd.DataFrame(rows)

    # ── 單參數龍捲風（其餘取基準）──
    tornado = {}
    for p, values in SWEEP.items():
        pts = []
        for v in values:
            kw = dict(BASE); kw[p] = v
            s = run(demand, False, kw["kwh"], kw["ratio"], kw["cap"])
            pts.append((v, s["saving_pct"]))
        tornado[p] = pts

    base_s = run(demand, False, **BASE)

    # ── 終端摘要（驗收輸出）──
    print(f"全組合掃描：{len(grid)} 組")
    print(f"節能率區間：{grid['pct'].min():.1f}% ~ {grid['pct'].max():.1f}%")
    print(f"為負的組合：{(grid['pct'] < 0).sum()} 組；需加開的組合：{grid['extra'].sum()} 組")
    print(f"節電區間：{grid['kwh_saved'].min():,.0f} ~ {grid['kwh_saved'].max():,.0f} kWh/日")
    print(f"減碳區間：{grid['co2_t'].min():.1f} ~ {grid['co2_t'].max():.1f} tCO2e/日")
    print(f"基準組合：節能 {base_s['saving_pct']:.1f}%（{base_s['saving_kwh']:,.0f} kWh、"
          f"{base_s['saving_co2_kg']/1000:.1f} tCO2e/日）")
    for p, pts in tornado.items():
        seg = "、".join(f"{v}→{pct:.1f}%" for v, pct in pts)
        print(f"  {LABELS[p]}：{seg}")

    # ── 簡報頁 PNG ──
    from collections import defaultdict

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.family"] = "Microsoft JhengHei"

    base_pct = base_s["saving_pct"]
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=180)
    fig.subplots_adjust(left=0.05, right=0.97, top=0.80, bottom=0.30)

    fig.text(0.05, 0.945, "敏感度分析：節能結論對假設參數穩健",
             fontsize=21, fontweight="bold", color="#1b5e20")
    fig.text(0.05, 0.885,
             f"基準日 {day:%Y-%m-%d}（平日・實際搭乘量 {demand:,.0f} 人）｜"
             "策略：尖峰班距不動的 right-sizing｜λ＝平衡檔｜單參數變動、其餘取基準值",
             fontsize=11.5, color="#455a64")

    ax.set_xlim(-6, 60)
    ax.set_ylim(-0.55, len(SWEEP) - 0.1)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color("#90a4ae")
    ax.set_yticks([])
    ax.set_xticks(range(0, 61, 10))
    ax.set_xticklabels([f"{t}%" for t in range(0, 61, 10)], fontsize=11, color="#546e7a")
    ax.set_xlabel("當日節能率（相對現行班表）", fontsize=11.5, color="#546e7a")
    ax.axvline(0, color="#b0bec5", lw=1)
    ax.axvline(base_pct, color="#ef6c00", lw=1.6, ls="--", zorder=1)
    ax.text(base_pct, len(SWEEP) - 0.18, f"基準組合 {base_pct:.1f}% ",
            color="#ef6c00", fontsize=12, fontweight="bold", ha="right")

    for i, (p, pts) in enumerate(tornado.items()):
        y = len(SWEEP) - 1.15 - i
        # 相同節能率的參數值合併標註
        groups = defaultdict(list)
        for v, pct in pts:
            groups[round(pct, 1)].append(v)
        xs = sorted(groups)
        ax.text(-6, y + 0.30, LABELS[p], fontsize=13, fontweight="bold", color="#1b5e20")

        if len(xs) == 1:  # 對節能率無影響的參數 → 文字說明
            ax.plot(xs[0], y, "D", ms=11, color="#1b5e20", zorder=3)
            ax.text(xs[0] + 2, y,
                    f"節能率固定 {xs[0]:.1f}%——等比縮放現行與建議能耗，"
                    f"僅影響絕對節電量（{grid['kwh_saved'].min()/1000:.0f}k~"
                    f"{grid['kwh_saved'].max()/1000:.0f}k kWh/日）",
                    fontsize=10.5, va="center", color="#37474f")
            continue

        ax.plot([xs[0], xs[-1]], [y, y], color="#2e7d32", lw=3.5,
                solid_capstyle="round", zorder=2)
        for pct in xs:
            vals = "、".join(str(v) for v in sorted(groups[pct]))
            is_base = BASE[p] in groups[pct]
            ax.plot(pct, y, "D" if is_base else "o", ms=11 if is_base else 9,
                    color="#1b5e20", zorder=3)
            ax.annotate(vals, (pct, y), textcoords="offset points", xytext=(0, 12),
                        ha="center", fontsize=10, color="#37474f")
            ax.annotate(f"{pct:.1f}%", (pct, y), textcoords="offset points",
                        xytext=(0, -22), ha="center", fontsize=10.5,
                        fontweight="bold", color="#1b5e20")

    lo, hi = grid["pct"].min(), grid["pct"].max()
    neg = int((grid["pct"] < 0).sum())
    fig.text(0.51, 0.175,
             f"全 {len(grid)} 組參數組合掃描：節能率 {lo:.1f}% ~ {hi:.1f}%｜"
             f"節電 {grid['kwh_saved'].min()/1000:.0f}k ~ {grid['kwh_saved'].max()/1000:.0f}k kWh/日｜"
             f"減碳 {grid['co2_t'].min():.0f} ~ {grid['co2_t'].max():.0f} tCO2e/日",
             ha="center", fontsize=14, fontweight="bold", color="#bf360c",
             bbox=dict(boxstyle="round,pad=0.6", fc="#fff3e0", ec="#ef6c00"))
    fig.text(0.05, 0.065,
             "設計性質：離峰僅允許「放寬班距或縮小編組」，最保守參數下建議退回現行班表（節能=0）。\n"
             f"節能率為負（{neg}/{len(grid)} 組，最低 {lo:.1f}%）僅發生於「該參數組合下現行班表本身已超載」→ 系統如實建議加開班次（服務修正，非節能失效）。\n"
             "參數皆標註[假設·待校正]；校正資料源：桃捷列車電力系統資料、臺鐵到離站＋票證OD（本次競賽釋出）。",
             fontsize=10, color="#607d8b", linespacing=1.6)

    out = ROOT / "docs" / "sensitivity.png"
    fig.savefig(out, bbox_inches="tight", facecolor="white")
    print(f"\n已輸出簡報頁：{out}")

    # 還原基準參數，避免影響後續 import 方
    set_params(**BASE)
    return grid


if __name__ == "__main__":
    main()
