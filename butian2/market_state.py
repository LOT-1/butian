# coding=utf-8
"""市场状态变量与事件降仓日历（只输出风险预算上限，不生成买卖点）。

四个日频状态量（见全面升级方案 §5.3）：
  turnover_ratio_250 : 两市成交额 / 250 日均值
  margin_trend_20d   : 两融余额近 20 日变化（%）
  etf_flow_20d       : 宽基 ETF 近 20 日净申购方向（+1 / 0 / -1）
  semi_vs_dividend_60d : 半导体相对红利指数 60 日强弱势（百分点）

参考快照（2026-12-24）：turnover_ratio_250≈0.52，两融自 6 月末 3.01 万亿
降至 12-22 的 2.2223 万亿，四季度股票 ETF 净申购近 9000 亿元，
半导体近 60 日约 -30.47% 而国有大行约 +9.64%。这组数值仅作状态校准，
不是实时行情；接入日频数据时须由外部行情文件提供。

事件日历仅列公开可查的政策/议息窗口，用于降仓，不预测方向；
每年需人工复核更新，过期条目不得自动沿用。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

TIER_MULTIPLIER = {"normal": 1.0, "cautious": 0.6, "defensive": 0.3, "halt": 0.0}

# (起始日, 窗口天数, 说明) —— 仅公开日历，非交易信号
EVENT_CALENDAR = [
    (date(2027, 1, 10), 3, "关税与出口管制延期到期窗口"),
    (date(2027, 1, 27), 3, "镓锗管制暂停到期窗口"),
    (date(2027, 1, 27), 2, "FOMC 议息窗口"),
    (date(2027, 3, 17), 2, "FOMC 议息窗口"),
]


@dataclass(frozen=True)
class MarketState:
    turnover_ratio_250: float
    margin_trend_20d: float
    etf_flow_20d: int
    semi_vs_dividend_60d: float


def risk_budget(state: MarketState) -> str:
    """返回仓位档位：normal / cautious / defensive / halt。"""
    low_turn = state.turnover_ratio_250 < 0.65
    delev = state.margin_trend_20d < -3.0
    growth_out = state.semi_vs_dividend_60d < -15.0
    severe = (state.turnover_ratio_250 < 0.55 and
              state.margin_trend_20d < -5.0 and
              state.semi_vs_dividend_60d < -20.0)
    n_bad = int(low_turn) + int(delev) + int(growth_out)
    if severe:
        return "halt"
    if n_bad >= 2:
        return "defensive"
    if n_bad == 1:
        return "cautious"
    return "normal"


def event_multiplier(d: date, calendar=EVENT_CALENDAR) -> tuple[float, list[str]]:
    """事件窗口内返回 0.5 及触发事件名；否则 1.0 与空列表。"""
    hits = []
    for start, window, name in calendar:
        if start - timedelta(days=1) <= d <= start + timedelta(days=window):
            hits.append(name)
    return (0.5 if hits else 1.0), hits


def calendar_status(d: date, calendar=EVENT_CALENDAR) -> dict:
    """事件日历时效自检：过期未复核时不得静默当作"无事件"。"""
    last_end = max((start + timedelta(days=window) for start, window, _ in calendar),
                   default=None)
    stale = last_end is not None and d > last_end
    return {
        "last_event_end": last_end.isoformat() if last_end else None,
        "stale": stale,
        "review_required": stale,
        "note": "事件日历需每年人工复核；过期后事件降仓失效，输出会显式标记" if stale else "",
    }


def combined_budget(d: date, state: MarketState,
                    calendar=EVENT_CALENDAR) -> dict:
    tier = risk_budget(state)
    ev_mult, hits = event_multiplier(d, calendar)
    cal = calendar_status(d, calendar)
    return {
        "date": d.isoformat(),
        "tier": tier,
        "state_multiplier": TIER_MULTIPLIER[tier],
        "event_multiplier": ev_mult,
        "budget": TIER_MULTIPLIER[tier] * ev_mult,
        "events": hits,
        "calendar_stale": cal["stale"],
        "review_required": cal["review_required"],
        "note": "风险预算上限，不生成买卖点；宏观只做背景与压力测试",
    }


def self_test() -> dict:
    depressed = MarketState(0.52, -12.0, 1, -40.0)
    mild = MarketState(0.80, 1.0, 1, 2.0)
    out = {
        "depressed": combined_budget(date(2027, 1, 10), depressed),
        "normal": combined_budget(date(2027, 6, 1), mild),
    }
    assert out["depressed"]["tier"] == "halt"
    assert out["depressed"]["budget"] == 0.0
    assert out["depressed"]["events"]
    assert out["normal"]["tier"] == "normal" and out["normal"]["budget"] == 1.0
    assert out["depressed"]["review_required"] is False
    assert calendar_status(date(2028, 1, 1))["review_required"] is True
    return out


if __name__ == "__main__":
    import json
    print(json.dumps(self_test(), ensure_ascii=False, indent=2))
