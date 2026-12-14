# Garmin 資料層與 Local Fitness 功能對照

本次範圍是 Layer 1：取得、保存、整合和追溯訓練事實。沒有新增 readiness 分數、BUILD/HOLD/REDUCE 政策或自動改課表；「Garmin 資料」不代表要求資料庫加密，本版維持本地 SQLite。

## Local Fitness 實際提供什麼

依 2026-11-15 查閱的 [README](https://github.com/natejswenson/local-fitness/blob/main/README.md)、[每日匯入程式](https://github.com/natejswenson/local-fitness/blob/main/src/local_fitness/ingest/daily.py)、[活動細節程式](https://github.com/natejswenson/local-fitness/blob/main/src/local_fitness/ingest/details.py) 及 [資料庫模型](https://github.com/natejswenson/local-fitness/blob/main/src/local_fitness/db.py)：

| 功能 | Local Fitness | 本系統改動前 | 本輪處理 |
| --- | --- | --- | --- |
| Garmin 擷取 | python-garminconnect 登入、日期補抓、活動分頁、近期重抓；另可匯入官方資料匯出 ZIP | Strava 跑步摘要及 laps；沒有 Garmin 日常資料管線 | 直接呼叫現有 Garmin Personal MCP，沿用其認證，寫入本地資料庫 |
| 活動資料 | 摘要、laps、心率區間；需要時抓取並快取心率採樣 | 已有跑步距離、時間、心率、步頻及詳細運動記錄 | 原生 Garmin 活動 ID、摘要、詳細回應、aggregate split summaries、可取得的 workout prescription |
| 每日資料 | 睡眠、靜息心率、壓力、Body Battery、步數等 | 少量手動 recovery check-in；沒有持續自動資料 | 新增 Garmin 每日摘要、睡眠及 HRV；不覆蓋手動感受 |
| 主觀回饋 | 手動活動與 RPE、酸痛、主觀觀察 | 手動 RPE、跑後文字／語音回饋、手機攀岩記錄 | 保留；未提供的 RPE 為 null；取消表單預設 RPE |
| 資料完整性 | 同步歷史、補缺、來源與錯誤、部分成功 | Strava ID 去重，但沒有整合日常資料的同步審計 | 原生 ID 去重、歷史活動配對、同步狀態、日期範圍、缺失／失敗區分、payload 版本 |
| 訓練分析 | CTL/ATL/TSB、個人基線、趨勢／異常／相關性／恢復模式 | 有舊 deterministic engine，正常記錄流程已停用計分 | 留待 Layer 2；本輪只呈現事實 |
| 單次運動評估 | deterministic report card、完成度、Markdown/PDF、心率圖 | 計劃與實際對照、週／月報告 | 保留事實對照；不採用其評分規則 |
| 計劃流程 | 草稿、提交、修訂、Google Calendar 整合 | 月度 block、週度匯入預覽、Calendar、計劃修訂歷史 | 原有能力保留；Layer 4 另議 |
| 教練介面 | MCP 工具、知識／偏好／記憶、read-only SQL、排程摘要與 email/PDF；以 agent 為介面，沒有現成 Web UI | React 手機／桌面介面、可選 AI 匯入、Training Notes | 沿用本系統介面；按要求移除 Training Notes 和 Progress |

Local Fitness 的公開說明明確排除 HRV，與作者使用的裝置資料條件有關。你的 MCP 可以提供 HRV，因此本系統保存它，但不由 HRV 推導訓練決策。

我們借鑑的是「可重試的同步、缺失不補造、資料來源可追溯、按需取得細節」，沒有複製其程式碼或採用其教練評分。

## 本輪資料路徑

```text
Garmin Personal MCP（現有登入）
  -> backend read-only MCP client
  -> 原始來源版本 provider_payloads
  -> garmin_activities / garmin_daily_metrics
  -> 配對或建立 completed_sessions（客觀資料）

手機手動攀岩 / RPE / 跑後回饋
  -> completed_sessions 及 sport details（主觀與手動資料）

本地資料 -> Workout Log / Data Sources / 週報 / 月報 / JSON 備份
```

### 來源和單位

- Garmin 原始距離用 metres；timer、moving、elapsed 各自以 seconds 儲存，不能互相代替。Workout Log 使用 timer 轉成 minutes。
- 平均配速由 Garmin averageSpeed（m/s）換算；不從心率或訓練標籤推斷跑步類型。
- Garmin running cadence 已是總步數／分鐘，不套用舊 Strava 的單側步頻倍增。
- 保留 Garmin 活動當地日期／時間和 UTC 時間。跨時區旅行仍以提供者的活動日期為準；不把 UTC 日期當成當地日期。
- 每日資料保留 Garmin calendarDate。`summary`、`sleep`、`hrv` 各自有最近嘗試、最近有效觀察及缺失欄位記錄。
- 原始 payload 以 provider、kind、external key、內容 SHA-256 去重。同一資料不重複存；來源內容改變則新增版本，保留取回時間及 normalizer version。
- Garmin 的 Training Effect、training load 和 Body Battery 是來源提供的讀數／模型輸出，不等於本系統驗證過的能力、負荷或健康判定。

### 去重和人工資料保留

- Garmin activity ID 是來源唯一鍵。已連結的活動重抓時更新客觀量測，保留 RPE、回饋、運動類型、筆記及計劃關聯。
- 首次匯入會找相同日期、距離相近且開始時間相近的現有跑步；沒有開始時間時用時長輔助。僅一個候選才自動配對，多個候選需要人工選擇。
- 匹配容許值放在 backend configuration，預設開始時間／時長差 120 秒、距離差 max(100 m, 2%)。這是去重判準，不是訓練安全閾值。
- 無候選且有有效時長時，直接建立事實記錄；類型為 `UNCLASSIFIED`，RPE 為 null。Inbox 用來補充資料，不阻擋保存客觀訓練量。
- 不自動選擇當日計劃。使用者在 Review 明確選擇後，才建立關聯並新增計劃狀態修訂。
- 刪除連結運動時標記 Garmin 來源為 excluded，避免下一次同步重新建立。原始來源仍保留用於追溯。
- 舊 Strava 匯入資料僅留作歷史來源，不再呼叫 Strava。既有 laps 仍標成 previously recorded，不假裝是新 Garmin laps。

### 同步和完整性

- 預設重抓最近 28 天；畫面每次最多 31 天，可以按日期補抓。
- 後端 CLI 自動把較長區間拆成 31 天：`cd backend && .venv/bin/python -m app.garmin_sync --start 2026-02-09 --end 2026-11-15`。
- 活動分頁有上限；活動細節預設每次最多 12 筆，既有歷史詳細資料使用快取。還有待抓細節時標為 PARTIAL，重跑同一範圍繼續。
- 每日來源各自處理，睡眠失敗不會阻止保存活動或 HRV。失敗／缺失不會用 null 覆蓋既有讀數；畫面及報告標記保留值為舊讀數。
- Sync history 分 SUCCESS、PARTIAL、FAILED、RUNNING；PARTIAL 可能是缺日、缺細節或其中一個端點失敗，不能解讀為完整資料已齊全。
- MCP 請求預設至少相隔 1 秒；遇到限流訊息等待 60 秒重試一次。仍受限時停止新增請求並保存部分成功狀態；CLI 停止跨區間回填，等稍後重試。
- 本輪是按鈕／CLI 同步，沒有擅自建立排程或通知。

### 還缺什麼

- 逐圈 laps 來自原始活動檔：同步時用 MCP 的 `garmin_download_activity` 下載 ZIP/.fit 到 `backend/data/garmin_fit/`，再由 `garmin_fit.py` 解析 lap 訊息（時間、累計時間、距離、配速、心率、功率、步頻、觸地時間、步幅、垂直振幅、垂直振幅比）。FIT 不含 Garmin 的逐圈 GAP，所以逐圈 GAP 是根據 FIT 海拔記錄（Minetti 2002）估算並標示為估算值；整次活動的 GAP 用 Garmin 自己的數值。逐秒 HR/GPS 曲線仍未匯入。
- 現有資料版本可追溯，但尚沒有一般化的資料修正事件介面或所有欄位的逐欄來源歷史；原始 payload 仍可重做 normalization。
- 沒有建立長期增量排程、跨程序分散式同步鎖或多使用者權限。本機單服務適用。
- 分析、可回測政策、訓練策略比較、個人負荷反應模型，依序留待 Layer 2–5。

## 本次刪除邊界

Migration `51af22178e16` 刪除 Training Notes、coaching principles、running estimates、threshold estimates、TB2 benchmarks、gym sets／colour progress 和 route benchmarks 的專屬資料表；對應 UI、服務、API、AI note processing 和測試亦移除。舊 Alembic migration 保留，讓既有資料庫可順序升級。

已完成的跑步／攀岩記錄、RPE、跑後回饋、session notes、計劃、計劃修訂、monthly blocks 仍保留。Session notes 是一次訓練的事實回饋，與已移除的知識庫 Training Notes 不同。

JSON 備份版本為 1.4。舊 1.0–1.3 備份仍可驗證後恢復，但已刪除功能的表會明確略過，新 Garmin 表初始化為空；1.4 備份缺表則拒絕。刪表 migration 的 downgrade 只恢復表結構；要取回刪除資料需要使用遷移前備份。

## FIT 衍生分析（解析版本 5）

每次跑步的 FIT 每秒記錄另外衍生兩項，存在 `garmin_activities.laps_meta.analysis`，並寫入每日 handoff：

- 前後半程：按記錄距離等分，切點在樣本之間內插；心率／功率按樣本時間加權；停錶時間從計時中扣除。
- 短快段（strides）：基準＝全程移動樣本（≥ 1.5 m/s）的中位速度。平滑速度 ≥ 1.25 倍基準、持續 5–45 秒，且最佳 6 秒平均速度（優先用手錶記錄速度，否則以距離計）≥ 1.55 倍基準才算（以使用者真實跑步校準：真正的 strides 約 1.6–1.9 倍，結尾加速約 1.4–1.47 倍）。`快段時長`只計速度達「基準與最佳 6 秒速度中點」以上的時間；恢復段為快段結束至下一快段開始（或活動結束），其中 `慢跑` 只計速度 ≤ 1.15 倍基準的時間及其距離配速；與下一快段相隔超過 5 分鐘的標為單獨一段。
- 快段分類（解析版本 5）：每段快段都有 `classification`。起跑最初 60 秒內開始、且前後 5 分鐘內沒有其他快段的孤立峰值，預設為 `STARTUP_ACCELERATION`，不算 `STRIDE`。同時記錄並檢查證據 `classification_evidence`（開始秒數、快段時長、峰值速度／基準、最佳 6 秒功率／移動中位功率、快段後 20–80 秒速度／基準、所屬組大小）；支持起跑加速的訊號為：之後直接回到穩定配速（0.85–1.20 倍）、功率無相應上升（< 1.35 倍）、加速段 > 30 秒、峰值 < 1.8 倍，至少兩項成立時信心 `HIGH`，否則 `MEDIUM`。同在 60 秒內但屬於成組快段的仍為 `STRIDE`。
- 使用者紀錄優先：`completed_sessions.athlete_stride_check`（`NONE`／`PRESENT`／空）。使用者確認 `NONE` 時，所有偵測為 `STRIDE` 的快段在讀取時改為 `NOT_STRIDE`（來源 `ATHLETE`），計數、Calendar、匯出一律以此為準；FIT 原始分類保持不變。`PRESENT` 只記錄確認，不改偵測結果。
- 心率直方圖（`hr_histogram`）：每個整數 bpm 的計時秒數（停錶扣除、長間隔上限 10 秒），讓任何分區模型都能事後套用而不必重讀 FIT。
- 最佳成績（`best_efforts`）：400m、1K、1 mile、3K、5K、10K、15K、半馬、30K、全馬，各取單次跑步內最快的連續一段（以手錶記錄距離計，終點在樣本間內插）。含單步速度 > 10 m/s 的區段（GPS 跳點）跳過；整段平均快於 6.5 m/s（≤ 1 mile）或 6.0 m/s 亦捨棄。
- 手錶分區設定（`watch_hr_zones`）：從 FIT `time_in_zone`（session）讀出手錶當時的最大心率、乳酸閾心率與 Garmin 分區上限，僅作來源紀錄。
- App 心率區間：Friel 跑步區間，以 LTHR 為基準（Z1 <85%、Z2 85–89%、Z3 90–94%、Z4 95–99%、Z5 ≥100%）。LTHR 以使用者在設定中填寫的值為準；未填則用最近一次 FIT 中手錶的 `threshold_heart_rate`。
- 單次曲線（配速、心率、海拔、步頻、功率、觸地時間、步幅、垂直振幅）於查看時從本機 FIT 讀取並降採樣至 ≤ 1500 點，不存進資料庫；配速以 15 秒置中平滑。
- 同類比較：有休息／恢復圈（或手動圈明顯快慢交替）者視為間歇，需相同組數且每組距離或時間相差 ≤ 12%；其餘視為持續跑，需同一跑步類型且距離相差 ≤ 20%。效率＝每次心跳前進公尺數（以 GAP 計）；漂移＝前後半程速度／心率比下降百分比。
- 舊跑步的 FIT 可在 Data Sources 一次性下載（每批 6 個，只讀 Garmin）。
- 解析版本提高後，已下載的 FIT 檔會在下次同步或匯出時於本機重新解析，不需重新下載。

