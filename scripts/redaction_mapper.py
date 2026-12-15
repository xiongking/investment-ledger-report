#!/usr/bin/env python3
"""
投资账本深度脱敏映射与黑名单生成工具（纯 Python 标准库）。
从量化底稿 JSON（及可选 CSV 流水）生成确定性 W/L 标的编号、板块行业标签及全量防泄露黑名单。
"""

import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path

DEFAULT_META_WORDS = [
    "脱敏", "匿名", "隐去", "反反推", "防反推", "隐私", "L3", "彻底移除",
]

DEFAULT_SYSTEM_BLACKLIST = [
    "/Users/", "file:///", "同花顺", "TZZB", "Tushare", "工作底稿",
    "GC001", "R-001", "csv", "CSV", "尾号",
]

GENERIC_PREFIXES = {
    "中国", "上海", "北京", "深圳", "广东", "浙江", "江苏", "世纪",
    "东方", "北方", "南方", "华泰", "国泰", "广发", "中信", "招商",
}

GENERIC_SUFFIXES = {
    "股份", "科技", "信息", "光电", "激光", "医药", "制药", "医疗",
    "电气", "生物", "电子", "万维", "先进", "集团", "证券", "银行",
    "控股", "实业", "新材", "软件", "智能", "能源", "材料", "传媒",
}


def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RuntimeError(f"无法读取JSON文件 {path}: {exc}") from exc


def find_stocks_list(data: dict, stocks_key: str | None) -> list[dict]:
    if stocks_key:
        cur = data
        for part in stocks_key.split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                raise KeyError(f"未找到指定路径 stocks-key={stocks_key}")
        if not isinstance(cur, list):
            raise TypeError(f"stocks-key={stocks_key} 对应节点不是列表")
        return cur

    # 自动识别常见工作底稿结构
    for sec_k, sec_v in data.items():
        if isinstance(sec_v, dict):
            for k, v in sec_v.items():
                if isinstance(v, list) and k.startswith("stocks") and v and isinstance(v[0], dict) and "code" in v[0]:
                    return v
    for k, v in data.items():
        if isinstance(v, list) and v and isinstance(v[0], dict) and "code" in v[0]:
            return v
    raise KeyError("未能自动识别个股列表节点，请显式传入 --stocks-key")


def detect_pnl_field(stocks: list[dict], pnl_field: str | None) -> str:
    if pnl_field:
        return pnl_field
    candidates = [
        "trade_pnl_3y", "trade_pnl_2026", "trade_pnl",
        "total_pnl_with_div_3y", "total_pnl_with_div_2026", "pnl",
    ]
    sample = stocks[0]
    for c in candidates:
        if c in sample:
            return c
    for k in sample:
        if "pnl" in k.lower():
            return k
    raise KeyError("未能自动识别盈亏字段，请显式传入 --pnl-field")


def derive_stock_aliases(code: str, name: str) -> list[str]:
    aliases = set()
    clean_code = str(code).strip()
    clean_name = str(name).strip()
    if clean_code:
        aliases.add(clean_code)
    if clean_name:
        aliases.add(clean_name)
        no_tag = clean_name.replace("-U", "").replace("-W", "").replace(" ", "")
        if no_tag:
            aliases.add(no_tag)
        # ETF / 数字型标的保留简写前缀（如 科创100F -> 科创100，创50ETF -> 创50）
        if no_tag.endswith("ETF") and len(no_tag) > 3:
            prefix = no_tag[:-3]
            if any(ch.isdigit() for ch in prefix) and len(prefix) >= 2:
                aliases.add(prefix)
        elif no_tag.endswith("F") and any(ch.isdigit() for ch in no_tag) and len(no_tag) > 2:
            aliases.add(no_tag[:-1])
        # 普通股票派生常见2字简称，避开通用地名、行业后缀或含数字的指数基金名称
        if len(no_tag) >= 3 and "ETF" not in no_tag and not any(ch.isdigit() for ch in no_tag):
            p2 = no_tag[:2]
            if p2 not in GENERIC_PREFIXES and p2 not in GENERIC_SUFFIXES:
                aliases.add(p2)
        # 特殊尾缀简称或习惯简称建议通过 --extra-blacklist 显式注入
    return sorted(aliases)


def extract_account_tokens(csv_path: Path | None) -> tuple[list[str], list[str]]:
    raw_ids = set()
    tails = set()
    if not csv_path:
        return [], []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            acc = (row.get("账户ID") or row.get("资金账号") or "").strip()
            if acc:
                raw_ids.add(acc)
                if len(acc) >= 4:
                    tails.add(acc[-4:])
    return sorted(raw_ids), sorted(tails)


def cmd_build(args):
    wp_path = Path(args.workpaper).resolve()
    data = load_json(wp_path)
    stocks = find_stocks_list(data, args.stocks_key)
    pnl_key = detect_pnl_field(stocks, args.pnl_field)

    sorted_stocks = sorted(stocks, key=lambda x: float(x.get(pnl_key, 0.0)), reverse=True)
    winners = [s for s in sorted_stocks if float(s.get(pnl_key, 0.0)) > 0]
    losers = sorted([s for s in sorted_stocks if float(s.get(pnl_key, 0.0)) <= 0], key=lambda x: float(x.get(pnl_key, 0.0)))

    code_to_alias = {}
    alias_to_tag = {}
    stock_blacklist = set()

    for idx, s in enumerate(winners, 1):
        code = str(s["code"]).strip()
        name = str(s.get("name", "")).strip()
        market = str(s.get("market", "")).strip()
        industry = str(s.get("industry", "")).strip()
        alias = f"标的W{idx:02d}"
        tag = f"{market}·{industry}" if market and industry else (industry or market or "权益标的")
        code_to_alias[code] = {
            "alias": alias,
            "group": "W",
            "rank": idx,
            "tag": tag,
            "market": market,
            "industry": industry,
        }
        alias_to_tag[alias] = tag
        stock_blacklist.update(derive_stock_aliases(code, name))

    for idx, s in enumerate(losers, 1):
        code = str(s["code"]).strip()
        name = str(s.get("name", "")).strip()
        market = str(s.get("market", "")).strip()
        industry = str(s.get("industry", "")).strip()
        alias = f"标的L{idx:02d}"
        tag = f"{market}·{industry}" if market and industry else (industry or market or "权益标的")
        code_to_alias[code] = {
            "alias": alias,
            "group": "L",
            "rank": idx,
            "tag": tag,
            "market": market,
            "industry": industry,
        }
        alias_to_tag[alias] = tag
        stock_blacklist.update(derive_stock_aliases(code, name))

    extra_tokens = []
    if args.extra_blacklist:
        eb_path = Path(args.extra_blacklist)
        if eb_path.exists():
            loaded = load_json(eb_path)
            if isinstance(loaded, list):
                extra_tokens.extend(str(x) for x in loaded)
        else:
            extra_tokens.extend([x.strip() for x in args.extra_blacklist.split(",") if x.strip()])

    csv_path = Path(args.csv).resolve() if args.csv else None
    raw_account_ids, account_tails = extract_account_tokens(csv_path)

    system_blacklist = list(DEFAULT_SYSTEM_BLACKLIST)
    for tok in raw_account_ids + account_tails:
        if tok not in system_blacklist:
            system_blacklist.append(tok)

    result = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "source_workpaper": str(wp_path),
        "pnl_field_used": pnl_key,
        "stock_count": len(sorted_stocks),
        "winners_count": len(winners),
        "losers_count": len(losers),
        "code_to_alias": code_to_alias,
        "alias_to_tag": alias_to_tag,
        "meta_words_blacklist": list(DEFAULT_META_WORDS),
        "system_blacklist": system_blacklist,
        "raw_account_ids": raw_account_ids,
        "stock_blacklist": sorted(stock_blacklist | set(extra_tokens)),
    }

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Success! Redaction mapping ({len(sorted_stocks)} stocks: W={len(winners)}, L={len(losers)}) written to: {out_path}")


def main():
    parser = argparse.ArgumentParser(description="投资账本深度脱敏映射与黑名单生成工具")
    sub = parser.add_subparsers(dest="command", required=True)

    p_build = sub.add_parser("build", help="从量化底稿生成W/L编号映射与防泄露黑名单")
    p_build.add_argument("--workpaper", required=True, help="量化底稿 JSON 路径")
    p_build.add_argument("--stocks-key", default=None, help="可选：点分路径定位个股列表节点")
    p_build.add_argument("--pnl-field", default=None, help="可选：用于排序的盈亏字段名")
    p_build.add_argument("--csv", default=None, help="可选：交易流水 CSV 路径，用于提取真实账户ID黑名单")
    p_build.add_argument("--extra-blacklist", default=None, help="可选：逗号分隔或JSON数组形式的追加禁用词")
    p_build.add_argument("--output", required=True, help="输出映射配置 JSON 文件路径")
    p_build.set_defaults(func=cmd_build)

    args = parser.parse_args()
    try:
        args.func(args)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
