# DATA — 資料源清單與取得方式

## MVP 已使用（真實資料，`src/fetch_data.py` 自動下載）

| 資料集 | 提供機關 | 粒度 | 下載方式 |
|---|---|---|---|
| 臺鐵每日各站點進出站人數 | 臺鐵公司 | 站×日 | [dataset/8792](https://data.gov.tw/dataset/8792)：歷史 ZIP（2019-04~2025-12）＋當期 JSON（2026 起，月更） |
| 臺鐵車站基本資料集 | 臺鐵公司 | 站 | [dataset/33425](https://data.gov.tw/dataset/33425)：staCode→站名對照（注意：歷史檔站碼無前導零，需正規化） |
| 政府行政機關辦公日曆表 | 人事行政總處 | 日 | [dataset/14718](https://data.gov.tw/dataset/14718)：108~116 年各年度 CSV（編碼混雜，utf-8-sig/cp950 都要試） |
| 113年度電力排碳係數 0.474 | 經濟部能源署 | 常數 | [公告頁](https://www.moeaea.gov.tw/ecw/populace/content/ContentDesc.aspx?menu_id=26678)，每年 4 月更新 |

實測（2026-07-05）：合併後 536,643 筆，2019-04-23 ~ 2026-07-01，走廊 16 站全對應。

## 競賽釋出資料（決賽階段替換模擬/假設參數）

構想書資料來源表所列 8 筆，用途對應：

| 資料 | 替換什麼 |
|---|---|
| 臺鐵 列車實際到離站時間、誤點分鐘/原因 | 現行班表 baseline、準點約束、（二期）再生制動協同 |
| 臺鐵 瓶頸路段容量（114年路線利用率） | 最佳化的容量約束校準 |
| 臺鐵 歷史異常事件日誌 | 異常情境庫（PRD 功能7） |
| 北捷 票卡交易、列車擁擠度 | OD 分析、`SECTION_FLOW_RATIO` 校正、捷運模組 |
| 桃捷 發車班距、列車電力系統 | `KWH_PER_CAR_KM` 實測校正（目前為假設值 2.5） |
| 高鐵 分時運量、準點率 | `HOURLY_PROFILE_*` 分時分布替換（目前為模擬曲線） |

## TDX 註冊 SOP（取得臺鐵定期時刻表→真實現行班距）

1. 到 [tdx.transportdata.tw](https://tdx.transportdata.tw/) 註冊會員（email 驗證＋審核）
2. 會員中心取得 Client Id / Client Secret
3. Token：`POST https://tdx.transportdata.tw/auth/realms/TDXConnect/protocol/openid-connect/token`
   （`grant_type=client_credentials`）
4. 臺鐵定期時刻表：`GET /api/basic/v3/Rail/TRA/GeneralTrainTimetable`；
   即時位置：`GET /api/basic/v3/Rail/TRA/TrainLiveBoard`
5. 憑證放環境變數 `TDX_CLIENT_ID` / `TDX_CLIENT_SECRET`，**不要 commit**

## 已知資料陷阱（踩過的）

- dataset/8792 的「JSON」資源只有**當期年度**，完整歷史在「壓縮檔」資源（ZIP 內各年度 CSV，檔名 Big5）
- 站碼格式不一致：歷史 CSV `900`、部分來源 `0900` → `norm_code()` 一律去前導零
- 辦公日曆表各年度欄位名稱略異 → 用「日期」「放假」關鍵字比對欄位
