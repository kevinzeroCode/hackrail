# -*- coding: utf-8 -*-
"""需求預測：LightGBM 預測走廊日搭乘量，最後60天為測試集，輸出 MAPE。

執行：python -m src.forecast
產出：data/processed/forecast.csv（歷史實際+測試預測+未來7日預測）
"""
import numpy as np
import pandas as pd
import lightgbm as lgb

from .features import (PROC, FEATURES, build_features, load_calendar,
                       load_corridor_series)

TEST_DAYS = 60


def main():
    s = load_corridor_series()
    cal = load_calendar()
    df = build_features(s, cal)

    known = df.dropna(subset=["boardings", "lag14", "roll28"]).copy()
    future = df[df["boardings"].isna()].copy()

    cutoff = known["date"].max() - pd.Timedelta(days=TEST_DAYS)
    train = known[known["date"] <= cutoff]
    test = known[known["date"] > cutoff]

    model = lgb.LGBMRegressor(
        n_estimators=600, learning_rate=0.05, num_leaves=63,
        subsample=0.9, colsample_bytree=0.9, random_state=42, verbose=-1,
    )
    model.fit(train[FEATURES], train["boardings"])

    test = test.assign(pred=model.predict(test[FEATURES]).clip(min=0))
    mape = float(np.mean(np.abs(test["pred"] - test["boardings"]) / test["boardings"]) * 100)

    future = future.assign(pred=model.predict(future[FEATURES]).clip(min=0))

    out = pd.concat([
        known[["date", "boardings", "is_holiday"]],
        future[["date", "pred", "is_holiday"]],
    ], ignore_index=True)
    out = out.merge(test[["date", "pred"]].rename(columns={"pred": "pred_test"}),
                    on="date", how="left")
    out.to_csv(PROC / "forecast.csv", index=False, encoding="utf-8-sig")

    print("===== 驗收 =====")
    print(f"訓練期間：{train['date'].min():%Y-%m-%d} ~ {train['date'].max():%Y-%m-%d}（{len(train):,} 天）")
    print(f"測試期間：{test['date'].min():%Y-%m-%d} ~ {test['date'].max():%Y-%m-%d}（{len(test)} 天）")
    print(f"測試 MAPE：{mape:.2f}%（目標 <15%）")
    print(f"未來7日預測：{future['date'].min():%Y-%m-%d} ~ {future['date'].max():%Y-%m-%d}")
    print(future[["date", "pred"]].assign(pred=lambda d: d['pred'].round().astype(int)).to_string(index=False))
    top = sorted(zip(FEATURES, model.feature_importances_), key=lambda x: -x[1])[:5]
    print("特徵重要度 Top5：", [(f, int(v)) for f, v in top])
    return mape


if __name__ == "__main__":
    main()
