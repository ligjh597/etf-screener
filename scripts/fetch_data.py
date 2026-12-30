#!/usr/bin/env python3
"""抓取 A 股 ETF 日线并计算趋势指标，输出 data.json。

数据来源：Yahoo Finance（非国内数据接口）。
- 日线：query1.finance.yahoo.com/v8/finance/chart/<symbol>
- 规模：query1.finance.yahoo.com/v10/finance/quoteSummary/<symbol> 的
  summaryDetail.totalAssets（需要 cookie + crumb；取不到记为 null，即“未知”）。

只用 Python 标准库。单只失败不中断整体；节假日无新数据时使用最近交易日数据，
脚本仍成功产出 data.json。
"""
import http.cookiejar
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ETFS_FILE = ROOT / "etfs.json"
OUT_FILE = ROOT / "data.json"
BEIJING = timezone(timedelta(hours=8))
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=1y&interval=1d"
SUMMARY_URL = (
    "https://query1.finance.yahoo.com/v10/finance/quoteSummary/{symbol}"
    "?modules=summaryDetail&crumb={crumb}"
)
REQUEST_INTERVAL = 0.25  # 秒，限速，避免触发 Yahoo 限流
RETRIES = 3


def http_get_json(opener, url, timeout=20):
    last_err = None
    for attempt in range(RETRIES):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with opener.open(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:  # 网络错误、HTTP 错误、JSON 解析错误都重试
            last_err = exc
            if attempt < RETRIES - 1:
                time.sleep(1.5 * (attempt + 1))
    raise last_err


def make_opener_with_crumb():
    """建立带 cookie 的 opener 并取 crumb；失败返回 (opener, None)。"""
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    crumb = None
    try:
        # 访问 fc.yahoo.com 主要是为了拿到 cookie，状态码不重要
        try:
            opener.open(urllib.request.Request("https://fc.yahoo.com", headers=HEADERS), timeout=15)
        except Exception:
            pass
        req = urllib.request.Request(
            "https://query1.finance.yahoo.com/v1/test/getcrumb", headers=HEADERS
        )
        with opener.open(req, timeout=15) as resp:
            crumb = resp.read().decode("utf-8").strip() or None
    except Exception as exc:
        print(f"[warn] 获取 crumb 失败，规模将记为未知: {exc}", file=sys.stderr)
    return opener, crumb


def fetch_bars(opener, symbol):
    """返回 [(日期字符串, 收盘价, 成交量), ...]，按日期升序，剔除缺失值。"""
    data = http_get_json(opener, CHART_URL.format(symbol=symbol))
    result = (data.get("chart") or {}).get("result") or []
    if not result:
        raise ValueError("chart 接口无数据")
    node = result[0]
    timestamps = node.get("timestamp") or []
    quote = ((node.get("indicators") or {}).get("quote") or [{}])[0]
    closes = quote.get("close") or []
    volumes = quote.get("volume") or []
    bars = []
    for ts, close, volume in zip(timestamps, closes, volumes):
        if close is None:
            continue
        date = datetime.fromtimestamp(ts, tz=BEIJING).strftime("%Y-%m-%d")
        bars.append((date, float(close), float(volume) if volume else 0.0))
    if len(bars) < 30:
        raise ValueError(f"日线数量不足: {len(bars)}")
    return bars


def fetch_aum(opener, crumb, symbol):
    """尝试取基金规模（元）；取不到返回 None。"""
    if not crumb:
        return None
    url = SUMMARY_URL.format(symbol=symbol, crumb=urllib.parse.quote(crumb))
    try:
        data = http_get_json(opener, url)
        result = (data.get("quoteSummary") or {}).get("result") or []
        if not result:
            return None
        total = (result[0].get("summaryDetail") or {}).get("totalAssets") or {}
        raw = total.get("raw")
        return float(raw) if raw else None
    except Exception:
        return None


def ema_series(values, period=20):
    """标准递推 EMA，k=2/(period+1)，以首个值起步、用全部历史预热。"""
    k = 2.0 / (period + 1)
    ema = values[0]
    series = [ema]
    for value in values[1:]:
        ema = value * k + ema * (1 - k)
        series.append(ema)
    return series


def compute(etf, bars, aum):
    closes = [b[1] for b in bars]
    emas = ema_series(closes, 20)
    close = closes[-1]
    ema20 = emas[-1]
    ema20_5d_ago = emas[-6]  # 5 个交易日前
    last20 = bars[-20:]
    # 成交额为估算：成交量 × 收盘价 的近 20 日均值（元）
    avg_amount_20d = sum(v * c for _, c, v in last20) / len(last20)
    return {
        "code": etf["code"],
        "name": etf["name"],
        "index": etf["index"],
        "category": etf["category"],
        "symbol": etf["symbol"],
        "date": bars[-1][0],
        "close": round(close, 4),
        "ema20": round(ema20, 4),
        "ema20_5d_ago": round(ema20_5d_ago, 4),
        "uptrend": bool(close > ema20 and ema20 > ema20_5d_ago),
        "avg_amount_20d": round(avg_amount_20d, 2),
        "aum": aum,
    }


def main():
    etfs = json.loads(ETFS_FILE.read_text(encoding="utf-8"))
    opener, crumb = make_opener_with_crumb()
    rows = []
    failures = []
    for i, etf in enumerate(etfs):
        try:
            bars = fetch_bars(opener, etf["symbol"])
            aum = fetch_aum(opener, crumb, etf["symbol"])
            rows.append(compute(etf, bars, aum))
        except Exception as exc:
            failures.append({"code": etf["code"], "symbol": etf["symbol"], "error": str(exc)})
            print(f"[warn] {etf['symbol']} {etf['name']} 失败: {exc}", file=sys.stderr)
            rows.append({
                "code": etf["code"], "name": etf["name"], "index": etf["index"],
                "category": etf["category"], "symbol": etf["symbol"],
                "date": None, "close": None, "ema20": None, "ema20_5d_ago": None,
                "uptrend": None, "avg_amount_20d": None, "aum": None,
            })
        if i < len(etfs) - 1:
            time.sleep(REQUEST_INTERVAL)

    data_dates = [r["date"] for r in rows if r["date"]]
    payload = {
        "generated_at": datetime.now(BEIJING).strftime("%Y-%m-%d %H:%M:%S"),
        "timezone": "Asia/Shanghai",
        "data_date": max(data_dates) if data_dates else None,
        "source": "Yahoo Finance",
        "note": "成交额为成交量×收盘价的估算；规模取不到时为 null（未知）。",
        "count": len(rows),
        "uptrend_count": sum(1 for r in rows if r["uptrend"]),
        "aum_known_count": sum(1 for r in rows if r["aum"] is not None),
        "failures": failures,
        "etfs": rows,
    }
    OUT_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"完成：共 {len(rows)} 只，数据日期 {payload['data_date']}，"
        f"上涨趋势 {payload['uptrend_count']} 只，规模已知 {payload['aum_known_count']} 只，"
        f"失败 {len(failures)} 只 -> {OUT_FILE}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
