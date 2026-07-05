# GreenPulse 專案指引（給 Claude Code）

HackRail 2026「綠色鐵路與永續創新」MVP。構想書在上層目錄
（`../HackRail 鐵客松產品或服務構想書_填寫版.docx`），本專案是其可運行驗證。

## 環境注意（重要）

- 開發機的 `python` 可能指到無 pip 的 venv。若遇到 `No module named pip/docx`，
  改用 Microsoft Store Python 絕對路徑：
  `%LOCALAPPDATA%\Microsoft\WindowsApps\PythonSoftwareFoundation.Python.3.11_*\python.exe`
- 依賴：`pip install -r requirements.txt`（streamlit / pandas / lightgbm / plotly / requests）
- 模組執行要用 `-m`（如 `python -m src.forecast`），因為 src 內用相對匯入

## 常用指令

```bash
python src/fetch_data.py    # 資料下載（有快取，已存在則 skip）
python -m src.forecast      # 重訓模型 → data/processed/forecast.csv + MAPE
python -m src.optimize      # 最佳化自測（方向性 + 節能為正）
python -m src.sensitivity   # 敏感度掃描 → docs/sensitivity.png（改常數後重跑）
streamlit run app.py        # 儀表板
```

## 驗收標準（改動後必跑）

1. `python -m src.forecast` MAPE < 15%（目前 5.59%）
2. `python -m src.optimize` 自測斷言全過
3. `python app.py` bare-mode 執行 exit 0（快速煙霧測試）
4. 減碳量級 sanity：單日節能 10³~10⁵ kWh、減碳 < 100 tCO₂e，超出即檢查參數

## 誠實分級慣例（沿用 /fable 技能）

程式常數與 UI 一律標註證據等級：`[已驗證]`（跑過/原始來源）、
`[公開資料]`（二手有出處）、`[假設·待校正]`（明說並寫校正路徑）。
新增任何數字前先想：這是哪一級？能不能升級？

## 模型使用策略

- **原則：計畫用最聰明的模型，執行可用便宜的。** 計畫錯誤會被下游每步放大；
  計畫 token 少、含金量高，貴模型花在這裡總成本增加有限。
- `/plan`＋Fable/Opus → 架構決策、資料策略、演算法選型、卡關除錯（同招敗兩次）、code review
- Sonnet → 照計畫檔寫程式、重複性修改、跑測試修小錯
- Haiku → 機械性批次任務（改名、格式化）
- 計畫檔存於 `~/.claude/plans/`，切換模型後照計畫執行不丟脈絡
- 小模型執行時先 `/fable` 載入工作紀律
- 判斷法則：**錯了很貴或很難發現 → 聰明模型；錯了馬上看得出 → 便宜模型**

## 領域脈絡速查

- 走廊：基隆—新竹 16 站（清單在 `src/fetch_data.py:CORRIDOR_STATIONS`）
- 排碳係數 0.474 kgCO₂e/度＝113年度，能源署 114-04-14 公告；年度更新時改 `src/carbon.py`
- 分時分布是模擬的（`src/features.py:HOURLY_PROFILE_*`）——拿到競賽分時資料後第一件事就是替換它
- 現行班表是簡化常數（`src/optimize.py:TIME_BANDS`）——TDX 註冊後用真實時刻表替換（SOP 在 docs/DATA.md）
