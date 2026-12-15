#!/usr/bin/env python3
"""
投资账本数据清洗核验、三支柱MTM对账与成文报告铁壁审计工具（纯 Python 标准库）。
支持原版实数模式（--mode raw）与深度脱敏标准化研究版（--mode deep）。
"""

import argparse
import csv
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

REQUIRED_CSV_COLS = ["交易日期", "操作类型", "证券代码", "证券名称", "成交数量", "发生金额", "总费用"]

DEFAULT_META_WORDS = ["脱敏", "匿名", "隐去", "反反推", "防反推", "隐私", "L3", "彻底移除"]
DEFAULT_OLD_CHART_DIRS = ["图表_近三年/", "图表_近三年_脱敏/", "图表_近三年_深度脱敏/", "图表/"]
DEFAULT_FORBIDDEN_CHARS = ["——", "「", "」"]

RE_MONEY_PRICE = re.compile(r"\d[\d,\.]*\s*(?:万元|亿元|万(?![分倍%])|亿|元)")
RE_SHARES = re.compile(r"(?<!/)\d[\d,\.]*\s*(?:千股|万股|万手|万份|股(?![份息票价东市权比]))")
RE_EXACT_DATE = re.compile(r"(?:202[0-9]-\d{2}-\d{2}|202[0-9]年\d{1,2}月\d{1,2}日)")
RE_HOME_PATH = re.compile(r"(?:/Users/[A-Za-z0-9_.-]+|/home/[A-Za-z0-9_.-]+|[A-Za-z]:\\\\Users\\\\|file:///)")
RE_RAW_ACCT_ID = re.compile(r"(?:账号|账户ID|资金账号)[^\d\n]{0,6}(\d{8,12})")


def to_float(val, default=0.0) -> float:
    if val is None or str(val).strip() == "":
        return default
    return float(str(val).replace(",", "").strip())


def mask_acc(acc_id: str, acc_type: str) -> str:
    tail = acc_id[-4:] if len(acc_id) >= 4 else "****"
    label = "信用两融账户" if ("融资融券" in acc_type or "信用" in acc_type) else "普通股票账户"
    return f"{label}(尾号{tail})"


def cmd_audit_csv(args):
    csv_path = Path(args.csv)
    if not csv_path.exists():
        raise FileNotFoundError(f"CSV文件不存在: {csv_path}")

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        cols = list(reader.fieldnames or [])
        missing_cols = [c for c in REQUIRED_CSV_COLS if c not in cols]
        if missing_cols:
            raise ValueError(f"CSV缺少必要字段: {missing_cols}")
        acc_col = "账户ID" if "账户ID" in cols else ("资金账号" if "资金账号" in cols else None)
        rows = list(reader)

    filtered = []
    for r in rows:
        d = (r.get("交易日期") or "").strip()
        if args.start_date and d < args.start_date:
            continue
        if args.end_date and d > args.end_date:
            continue
        filtered.append(r)

    if not filtered:
        raise ValueError("过滤时间范围内没有任何交易流水记录")

    op_counts = Counter()
    acc_counts = Counter()
    equity_codes = set()
    dup_counter = Counter()
    zero_amt_trades = 0
    zero_qty_trades = 0

    for r in filtered:
        op = (r.get("操作类型") or "").strip()
        code = (r.get("证券代码") or "").strip()
        acc_id = (r.get(acc_col) or "").strip() if acc_col else ""
        acc_type = (r.get("账户类型") or "").strip()
        op_counts[op] += 1
        acc_counts[mask_acc(acc_id, acc_type)] += 1
        if op in ("买入", "卖出"):
            amt = to_float(r.get("发生金额"))
            qty = to_float(r.get("成交数量"))
            if amt == 0:
                zero_amt_trades += 1
            if qty == 0:
                zero_qty_trades += 1
            if code and not code.startswith(("1318", "2040")):
                equity_codes.add(code)
        sig = (
            r.get("交易日期", ""), op, code,
            r.get("成交数量", ""), r.get("成交均价", ""), r.get("发生金额", ""), acc_id,
        )
        dup_counter[sig] += 1

    exact_dup_groups = sum(1 for v in dup_counter.values() if v > 1)
    dates = sorted((r.get("交易日期") or "").strip() for r in filtered if r.get("交易日期"))

    report = {
        "audited_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "csv_path": str(csv_path.name),
        "start_date_filter": args.start_date,
        "end_date_filter": args.end_date,
        "total_raw_rows": len(rows),
        "filtered_rows": len(filtered),
        "date_min": dates[0] if dates else None,
        "date_max": dates[-1] if dates else None,
        "columns_detected": cols,
        "account_col": acc_col,
        "account_counts_masked": dict(acc_counts),
        "op_counts": dict(op_counts),
        "unique_non_repo_trade_codes": len(equity_codes),
        "zero_amt_trades": zero_amt_trades,
        "zero_qty_trades": zero_qty_trades,
        "exact_duplicate_groups": exact_dup_groups,
    }

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Success! CSV audit passed ({len(filtered)} rows, {len(equity_codes)} equity/fund/bond codes) -> {out_path}")


def cmd_reconcile(args):
    if args.workpaper:
        wp = json.loads(Path(args.workpaper).read_text(encoding="utf-8"))
        m1 = wp.get("module1_audit_and_conservation", {})
        rec = m1.get("reconciliation_3pillar") or m1.get("reconciliation")
        if not rec:
            raise KeyError("底稿中未找到 module1_audit_and_conservation.reconciliation_3pillar 或 reconciliation")
        stocks_pnl = float(next((rec[k] for k in rec if "mtm_pnl" in k or "trade_pnl" in k), 0.0))
        net_div = float(next((rec[k] for k in rec if "dividend" in k), 0.0))
        repo_net = float(next((rec[k] for k in rec if "repo" in k and "interest" in k), 0.0))
        tzzb_profit = float(
            args.tzzb_profit
            if args.tzzb_profit is not None
            else next((rec[k] for k in rec if "daily" in k and "sum" in k or k == "tzzb_3y_total_profit"), 0.0)
        )
    else:
        if None in (args.stocks_pnl, args.net_div, args.repo_net, args.tzzb_profit):
            raise ValueError("未指定 --workpaper 时，必须同时传入 --stocks-pnl、--net-div、--repo-net 与 --tzzb-profit")
        stocks_pnl = float(args.stocks_pnl)
        net_div = float(args.net_div)
        repo_net = float(args.repo_net)
        tzzb_profit = float(args.tzzb_profit)

    three_sum = round(stocks_pnl + net_div + repo_net, 2)
    diff = round(three_sum - tzzb_profit, 2)
    denom = max(abs(tzzb_profit), 1.0)
    diff_pct = abs(diff) / denom * 100.0
    match_pct = max(0.0, 100.0 - diff_pct)
    passed = diff_pct <= float(args.max_diff_pct)

    res = {
        "reconciled_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "stocks_mtm_pnl": round(stocks_pnl, 2),
        "net_dividend": round(net_div, 2),
        "repo_net_interest": round(repo_net, 2),
        "three_pillar_sum": three_sum,
        "tzzb_benchmark_profit": round(tzzb_profit, 2),
        "diff_amount": diff,
        "diff_pct": round(diff_pct, 4),
        "match_pct": round(match_pct, 4),
        "max_allowed_diff_pct": float(args.max_diff_pct),
        "passed": passed,
    }

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

    if not passed:
        print(f"Reconciliation FAILED: sum={three_sum:+,.2f} vs bench={tzzb_profit:+,.2f} (match={match_pct:.3f}%)", file=sys.stderr)
        sys.exit(1)
    print(f"Success! 3-pillar MTM reconciliation passed: match={match_pct:.3f}% (diff={diff:+,.2f}) -> {out_path}")


def cmd_audit_report(args):
    report_path = Path(args.report)
    if not report_path.exists():
        raise FileNotFoundError(f"报告文件不存在: {report_path}")

    text = report_path.read_text(encoding="utf-8")
    lines = text.splitlines()

    errors = []
    sec_errors = []
    meta_errors = []
    untouched_results = {}

    # 1. 基础 Markdown 排版与富元素检验
    for bad in DEFAULT_FORBIDDEN_CHARS:
        cnt = text.count(bad)
        if cnt > 0:
            errors.append(f"Forbidden char '{bad}' found {cnt} times")

    for ln_no, ln in enumerate(lines, 1):
        is_chk = ln.startswith("- [ ] ")
        if ln.strip() == "---" or (ln.startswith("- ") and not is_chk) or ln.startswith("* ") or ln.startswith("#####"):
            errors.append(f"Forbidden markdown syntax line {ln_no}: {ln[:60]}")

    bq_lines = sum(1 for ln in lines if ln.startswith(">"))
    u_open = text.count("<u>")
    u_close = text.count("</u>")
    checklist_cnt = sum(1 for ln in lines if ln.startswith("- [ ] "))
    bold_markers = text.count("**")

    if bq_lines < args.min_blockquotes:
        errors.append(f"Blockquotes too few: {bq_lines} < {args.min_blockquotes}")
    if u_open != u_close or u_open < args.min_underlines:
        errors.append(f"Underline mismatch/insufficient: open={u_open}, close={u_close}, min={args.min_underlines}")
    if checklist_cnt < args.min_checklists:
        errors.append(f"Checklist items too few: {checklist_cnt} < {args.min_checklists}")
    if bold_markers % 2 != 0:
        errors.append(f"Unbalanced bold markers **: {bold_markers}")

    # 2. 图表完整性校验
    img_links = re.findall(r"!\[[^\]]*\]\(([^)]+\.png)\)", text)
    if args.expected_charts is not None and len(img_links) != args.expected_charts:
        errors.append(f"Expected {args.expected_charts} charts embedded, found {len(img_links)}")
    if len(set(img_links)) != len(img_links):
        errors.append(f"Duplicate chart embeddings: total={len(img_links)}, unique={len(set(img_links))}")

    chart_dir_path = Path(args.chart_dir) if args.chart_dir else None
    chart_base_root = report_path.parent
    min_chart_size = None
    for rel in img_links:
        p = Path(rel) if Path(rel).is_absolute() else (chart_base_root / rel)
        if not p.exists():
            errors.append(f"Missing chart file: {p}")
        else:
            sz = p.stat().st_size
            min_chart_size = sz if min_chart_size is None else min(min_chart_size, sz)
            if sz < args.min_chart_bytes:
                errors.append(f"Chart smaller than {args.min_chart_bytes} bytes: {rel} ({sz})")
        if chart_dir_path is not None:
            expected_prefix = chart_dir_path.name + "/"
            if not rel.startswith(expected_prefix):
                errors.append(f"Chart path does not use expected dir '{expected_prefix}': {rel}")

    # 3. 隐私与防泄露审计（raw vs deep）
    bl_data = {}
    if args.blacklist_json:
        bl_data = json.loads(Path(args.blacklist_json).read_text(encoding="utf-8"))

    for ln_no, ln in enumerate(lines, 1):
        if RE_HOME_PATH.search(ln):
            sec_errors.append(f"HOME_PATH_LEAK line {ln_no}: {ln[:80]}")

    for raw_acc in bl_data.get("raw_account_ids", []):
        if raw_acc in text:
            sec_errors.append(f"RAW_ACCOUNT_ID leak: {raw_acc}")
    for m_acc in RE_RAW_ACCT_ID.finditer(text):
        sec_errors.append(f"RAW_ACCOUNT_ID pattern leak: {m_acc.group(0)}")

    if args.mode == "deep":
        meta_words = bl_data.get("meta_words_blacklist", DEFAULT_META_WORDS)
        for mw in meta_words:
            if mw in text:
                meta_errors.append(f"Meta wording found: {mw} (count={text.count(mw)})")

        for tok in bl_data.get("system_blacklist", []):
            if tok in text:
                sec_errors.append(f"System blacklist token found: {tok}")

        for stk in bl_data.get("stock_blacklist", []):
            if stk in text:
                sec_errors.append(f"Stock blacklist token found: {stk}")

        for old_dir in (args.old_chart_dirs.split(",") if args.old_chart_dirs else DEFAULT_OLD_CHART_DIRS):
            d_clean = old_dir.strip()
            if d_clean and d_clean in text:
                errors.append(f"Forbidden stale chart dir reference: {d_clean}")

        for ln_no, ln in enumerate(lines, 1):
            for tag, rx in [("MONEY_PRICE", RE_MONEY_PRICE), ("SHARES", RE_SHARES), ("EXACT_DATE", RE_EXACT_DATE)]:
                for m in rx.finditer(ln):
                    sec_errors.append(f"{tag} leak line {ln_no}: '{m.group(0)}' in {ln[:80]}")

    # 4. 既有历史文件零改动校验
    for spec in args.untouched_files:
        if ":" not in spec:
            errors.append(f"Invalid --untouched-files spec (expected path:size): {spec}")
            continue
        p_str, exp_str = spec.rsplit(":", 1)
        p_obj = Path(p_str)
        exp_sz = int(exp_str)
        if not p_obj.exists():
            errors.append(f"Untouched check missing file: {p_obj}")
        else:
            act_sz = p_obj.stat().st_size
            untouched_results[str(p_obj.name)] = {"expected": exp_sz, "actual": act_sz, "match": act_sz == exp_sz}
            if act_sz != exp_sz:
                errors.append(f"Untouched file size changed: {p_obj.name} ({act_sz} != {exp_sz})")

    all_err_count = len(errors) + len(sec_errors) + len(meta_errors)
    summary = {
        "audited_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "mode": args.mode,
        "report": str(report_path.name),
        "lines": len(lines),
        "bytes": report_path.stat().st_size,
        "charts_embedded": len(img_links),
        "min_chart_bytes": min_chart_size,
        "rich_md": {
            "blockquotes": bq_lines,
            "underlines": u_open,
            "checklists": checklist_cnt,
            "bold_pairs": bold_markers // 2,
        },
        "untouched_files": untouched_results,
        "meta_word_errors": meta_errors,
        "security_errors": sec_errors[:100],
        "security_error_total": len(sec_errors),
        "format_errors": errors,
        "passed": all_err_count == 0,
    }

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    if all_err_count > 0:
        print(f"Audit FAILED: format={len(errors)}, security={len(sec_errors)}, meta={len(meta_errors)} -> {out_path}", file=sys.stderr)
        sys.exit(1)
    print(f"Success! Report audit ({args.mode} mode, {len(img_links)} charts, 0 errors) -> {out_path}")


def main():
    parser = argparse.ArgumentParser(description="投资账本数据核验、三支柱对账与报告门禁审计工具")
    sub = parser.add_subparsers(dest="command", required=True)

    p_csv = sub.add_parser("audit-csv", help="校验交易流水CSV结构与完整性")
    p_csv.add_argument("--csv", required=True, help="交易流水 CSV 路径")
    p_csv.add_argument("--start-date", default=None, help="可选：起始交易日 YYYY-MM-DD")
    p_csv.add_argument("--end-date", default=None, help="可选：结束交易日 YYYY-MM-DD")
    p_csv.add_argument("--output", required=True, help="输出核验摘要 JSON 路径")
    p_csv.set_defaults(func=cmd_audit_csv)

    p_rec = sub.add_parser("reconcile", help="执行三支柱MTM守恒对账门禁")
    p_rec.add_argument("--workpaper", default=None, help="可选：量化底稿 JSON 路径")
    p_rec.add_argument("--stocks-pnl", type=float, default=None, help="权益标的MTM交易盈亏之和")
    p_rec.add_argument("--net-div", type=float, default=None, help="税后净股息收入")
    p_rec.add_argument("--repo-net", type=float, default=None, help="国债逆回购净利息")
    p_rec.add_argument("--tzzb-profit", type=float, default=None, help="账面基准累计收益")
    p_rec.add_argument("--max-diff-pct", type=float, default=0.5, help="允许最大误差百分比，默认 0.5%%")
    p_rec.add_argument("--output", required=True, help="输出对账结果 JSON 路径")
    p_rec.set_defaults(func=cmd_reconcile)

    p_rep = sub.add_parser("audit-report", help="成文报告排版、图表完整性与防泄露铁壁审计")
    p_rep.add_argument("--mode", choices=["raw", "deep"], required=True, help="审计模式：raw(原版实数) 或 deep(深度脱敏标准化)")
    p_rep.add_argument("--report", required=True, help="Markdown 报告路径")
    p_rep.add_argument("--chart-dir", default=None, help="预期图表目录路径")
    p_rep.add_argument("--expected-charts", type=int, default=None, help="预期嵌入图表张数")
    p_rep.add_argument("--min-chart-bytes", type=int, default=100000, help="单张图表最小体积(字节)，默认100000")
    p_rep.add_argument("--blacklist-json", default=None, help="redaction_mapper.py 生成的映射与黑名单JSON")
    p_rep.add_argument("--old-chart-dirs", default=None, help="deep模式下禁止引用的旧目录(逗号分隔)")
    p_rep.add_argument("--untouched-files", nargs="*", default=[], help="历史保护文件校验，格式为 path:size")
    p_rep.add_argument("--min-blockquotes", type=int, default=40, help="最少引用块行数，默认40")
    p_rep.add_argument("--min-underlines", type=int, default=35, help="最少下划线对数，默认35")
    p_rep.add_argument("--min-checklists", type=int, default=5, help="最少勾选清单条数，默认5")
    p_rep.add_argument("--output", required=True, help="输出审计结果 JSON 路径")
    p_rep.set_defaults(func=cmd_audit_report)

    args = parser.parse_args()
    try:
        args.func(args)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
