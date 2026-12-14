"""Daily ChatGPT handoff: one fixed-format Markdown document of factual training evidence.

The document is meant to be pasted into an external chat assistant. It contains only
recorded values (Garmin, FIT file, athlete input) and clearly labelled derivations. Missing
values are written as ``UNKNOWN`` / ``NOT_RECORDED`` so the reader is never invited to guess.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app import models
from app.enums import Sport
from app.services import core, garmin, garmin_fit, performance, today
from app.services import strides as stride_rules

FORMAT = "GARMIN_TRAINING_HANDOFF_V3"
UNKNOWN = "`UNKNOWN`"
NOT_RECORDED = "`NOT_RECORDED`"
INTENSITY_LABELS = {
    "active": "運動",
    "rest": "恢復",
    "warmup": "熱身",
    "cooldown": "緩和",
    "recovery": "恢復",
    "interval": "間歇",
}


def _num(value: Any, digits: int = 0, unit: str = "") -> str:
    if value is None:
        return UNKNOWN
    text = f"{value:.{digits}f}" if isinstance(value, (int, float)) else str(value)
    return f"{text}{unit}"


def _clock(seconds: float | None, tenths: bool = False) -> str:
    if seconds is None:
        return UNKNOWN
    if tenths and seconds < 60:
        return f"00:{seconds:04.1f}"
    total = round(seconds)
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def _pace(seconds_per_km: float | None) -> str:
    if not seconds_per_km:
        return UNKNOWN
    total = round(seconds_per_km)
    return f"{total // 60:02d}:{total % 60:02d}/km"


def _bare_pace(seconds_per_km: float | None) -> str:
    return _pace(seconds_per_km).removesuffix("/km") if seconds_per_km else "—"


def _cell(value: Any, digits: int = 0) -> str:
    return "—" if value is None else f"{value:.{digits}f}"


def _table(headers: list[str], rows: list[list[str]], align: str | None = None) -> list[str]:
    marker = align or "|" + "|".join("---:" for _ in headers) + "|"
    return [
        "| " + " | ".join(headers) + " |",
        marker,
        *("| " + " | ".join(row) + " |" for row in rows),
    ]


def _metric(activity: models.GarminActivity | None, key: str) -> Any:
    return (activity.metrics or {}).get(key) if activity else None


def _session_label(item: models.CompletedSession) -> str:
    return item.title or item.workout_type


def _summary(
    item: models.CompletedSession,
    activity: models.GarminActivity | None,
    zone_info: dict[str, Any],
) -> list[str]:
    running = item.running
    meta = (activity.laps_meta or {}) if activity else {}
    analysis = meta.get("analysis") or {}
    distance_km = (
        activity.distance_m / 1000
        if activity and activity.distance_m is not None
        else running.distance_km
        if running
        else None
    )
    timer = activity.timer_seconds if activity else item.duration_minutes * 60
    pace = _metric(activity, "average_pace_seconds_per_km") or (
        running.average_pace_seconds_per_km if running else None
    )
    stride_cm = _metric(activity, "stride_length_cm")
    sensor = analysis.get("hr_sensor")
    zones = [_metric(activity, f"hr_time_in_zone_{zone}_seconds") for zone in range(1, 6)]
    app_zones = performance.zone_seconds(analysis.get("hr_histogram"), zone_info["zones"])
    rows = [
        ["Activity ID", f"`{activity.external_activity_id}`" if activity else NOT_RECORDED],
        [
            "Date / Start Time",
            (activity.start_time_local or "").replace("T", " ")
            if activity and activity.start_time_local
            else f"{item.session_date.isoformat()} {item.start_time or ''}".strip(),
        ],
        ["Garmin Activity Type", f"`{activity.activity_type}`" if activity else NOT_RECORDED],
        [
            "App Session Type",
            f"`{item.workout_type}`"
            + ("（使用者標記）" if item.workout_type != "UNCLASSIFIED" else "（尚未標記）"),
        ],
        ["Distance", f"**{distance_km:.2f} km**" if distance_km is not None else UNKNOWN],
        ["Timer Time", f"**{_clock(timer)}**"],
        ["Moving Time", _clock(activity.moving_seconds if activity else None)],
        ["Elapsed Time", _clock(activity.elapsed_seconds if activity else None)],
        ["Average Pace", f"**{_pace(pace)}**"],
        ["Average GAP（Garmin）", _pace(_metric(activity, "grade_adjusted_pace_seconds_per_km"))],
        [
            "Average / Maximum Heart Rate",
            f"**{_num(_metric(activity, 'average_hr') or (running.average_hr if running else None))}"
            f" / {_num(_metric(activity, 'max_hr') or (running.maximum_hr if running else None))}"
            " bpm**",
        ],
        [
            "Time in HR Zone 1–5（Garmin 手錶分區）",
            " / ".join(_clock(value) for value in zones) if any(zones) else UNKNOWN,
        ],
        [
            f"Time in LTHR Zone 1–5（App 分區，{_zone_label(zone_info)}）",
            " / ".join(_clock(value) for value in app_zones)
            if analysis.get("hr_histogram") and zone_info["zones"]
            else "`UNKNOWN`（需要 FIT 逐秒心率）",
        ],
        [
            "Average / Max / Normalized Power",
            f"{_num(_metric(activity, 'power_w'))} / {_num(_metric(activity, 'max_power_w'))}"
            f" / {_num(_metric(activity, 'normalized_power_w'))} W",
        ],
        [
            "Average / Max Cadence",
            f"{_num(_metric(activity, 'cadence'))} / {_num(_metric(activity, 'max_cadence'))} spm",
        ],
        ["Ground Contact Time", _num(_metric(activity, "ground_contact_time_ms"), 0, " ms")],
        ["Stride Length", f"{stride_cm / 100:.2f} m" if stride_cm else UNKNOWN],
        [
            "Vertical Oscillation / Ratio",
            f"{_num(_metric(activity, 'vertical_oscillation_cm'), 1, ' cm')} / "
            f"{_num(_metric(activity, 'vertical_ratio_percent'), 1, ' %')}",
        ],
        [
            "Elevation Gain / Loss",
            f"{_num(_metric(activity, 'elevation_m'), 1, ' m')} / "
            f"{_num(_metric(activity, 'elevation_loss_m'), 1, ' m')}",
        ],
        ["Calories", _num(_metric(activity, "calories"), 0, " kcal")],
        [
            "Aerobic / Anaerobic Training Effect",
            f"{_num(_metric(activity, 'aerobic_training_effect'), 1)} / "
            f"{_num(_metric(activity, 'anaerobic_training_effect'), 1)}（Garmin 估計）",
        ],
        [
            "Garmin Training Load",
            f"{_num(_metric(activity, 'garmin_training_load'), 1)}（Garmin 估計）",
        ],
        ["Recorded RPE", _num(item.rpe, 0) if item.rpe is not None else "`UNKNOWN`"],
        [
            "Device / HR Sensor Source",
            (
                f"{analysis.get('device') or 'UNKNOWN'}、"
                + (
                    f"外接心率 {sensor['product']}（{sensor['source_type']}）"
                    if sensor
                    else "FIT 未列出外接心率感測器（可能為腕式光學心率）"
                )
            )
            if analysis
            else "`UNKNOWN`（尚未取得 FIT）",
        ],
    ]
    return _table(["Field", "Value"], rows, "|---|---|")


def _laps(activity: models.GarminActivity | None) -> list[str]:
    laps = (activity.laps or []) if activity else []
    if not laps:
        return [
            "`LAPS_UNAVAILABLE`。尚未取得此活動的原始 FIT 檔（同步 Garmin 後會自動下載）。"
            if activity
            else "`LAPS_UNAVAILABLE`。此訓練不是 Garmin 活動。"
        ]
    triggers = {lap.get("lap_trigger") for lap in laps if lap.get("lap_trigger")}
    intro = (
        f"FIT 記錄了 {len(laps)} 圈（圈觸發：{', '.join(sorted(triggers)) or 'UNKNOWN'}）。"
        "`Time` 為計時；`GAP*` 為 App 依 FIT 海拔估算（Minetti 2002），非 Garmin 數值。"
    )
    rows = []
    for lap in laps:
        rows.append(
            [
                str(lap.get("lap")),
                INTENSITY_LABELS.get(str(lap.get("intensity")), lap.get("intensity") or "—"),
                _cell((lap.get("distance_m") or 0) / 1000, 2)
                if lap.get("distance_m") is not None
                else "—",
                _clock(lap.get("timer_seconds"), tenths=True),
                _clock(lap.get("cumulative_timer_seconds")),
                _bare_pace(lap.get("average_pace_seconds_per_km")),
                _bare_pace(lap.get("grade_adjusted_pace_seconds_per_km")),
                _cell(lap.get("average_hr")),
                _cell(lap.get("max_hr")),
                _cell(lap.get("average_power_w")),
                _cell(lap.get("max_power_w")),
                _cell(lap.get("average_cadence_spm")),
                _cell(lap.get("average_ground_contact_time_ms")),
                _cell(lap.get("average_stride_length_m"), 2),
                _cell(lap.get("average_vertical_oscillation_cm"), 1),
                _cell(lap.get("average_vertical_ratio_percent"), 1),
                f"{_cell(lap.get('total_ascent_m'), 1)} / {_cell(lap.get('total_descent_m'), 1)}",
            ]
        )
    headers = [
        "Lap",
        "類型",
        "Distance km",
        "Time",
        "Cumulative",
        "Pace min/km",
        "GAP* min/km",
        "Avg HR",
        "Max HR",
        "Avg W",
        "Max W",
        "Cadence spm",
        "GCT ms",
        "Stride m",
        "V.Osc cm",
        "V.Ratio %",
        "Elev +/− m",
    ]
    align = "|---:|---|" + "|".join("---:" for _ in headers[2:]) + "|"
    return [intro, "", *_table(headers, rows, align)]


def _halves(analysis: dict[str, Any]) -> list[str]:
    halves = analysis.get("halves") or []
    if len(halves) != 2:
        return ["**前後半程（FIT 衍生）**：`UNAVAILABLE`（FIT 樣本不足或距離少於 1 km）。"]
    rows = [
        [
            "前半" if row["half"] == "FIRST" else "後半",
            _clock(row.get("timer_seconds")),
            _bare_pace(row.get("pace_seconds_per_km")),
            _cell(row.get("average_hr"), 1),
            _cell(row.get("average_power_w")),
        ]
        for row in halves
    ]
    first, second = halves
    lines = [
        f"**前後半程（FIT 衍生）**。按記錄距離等分，各約 {first['distance_m'] / 1000:.3f} km，"
        "以 FIT 樣本內插切點；心率／功率按樣本時間加權。",
        "",
        *_table(
            ["半程", "約計時", "約配速 min/km", "平均 HR bpm", "平均功率 W"],
            rows,
            "|---|---:|---:|---:|---:|",
        ),
    ]
    if first.get("pace_seconds_per_km") and second.get("pace_seconds_per_km"):
        delta = first["pace_seconds_per_km"] - second["pace_seconds_per_km"]
        hr = (
            f"，平均心率{'高' if second['average_hr'] >= first['average_hr'] else '低'} "
            f"**{abs(second['average_hr'] - first['average_hr']):.1f} bpm**"
            if first.get("average_hr") is not None and second.get("average_hr") is not None
            else ""
        )
        lines += [
            "",
            f"後半每公里{'快' if delta >= 0 else '慢'}約 **{abs(delta):.0f} 秒**{hr}。"
            "前後半比較包含起跑心率上升、地形及任何短快段的影響。",
        ]
    return lines


_CLASS_LABEL = {
    "STRIDE": "`STRIDE`",
    "STARTUP_ACCELERATION": "`STARTUP_ACCELERATION`（起跑加速）",
    "NOT_STRIDE": "`NOT_STRIDE`（使用者確認無 strides）",
}
_REASON_LABEL = {
    "STARTS_IN_FIRST_60S": "起跑 60 秒內",
    "ISOLATED": "孤立（5 分鐘內無其他快段）",
    "PART_OF_SET": "成組",
    "SETTLES_TO_STEADY_PACE": "之後直接回到穩定配速",
    "NO_MATCHING_POWER_SURGE": "功率無相應上升",
    "POWER_SURGE": "功率同步上升",
    "LONG_RAMP": "加速段 > 30 秒",
    "MODEST_PEAK": "峰值 < 1.8 倍基準",
}


def _strides(item: models.CompletedSession, analysis: dict[str, Any]) -> list[str]:
    if not analysis:
        return []
    view = stride_rules.summary(item)
    rows_in = view["rows"]
    baseline = analysis.get("stride_baseline_pace_seconds_per_km")
    check = item.athlete_stride_check
    check_line = (
        "**使用者紀錄**：確認本次**沒有** strides；以下 FIT 偵測到的快段一律不計為 strides。"
        if check == stride_rules.CHECK_NONE
        else "**使用者紀錄**：確認本次有做 strides。"
        + ("但 FIT 未偵測到符合規則的快段。" if not view["strides"] else "")
        if check == stride_rules.CHECK_PRESENT
        else "使用者未確認是否做了 strides；以下為 FIT 偵測結果。"
    )
    rule = (
        f"偵測規則（App 由 FIT 每秒樣本衍生）：基準為全程移動中位配速 {_pace(baseline)}；"
        "平滑速度 ≥ 1.25 倍基準、持續 5–45 秒，且最佳 6 秒平均速度（手錶記錄速度）≥ 1.55 倍基準才算快段；"
        "`快段時長`只計速度達基準與最佳 6 秒速度中點以上的時間（排除加速／減速）；"
        "`慢跑`只計恢復段中速度 ≤ 1.15 倍基準的時間；與下一快段相隔超過 5 分鐘的不算恢復段。"
        "分類：起跑最初 60 秒內開始、且 5 分鐘內沒有其他快段的孤立峰值，預設為 "
        "`STARTUP_ACCELERATION` 而非 `STRIDE`；另檢查持續時間、峰值速度、功率與之後是否直接回到穩定配速"
        "（至少兩項支持時信心為 HIGH）。使用者確認沒有 strides 時，以使用者紀錄為準。"
    )
    if not rows_in:
        return ["**短快段（Strides）**：未偵測到。", "", check_line, "", rule]
    rows = []
    for row in rows_in:
        until = (
            _clock(row["recovery_seconds"])
            if row.get("recovery_until") == "NEXT"
            else f"至結束 {_clock(row['recovery_seconds'])}"
            if row.get("recovery_until") == "END"
            else "單獨一段"
        )
        jog = (
            f"**{_clock(row['jog_seconds'])}**／{_pace(row['jog_pace_seconds_per_km'])}"
            if row.get("jog_pace_seconds_per_km")
            else f"{_clock(row.get('jog_seconds'))}／—"
        )
        evidence = row.get("classification_evidence") or {}
        reasons = "、".join(
            _REASON_LABEL.get(code, code) for code in row.get("classification_reasons") or []
        )
        power = evidence.get("peak_power_ratio")
        detail = (
            f"{reasons}；峰速 {evidence.get('peak_speed_ratio', '—')}×、"
            f"功率 {f'{power}×' if power else '—'}、"
            f"信心 {row.get('classification_confidence') or '—'}"
            if evidence
            else "舊版解析，無分類證據"
        )
        rows.append(
            [
                str(row["stride"]),
                _CLASS_LABEL.get(row["effective_classification"], row["effective_classification"])
                + ("（使用者修正）" if row["classification_source"] == "ATHLETE" else ""),
                f"{row['start_km']:.2f} km／{_clock(row.get('start_timer_seconds'))}",
                f"{row['fast_seconds']:.0f} 秒",
                f"**{_pace(row['best_6s_pace_seconds_per_km'])}**",
                until,
                jog,
                _cell(row.get("max_hr_within_15s")),
                detail,
            ]
        )
    parts = [f"{view['strides']} 段 `STRIDE`"]
    if view["startup_accelerations"]:
        parts.append(f"{view['startup_accelerations']} 段 `STARTUP_ACCELERATION`")
    if view["overridden_by_athlete"]:
        parts.append(f"{view['overridden_by_athlete']} 段經使用者修正為 `NOT_STRIDE`")
    return [
        f"**短快段（Strides，FIT 衍生）**：偵測到 {len(rows_in)} 段快段，計為 {'、'.join(parts)}。",
        "",
        check_line,
        "",
        *_table(
            [
                "FIT 段次",
                "分類",
                "起點（距離／計時）",
                "快段時長",
                "穩速 6 秒配速",
                "至下一快段",
                "其中慢跑時長／均配速",
                "快段後 15 秒內最高 HR",
                "分類依據",
            ],
            rows,
        ),
        "",
        rule,
    ]


def _history(db_sessions: list[models.CompletedSession], day: date) -> list[str]:
    start = day - timedelta(days=7)
    rows = []
    for item in sorted(
        (
            row
            for row in db_sessions
            if start <= row.session_date < day and row.sport == Sport.RUNNING
        ),
        key=lambda row: (row.session_date, row.start_time is None, row.start_time),
    ):
        activity = item.garmin_activity
        analysis = ((activity.laps_meta or {}).get("analysis") or {}) if activity else {}
        running = item.running
        rows.append(
            [
                item.session_date.isoformat(),
                f"`{item.workout_type}`",
                _cell(running.distance_km, 2) if running else "—",
                _clock(item.duration_minutes * 60),
                _bare_pace(running.average_pace_seconds_per_km) if running else "—",
                _cell(running.average_hr) if running else "—",
                _cell(item.rpe) if item.rpe is not None else "—",
                (
                    "0（使用者確認無）"
                    if item.athlete_stride_check == stride_rules.CHECK_NONE
                    else str(stride_rules.count(item))
                )
                if analysis
                else "未解析",
            ]
        )
    if not rows:
        return ["前 7 天沒有跑步。"]
    return [
        f"{start.isoformat()} 至 {(day - timedelta(days=1)).isoformat()}（不含當天）。",
        "",
        *_table(
            ["Date", "Type", "Distance km", "Time", "Pace", "Avg HR", "RPE", "Strides"],
            rows,
            "|---|---|---:|---:|---:|---:|---:|---:|",
        ),
    ]


def _zone_label(zone_info: dict[str, Any]) -> str:
    if not zone_info["zones"]:
        return "LTHR 未知"
    parts = []
    for zone in zone_info["zones"]:
        if zone["min_bpm"] is None:
            parts.append(f"Z{zone['zone']} <{zone['max_bpm'] + 1}")
        elif zone["max_bpm"] is None:
            parts.append(f"Z{zone['zone']} ≥{zone['min_bpm']}")
        else:
            parts.append(f"Z{zone['zone']} {zone['min_bpm']}–{zone['max_bpm']}")
    source = "使用者設定" if zone_info["lactate_threshold_source"] == "ATHLETE" else "Garmin 手錶"
    return f"LTHR {zone_info['lactate_threshold_hr']} bpm（{source}）：{'、'.join(parts)}"


def _weekly(
    db_sessions: list[models.CompletedSession], day: date, zone_info: dict[str, Any]
) -> list[str]:
    this_monday = day - timedelta(days=day.weekday())
    rows = []
    for offset in range(3, -1, -1):
        monday = this_monday - timedelta(weeks=offset)
        sunday = monday + timedelta(days=6)
        end = min(sunday, day)
        week = [row for row in db_sessions if monday <= row.session_date <= end]
        runs = [row for row in week if row.sport == Sport.RUNNING]
        distances = [row.running.distance_km or 0 for row in runs if row.running]
        week_zones = [0.0] * len(zone_info["zones"])
        with_hr = 0
        for row in runs:
            histogram = (
                ((row.garmin_activity.laps_meta or {}).get("analysis") or {}).get("hr_histogram")
                if row.garmin_activity
                else None
            )
            if histogram:
                with_hr += 1
                for index, value in enumerate(
                    performance.zone_seconds(histogram, zone_info["zones"])
                ):
                    week_zones[index] += value
        total_zone = sum(week_zones)
        zone_cell = (
            " / ".join(f"{value / total_zone * 100:.0f}%" for value in week_zones)
            + (f"（{with_hr}/{len(runs)} 次有 FIT）" if with_hr < len(runs) else "")
            if total_zone
            else "—"
        )
        rows.append(
            [
                f"{monday.isoformat()} – {sunday.isoformat()}"
                + ("（截至當天）" if offset == 0 else ""),
                str(len(runs)),
                f"{sum(distances):.1f}",
                _clock(sum(row.duration_minutes for row in runs) * 60),
                f"{max(distances):.1f}" if distances else "—",
                str(sum(1 for row in runs if row.workout_type == "QUALITY")),
                str(sum(1 for row in runs if row.workout_type == "LONG_RUN")),
                zone_cell,
            ]
        )
    return _table(
        [
            "Week (Mon–Sun)",
            "Runs",
            "Run km",
            "Run time",
            "Longest km",
            "QUALITY runs",
            "LONG_RUN runs",
            "LTHR Z1 / Z2 / Z3 / Z4 / Z5",
        ],
        rows,
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    )


def _hours(seconds: float | None) -> str:
    if seconds is None:
        return UNKNOWN
    minutes = round(seconds / 60)
    return f"{minutes // 60}h {minutes % 60:02d}m"


def _recovery(db: Any, day: date) -> list[str]:
    snapshot = today.recovery(db, day)
    if not snapshot["available"]:
        lines = [f"`NOT_RECORDED`。Garmin 尚未提供 {snapshot['night_of']} 晚的睡眠／恢復資料。"]
    else:
        sleep, hrv, battery = snapshot["sleep"], snapshot["hrv"], snapshot["body_battery"]
        stages = " / ".join(
            _hours(sleep[key])
            for key in ("deep_seconds", "light_seconds", "rem_seconds", "awake_seconds")
        )
        week = snapshot["previous_7_days"]
        lines = [
            f"前一晚（{snapshot['night_of']} → {snapshot['date']}，Garmin 以醒來日期歸檔）。",
            "",
            *_table(
                ["Field", "Value"],
                [
                    [
                        "Sleep Time",
                        f"**{_hours(sleep['total_seconds'])}**"
                        f"（{(sleep['start_local'] or 'UNKNOWN')[11:16]} → "
                        f"{(sleep['end_local'] or 'UNKNOWN')[11:16]}）",
                    ],
                    ["Deep / Light / REM / Awake", stages],
                    [
                        "Sleep Score",
                        f"{_num(sleep['score'])}（{sleep['score_qualifier'] or 'UNKNOWN'}）",
                    ],
                    ["Garmin Sleep Feedback", f"`{sleep['feedback'] or 'UNKNOWN'}`"],
                    [
                        "Garmin Sleep Need",
                        _hours((sleep["need_minutes"] or 0) * 60)
                        if sleep["need_minutes"] is not None
                        else UNKNOWN,
                    ],
                    [
                        "Overnight HRV (avg / 5-min high)",
                        f"**{_num(hrv['last_night_average'])}** / "
                        f"{_num(hrv['last_night_5min_high'])} ms",
                    ],
                    [
                        "HRV Status / Baseline / 7-night avg",
                        f"`{hrv['status'] or 'UNKNOWN'}` / "
                        f"{_num(hrv['baseline_low'])}–{_num(hrv['baseline_high'])} ms / "
                        f"{_num(hrv['weekly_average'])} ms",
                    ],
                    [
                        "Resting HR",
                        f"**{_num(snapshot['resting_hr'])} bpm**（前 7 天平均 "
                        f"{_num(week['resting_hr_average'], 1)} bpm）",
                    ],
                    [
                        "Body Battery",
                        f"睡眠中 +{_num(battery['sleep_charge'])}；當天最高 "
                        f"{_num(battery['max'])}／最低 {_num(battery['min'])}",
                    ],
                    [
                        "Sleep HR / Stress / Wake-ups",
                        f"{_num(sleep['average_hr'])} bpm / {_num(sleep['average_stress'])} / "
                        f"{_num(sleep['awake_count'])}",
                    ],
                    [
                        "Respiration / SpO₂ avg (low)",
                        f"{_num(sleep['average_respiration'])} brpm / "
                        f"{_num(sleep['average_spo2'])}%（{_num(sleep['lowest_spo2'])}%）",
                    ],
                ],
                "|---|---|",
            ),
        ]
    rows = []
    for offset in range(7, 0, -1):
        other = today.recovery(db, day - timedelta(days=offset))
        rows.append(
            [
                other["date"],
                _hours(other["sleep"]["total_seconds"]).replace("`UNKNOWN`", "—"),
                _cell(other["sleep"]["score"]),
                _cell(other["hrv"]["last_night_average"]),
                other["hrv"]["status"] or "—",
                _cell(other["resting_hr"]),
                _cell(other["body_battery"]["sleep_charge"]),
            ]
        )
    return [
        *lines,
        "",
        "**前 7 晚（以醒來日期）**",
        "",
        *_table(
            ["Date", "Sleep", "Score", "HRV ms", "HRV Status", "RHR bpm", "BB +"],
            rows,
            "|---|---:|---:|---:|---|---:|---:|",
        ),
    ]


def _user_input(runs: list[models.CompletedSession]) -> list[str]:
    if not runs:
        return ["當天沒有跑步。"]
    lines = []
    for item in runs:
        missing = []
        if item.workout_type == "UNCLASSIFIED":
            missing.append("課程類型")
        if item.rpe is None:
            missing.append("RPE")
        if not item.subjective_feedback_text:
            missing.append("整體體感／評語")
        lines += [
            f"**{_session_label(item)}**",
            "",
            f"- App Session Type：`{item.workout_type}`",
            f"- RPE：{_num(item.rpe) if item.rpe is not None else NOT_RECORDED}",
            "- 體感／評語："
            + (
                f"「{item.subjective_feedback_text.strip()}」"
                + (
                    "（語音轉文字，經使用者確認）"
                    if item.subjective_feedback_source == "VOICE"
                    else ""
                )
                if item.subjective_feedback_text
                else NOT_RECORDED
            ),
            f"- 備註：{item.notes.strip() if item.notes else NOT_RECORDED}",
            f"- 未記錄：{'、'.join(missing)}" if missing else "- 未記錄：無",
            "",
        ]
    lines.append(
        "呼吸、肌肉疲勞、疼痛／不適及環境資料，除非寫在上方評語中，否則均為 `NOT_RECORDED`。"
    )
    return lines


def _quality(
    runs: list[tuple[models.CompletedSession, models.GarminActivity | None]], recovery_ok: bool
) -> list[str]:
    notes = []
    for item, activity in runs:
        label = _session_label(item)
        if not activity:
            notes.append(f"- {label}：非 Garmin 活動，數值為使用者手動記錄。")
            continue
        laps = activity.laps or []
        analysis = (activity.laps_meta or {}).get("analysis") or {}
        if laps:
            lap_distance = sum(lap.get("distance_m") or 0 for lap in laps)
            lap_timer = sum(lap.get("timer_seconds") or 0 for lap in laps)
            distance_ok = (
                activity.distance_m is not None and abs(lap_distance - activity.distance_m) <= 20
            )
            timer_ok = (
                activity.timer_seconds is not None and abs(lap_timer - activity.timer_seconds) <= 5
            )
            notes.append(
                f"- {label}：FIT 圈距與計時加總為 {lap_distance / 1000:.4f} km 與 "
                f"{_clock(lap_timer)}（{lap_timer:.1f} 秒），"
                + (
                    "與 Garmin 活動摘要吻合。"
                    if distance_ok and timer_ok
                    else f"與 Garmin 摘要（{(activity.distance_m or 0) / 1000:.4f} km、"
                    f"{activity.timer_seconds or 0:.1f} 秒）有差異，請以摘要為準。"
                )
            )
        else:
            notes.append(f"- {label}：尚無 FIT 圈資料；圈、半程及短快段均不可用。")
        if analysis:
            samples = analysis.get("samples") or 0
            pauses = analysis.get("pauses") or {}

            def share(count: int, total: int = samples) -> str:
                return f"{count / total * 100:.0f}%" if total else "0%"

            notes.append(
                f"  - FIT 樣本 {samples:,} 筆（約每 {analysis.get('sample_interval_seconds')} 秒一筆）；"
                f"心率 {share(analysis.get('samples_with_hr') or 0)}、功率 "
                f"{share(analysis.get('samples_with_power') or 0)}、速度 "
                f"{share(analysis.get('samples_with_speed') or 0)}。"
                + (
                    f"途中停錶 {int(pauses.get('count', 0))} 次，共 {pauses.get('seconds', 0):.0f} 秒（已從計時中扣除）。"
                    if pauses.get("count")
                    else "FIT 未記錄途中停錶。"
                )
            )
        if not _metric(activity, "grade_adjusted_pace_seconds_per_km"):
            notes.append("  - Garmin 未回傳整體 GAP。")
        if not activity.workouts:
            notes.append("  - Garmin 課表查詢回傳空清單（未連結結構化課表）。")
    notes += [
        "- `GAP*`（逐圈）由 App 依 FIT 海拔以 Minetti 2002 能量成本曲線估算，可能與 Garmin Connect"
        " 顯示的 GAP 相差數秒；整體 GAP 為 Garmin 數值。",
        "- 半程與短快段由 FIT 每秒樣本衍生，受秒級時間解析度與 GPS 速度雜訊影響。",
    ]
    if not recovery_ok:
        notes.append("- 前一晚恢復資料尚未同步；建議先在 App 按 Sync Garmin。")
    return notes


def daily_handoff(db: Any, day: date) -> str:
    """Everything recorded on one day, with history and recovery context."""
    all_sessions = core.list_completed_sessions(db)
    sessions = sorted(
        (row for row in all_sessions if row.session_date == day and row.sport == Sport.RUNNING),
        key=lambda row: (row.start_time is None, row.start_time, row.id),
    )
    return _build(db, day, "DAY", sessions, all_sessions)


def session_handoff(db: Any, session_id: int) -> str:
    """One workout from Workout Log, with the same history and recovery context."""
    item = core.get_completed_session(db, session_id)
    return _build(db, item.session_date, "SESSION", [item], core.list_completed_sessions(db))


def _build(
    db: Any,
    day: date,
    mode: str,
    sessions: list[models.CompletedSession],
    all_sessions: list[models.CompletedSession],
) -> str:
    profile = core.get_profile(db)
    zone = ZoneInfo(profile.timezone)
    runs = [row for row in sessions if row.sport == Sport.RUNNING]
    activities = [row.garmin_activity for row in runs]
    garmin.reparse_saved_fit_files(db, [item for item in activities if item is not None])
    pairs = list(zip(runs, activities, strict=True))
    recovery_ok = today.recovery(db, day)["available"]
    zone_info = performance.zone_settings(db, all_sessions)

    completeness = []
    for item, activity in pairs:
        if activity is None:
            completeness.append(f"{_session_label(item)}：手動記錄，無 Garmin 數據")
        elif activity.laps:
            strides = stride_rules.count(item)
            completeness.append(
                f"{_session_label(item)}：活動摘要及 {len(activity.laps)} 圈齊全"
                + (f"，偵測到 {strides} 段短快段" if strides else "")
            )
        else:
            completeness.append(f"{_session_label(item)}：只有活動摘要，FIT 圈資料未取得")
    completeness.append("前一晚恢復資料齊全" if recovery_ok else "前一晚恢復資料缺失")
    if any(item.rpe is None for item in runs):
        completeness.append("部分跑步未記錄 RPE")

    lines = [
        f"# {FORMAT}",
        "",
        f"- REPORT_MODE: {mode}",
        f"- GENERATED_AT: {datetime.now(zone).isoformat(timespec='seconds')}",
        f"- TIMEZONE: {profile.timezone}",
        f"- PERIOD_START: {day.isoformat()}",
        f"- PERIOD_END: {day.isoformat()}",
        "- TARGET_ACTIVITY_IDS: "
        + (
            ", ".join(f"`{activity.external_activity_id}`" for activity in activities if activity)
            or "`NONE`"
        ),
        "- DATA_SOURCE: Garmin Personal MCP（活動摘要、睡眠／HRV／靜息心率）、原始 FIT"
        "（圈、半程、短快段）、App 使用者輸入（類型、RPE、體感）",
        "- SCOPE: 只含跑步；App 不記錄其他運動。",
        f"- DATA_COMPLETENESS: {'；'.join(completeness)}。",
        "",
        "> 以下全部是記錄值或明確標示的衍生值。`UNKNOWN`／`NOT_RECORDED` 代表沒有數據，請勿推測。",
        "",
        "### 1. ACTIVITY_SUMMARY",
        "",
    ]
    if not runs:
        lines += [
            "`NO_RUN_RECORDED`。當天沒有跑步記錄。"
            if mode == "DAY"
            else "`NOT_A_RUN`。此 App 只記錄跑步。",
            "",
        ]
    for index, (item, activity) in enumerate(pairs, start=1):
        if len(pairs) > 1:
            lines += [f"#### RUN {index} · {_session_label(item)}", ""]
        lines += [*_summary(item, activity, zone_info), ""]

    lines += ["### 2. LAP_AND_INTERVAL_DATA", ""]
    if not runs:
        lines += ["`NOT_APPLICABLE`", ""]
    for index, (item, activity) in enumerate(pairs, start=1):
        if len(pairs) > 1:
            lines += [f"#### RUN {index} · {_session_label(item)}", ""]
        analysis = ((activity.laps_meta or {}).get("analysis") or {}) if activity else {}
        lines += [*_laps(activity), ""]
        if analysis:
            lines += [*_halves(analysis), "", *_strides(item, analysis), ""]

    workout_steps = [activity for activity in activities if activity and activity.workouts]
    lines += [
        "### 3. PLANNED_VS_ACTUAL",
        "",
        "`NOT_TRACKED`。App 不記錄訓練計劃；如需比對，請在對話中提供當天原定課表。"
        + (
            f" Garmin 回傳 {sum(len(a.workouts) for a in workout_steps)} 個已連結的手錶結構化課表。"
            if workout_steps
            else ""
        ),
        "",
        "### 4. RECENT_ACTIVITY_HISTORY",
        "",
        *_history(all_sessions, day),
        "",
        "### 5. WEEKLY_VOLUME_TREND",
        "",
        f"心率區間為 App 依 FIT 逐秒心率計算的 Friel 跑步區間，{_zone_label(zone_info)}。",
        "",
        *_weekly(all_sessions, day, zone_info),
        "",
        "### 6. RECOVERY_DATA",
        "",
        *_recovery(db, day),
        "",
        "### 7. USER_INPUT",
        "",
        *_user_input(runs),
        "",
        "### 8. DATA_QUALITY_NOTES",
        "",
        *_quality(pairs, recovery_ok),
        f"- 生成格式 {FORMAT}，FIT 解析版本 {garmin_fit.PARSER_VERSION}。",
        "",
    ]
    return "\n".join(lines)
