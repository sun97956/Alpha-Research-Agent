"""Deterministic factor formula engine, adapted from Alpha-Mining-Harness V1.

This module computes formula values only. It does not calculate or judge
predictive metrics. Set ALPHA_RESEARCH_DATA_DIR or call configure() to locate
the local Parquet data directory.
"""

import ast
import os

import numpy as np
import pandas as pd

# ============================================================
# 参数（本文件内部固定值）
# ============================================================
BASE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("ALPHA_RESEARCH_DATA_DIR", os.path.join(os.getcwd(), "data"))
DATA_PATH = os.path.join(DATA_DIR, "panel.parquet")
SEC_PATH = os.path.join(DATA_DIR, "securities.parquet")
MEMB_PATH = os.path.join(DATA_DIR, "membership_intervals.parquet")
BENCH_PATH = os.path.join(DATA_DIR, "spy_benchmark.parquet")
PRECOMP_PATH = os.path.join(DATA_DIR, "precomp_fields.parquet")
LOAD_END = "2016-12-31"   # Inclusive signal/feature loading cutoff.
ALLOW_STATIC_SECTOR = os.environ.get("ALPHA_RESEARCH_ALLOW_STATIC_SECTOR", "0") == "1"

def configure(data_dir=None, load_end=None, allow_static_sector=None):
    """Configure local market-data paths and the inclusive load cutoff."""
    global DATA_DIR, DATA_PATH, SEC_PATH, MEMB_PATH, BENCH_PATH, PRECOMP_PATH
    global LOAD_END, ALLOW_STATIC_SECTOR
    if data_dir is not None:
        DATA_DIR = os.path.abspath(os.fspath(data_dir))
        DATA_PATH = os.path.join(DATA_DIR, "panel.parquet")
        SEC_PATH = os.path.join(DATA_DIR, "securities.parquet")
        MEMB_PATH = os.path.join(DATA_DIR, "membership_intervals.parquet")
        BENCH_PATH = os.path.join(DATA_DIR, "spy_benchmark.parquet")
        PRECOMP_PATH = os.path.join(DATA_DIR, "precomp_fields.parquet")
    if load_end is not None:
        LOAD_END = str(load_end)
    if allow_static_sector is not None:
        ALLOW_STATIC_SECTOR = bool(allow_static_sector)

def load_raw_close():
    """Load unmasked close prices for forward labels.

    Factor formulas use the membership-masked close in load_wide(). Forward
    labels must instead use raw prices: future index membership must not decide
    whether a stock's return label exists.
    """
    df = pd.read_parquet(
        DATA_PATH,
        columns=["date", ID_COL, "close"],
        filters=[("date", "<=", pd.Timestamp(LOAD_END))],
    )
    return df.pivot(index="date", columns=ID_COL, values="close").sort_index()
ID_COL = "permno"          # 股票标识列
FIELDS = [
    "open", "high", "low", "close", "volume", "mktcap", "mktret",
    "ivol20", "resid_ret",
]
# 公式可用字段；ivol20、resid_ret 为固定 20 日窗口的预计算残差类字段。
MIN_STOCKS = 30            # 当日参与 IC 计算的股票少于此数，当日 IC 记缺失
SECTOR_OF = {}             # permno（int）→ GICS 行业名；load_wide 时填充

# ============================================================
# 读数据：把行情表按字段拆成宽表（行=交易日，列=股票）
# 成分口径：只保留落在 S&P 500 成分区间内的股票-日，区间外置缺失
# ============================================================
def build_membership_mask(close, membership_intervals):
    """Build a signal-date point-in-time membership mask for a wide close panel."""
    by_permno = {
        int(permno): group
        for permno, group in membership_intervals.groupby(ID_COL)
    }
    mask = pd.DataFrame(False, index=close.index, columns=close.columns)
    for column in close.columns:
        intervals = by_permno.get(int(column))
        if intervals is None:
            continue
        inside = pd.Series(False, index=close.index)
        for start_date, end_date in zip(
            intervals["start_date"],
            intervals["end_date"],
            strict=False,
        ):
            interval_end = (
                pd.Timestamp.max.normalize() if pd.isna(end_date) else end_date
            )
            inside |= (
                (close.index >= start_date) & (close.index <= interval_end)
            )
        mask[column] = inside
    return mask


def load_wide(include_raw_close=False):
    df = pd.read_parquet(DATA_PATH, filters=[("date", "<=", pd.Timestamp(LOAD_END))])
    df = df.sort_values(["date", ID_COL])
    wide = {}
    for f in ("open", "high", "low", "close", "volume", "mktcap"):
        wide[f] = df.pivot(index="date", columns=ID_COL, values=f)
    close = wide["close"]
    raw_close = close.copy()
    memb = pd.read_parquet(MEMB_PATH)
    mask = build_membership_mask(close, memb)
    for f in ("open", "high", "low", "close", "volume", "mktcap"):
        wide[f] = wide[f].where(mask)
    bench = pd.read_parquet(BENCH_PATH, filters=[("date", "<=", pd.Timestamp(LOAD_END))])
    mkt = bench.set_index("date")["vwretd"].reindex(close.index)
    wide["mktret"] = pd.DataFrame(
        np.repeat(mkt.to_numpy()[:, None], len(close.columns), axis=1),
        index=close.index, columns=close.columns)
    sec = pd.read_parquet(SEC_PATH)
    SECTOR_OF.clear()
    for permno, name in zip(sec[ID_COL], sec["sector_name"], strict=False):
        if isinstance(name, str) and name:
            SECTOR_OF[int(permno)] = name
    ivol, resid = _precomp_fields(close, wide["mktret"])
    wide["ivol20"] = ivol.where(mask)
    wide["resid_ret"] = resid.where(mask)
    if include_raw_close:
        wide["raw_close"] = raw_close
    return wide

def _precomp_fields(close, mktret):
    """预计算市场模型残差类字段（窗口固定 20 日，只用当日及以前数据）：
    ivol20 = 个股日收益对市场收益滚动回归的残差标准差（特质波动）；
    resid_ret = 当日残差收益（个股收益减窗口内拟合值）。
    结果缓存到 data/precomp_fields.parquet；缓存覆盖本次数据段时直接读，
    覆盖不足（如样本外段超出缓存年份）时重算并覆盖缓存。"""
    if os.path.exists(PRECOMP_PATH):
        cached = pd.read_parquet(PRECOMP_PATH)
        if cached["date"].max() >= close.index.max():
            ivol = cached.pivot(index="date", columns=ID_COL, values="ivol20")
            resid = cached.pivot(index="date", columns=ID_COL, values="resid_ret")
            return (ivol.reindex(index=close.index, columns=close.columns),
                    resid.reindex(index=close.index, columns=close.columns))
    r = close / close.shift(1) - 1
    w = 20
    mean_r = r.rolling(w, min_periods=w).mean()
    mean_m = mktret.rolling(w, min_periods=w).mean()
    var_r = r.rolling(w, min_periods=w).var()
    var_m = mktret.rolling(w, min_periods=w).var()
    cov = r.rolling(w, min_periods=w).cov(mktret)
    beta = cov / var_m
    alpha = mean_r - beta * mean_m
    resid_var = (var_r - beta ** 2 * var_m).clip(lower=0)
    ivol = np.sqrt(resid_var)
    resid = r - (alpha + beta * mktret)
    try:
        long = pd.DataFrame({
            "date": np.repeat(close.index.to_numpy(), len(close.columns)),
            ID_COL: np.tile(close.columns.to_numpy(), len(close.index)),
            "ivol20": ivol.to_numpy().ravel(),
            "resid_ret": resid.to_numpy().ravel()})
        long.to_parquet(PRECOMP_PATH, index=False)
    except Exception:
        pass
    return ivol, resid

# ============================================================
# 算公式：表达式只能用算子清单中的算子与九个字段
# 缺失规则：任一算子所需位置输入缺失，输出缺失；时序窗口缺一日，输出缺失
# ============================================================
def _rank_cs(x):
    # 截面排名：(名次-1)/(股票数-1)，并列取平均名次，缺失不参与
    n = x.notna().sum(axis=1)
    r = x.rank(axis=1, method="average")
    out = (r - 1).div(n - 1, axis=0)
    return out.where(n >= 2)

def _ts_rank(x, d):
    score = pd.DataFrame(0.0, index=x.index, columns=x.columns)
    valid = x.notna().rolling(d, min_periods=d).sum() == d
    for j in range(1, d):
        prev = x.shift(j)
        score = score + (prev < x).astype(float) + 0.5 * (prev == x).astype(float)
    out = score / (d - 1)
    return out.where(valid)

def _ts_corr(x, y, d):
    out = x.rolling(d, min_periods=d).corr(y)
    valid = (x.notna() & y.notna()).rolling(d, min_periods=d).sum() == d
    return out.where(valid)

def _gt(a, b):
    out = (a > b) * 1.0
    mask = a.notna() if hasattr(a, "notna") else None
    if hasattr(b, "notna"):
        mask = b.notna() if mask is None else mask & b.notna()
    return out.where(mask) if mask is not None and hasattr(out, "where") else out

def _rank_sector(x):
    if not SECTOR_OF:
        raise ValueError("行业数据不可用，无法使用 rank_sector")
    out = pd.DataFrame(np.nan, index=x.index, columns=x.columns)
    names = {SECTOR_OF.get(int(c)) for c in x.columns} - {None}
    for name in names:
        cols = [c for c in x.columns if SECTOR_OF.get(int(c)) == name]
        out[cols] = _rank_cs(x[cols])
    return out

def _sector_mean(x):
    if not SECTOR_OF:
        raise ValueError("行业数据不可用，无法使用 sector_mean")
    out = pd.DataFrame(np.nan, index=x.index, columns=x.columns)
    names = {SECTOR_OF.get(int(c)) for c in x.columns} - {None}
    for name in names:
        cols = [c for c in x.columns if SECTOR_OF.get(int(c)) == name]
        m = x[cols].mean(axis=1).to_numpy()
        out[cols] = np.repeat(m[:, None], len(cols), axis=1)
    return out

def _sign(a):
    if hasattr(a, "sub"):
        return (a > 0) * 1.0 - (a < 0) * 1.0
    return float(np.sign(a))

def _sqrt(a):
    if hasattr(a, "where"):
        return np.sqrt(a.where(a >= 0))
    return float(np.sqrt(a)) if a >= 0 else float("nan")

def _inverse(a):
    if hasattr(a, "replace"):
        return (1.0 / a).replace([np.inf, -np.inf], np.nan)
    return 1.0 / a if a else float("nan")

def _power(a, p):
    with np.errstate(invalid="ignore", divide="ignore", over="ignore"):
        if hasattr(a, "pow"):
            return a.pow(p)
        return float(np.power(a, p))

def _signed_power(a, p):
    if hasattr(a, "abs"):
        return _sign(a) * a.abs().pow(p)
    return float(np.sign(a) * (abs(a) ** p))

def _zscore(x):
    m = x.mean(axis=1)
    s = x.std(axis=1)
    out = x.sub(m, axis=0).div(s, axis=0)
    return out.where((s > 0) & (x.notna().sum(axis=1) >= 2))

def _winsorize(x):
    lo = x.quantile(0.01, axis=1)
    hi = x.quantile(0.99, axis=1)
    return x.clip(lower=lo, upper=hi, axis=0)

def _resid_cs(a, b):
    # 逐日截面一元回归 a ~ b 取残差；任一缺失记缺失，有效股票不足或 b 无方差记缺失
    mask = a.notna() & b.notna()
    af = a.where(mask).fillna(0.0)
    bf = b.where(mask).fillna(0.0)
    n = mask.sum(axis=1).astype(float)
    ma = af.sum(axis=1) / n
    mb = bf.sum(axis=1) / n
    da = (af - ma.values[:, None]).where(mask, 0.0)
    db = (bf - mb.values[:, None]).where(mask, 0.0)
    var = (db * db).sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        beta = (da * db).sum(axis=1) / var
    out = da - beta.values[:, None] * db
    ok = (n >= MIN_STOCKS) & (var > 0)
    return out.where(mask & ok.values[:, None])

def _where(c, a, b):
    cond = c > 0
    if hasattr(cond, "values"):
        # c 是 DataFrame：逐格选择，a、b 可为 DataFrame 或标量
        av = a.values if hasattr(a, "values") else a
        bv = b.values if hasattr(b, "values") else b
        return pd.DataFrame(np.where(cond.values, av, bv),
                            index=c.index, columns=c.columns)
    return a if cond else b

def _ts_arg_extreme(x, d, want_max):
    # 距窗口内极值出现位置的天数（0 表示就在当日）；窗口含缺失记缺失
    def f(w):
        if np.isnan(w).any():
            return np.nan
        idx = int(np.argmax(w)) if want_max else int(np.argmin(w))
        return float(len(w) - 1 - idx)
    return x.rolling(d, min_periods=d).apply(f, raw=True)

def _ts_beta(a, b, d):
    cov = a.rolling(d, min_periods=d).cov(b)
    var = b.rolling(d, min_periods=d).var()
    out = cov / var
    valid = (a.notna() & b.notna()).rolling(d, min_periods=d).sum() == d
    return out.where(valid & (var > 0))

OPS = {
    "neg": lambda a: -a,
    "abs": lambda a: a.abs() if hasattr(a, "abs") else abs(a),
    "log": lambda a: np.log(a.where(a > 0) if hasattr(a, "where") else a),
    "rank": _rank_cs,
    "rank_sector": _rank_sector,
    "sector_mean": _sector_mean,
    "gt": _gt,
    "delay": lambda a, d: a.shift(d),
    "delta": lambda a, d: a - a.shift(d),
    "ts_mean": lambda a, d: a.rolling(d, min_periods=d).mean(),
    "ts_sum": lambda a, d: a.rolling(d, min_periods=d).sum(),
    "ts_std": lambda a, d: a.rolling(d, min_periods=d).std(),
    "ts_min": lambda a, d: a.rolling(d, min_periods=d).min(),
    "ts_max": lambda a, d: a.rolling(d, min_periods=d).max(),
    "ts_rank": _ts_rank,
    "ts_corr": _ts_corr,
    "sign": _sign,
    "sqrt": _sqrt,
    "inverse": _inverse,
    "power": _power,
    "signed_power": _signed_power,
    "zscore": _zscore,
    "winsorize": _winsorize,
    "resid": _resid_cs,
    "where": _where,
    "ts_median": lambda a, d: a.rolling(d, min_periods=d).median(),
    "ts_skew": lambda a, d: a.rolling(d, min_periods=d).skew(),
    "ts_kurt": lambda a, d: a.rolling(d, min_periods=d).kurt(),
    "ts_decay": lambda a, d: a.ewm(halflife=d, min_periods=d).mean(),
    "ts_count": lambda a, d: a.rolling(d, min_periods=d).sum(),
    "ts_argmax": lambda a, d: _ts_arg_extreme(a, d, True),
    "ts_argmin": lambda a, d: _ts_arg_extreme(a, d, False),
    "ts_beta": _ts_beta,
}
WINDOW_OPS = {
    "delay", "delta", "ts_mean", "ts_sum", "ts_std", "ts_min", "ts_max",
    "ts_rank", "ts_corr", "ts_median", "ts_skew", "ts_kurt", "ts_decay",
    "ts_count", "ts_argmax", "ts_argmin", "ts_beta",
}

# ============================================================
# 扩展算子（仅本运行目录的副本，正本 engine.py 未改）
# 为转写 WQ/指标类公式补充 ema、decay_linear、scale、逐元素 max/min、
# ts_slope、ts_quantile、ts_product。
# 缺失规则与正本一致：窗口内缺一日，输出缺失
# ============================================================
def _ema(a, d):
    return a.ewm(span=d, adjust=False, min_periods=d).mean()

def _decay_linear(a, d):
    # 线性衰减加权平均：当日权重 d，昨日 d-1，……，最旧 1
    total = d * (d + 1) / 2
    s = None
    v = None
    for j in range(d):
        w = d - j
        sh = a.shift(j)
        s = w * sh.fillna(0) if s is None else s + w * sh.fillna(0)
        v = w * sh.notna() if v is None else v + w * sh.notna()
    return (s / total).where(v == total)

def _scale(a):
    out = a.div(a.abs().sum(axis=1), axis=0)
    return out.replace([np.inf, -np.inf], np.nan)

def _emax(a, b):
    if isinstance(a, pd.DataFrame) and isinstance(b, pd.DataFrame):
        return pd.DataFrame(
            np.maximum(a.to_numpy(), b.to_numpy()),
            index=a.index,
            columns=a.columns,
        )
    if isinstance(a, pd.DataFrame):
        return pd.DataFrame(np.maximum(a.to_numpy(), b), index=a.index, columns=a.columns)
    return pd.DataFrame(np.maximum(a, b.to_numpy()), index=b.index, columns=b.columns)

def _emin(a, b):
    if isinstance(a, pd.DataFrame) and isinstance(b, pd.DataFrame):
        return pd.DataFrame(
            np.minimum(a.to_numpy(), b.to_numpy()),
            index=a.index,
            columns=a.columns,
        )
    if isinstance(a, pd.DataFrame):
        return pd.DataFrame(np.minimum(a.to_numpy(), b), index=a.index, columns=a.columns)
    return pd.DataFrame(np.minimum(a, b.to_numpy()), index=b.index, columns=b.columns)

def _ts_slope(a, d):
    # 窗口内对时间序号 s=0..d-1 的最小二乘斜率，用移位加权和实现
    sbar = (d - 1) / 2
    denom = d * (d * d - 1) / 12
    s = None
    for k in range(d):
        c = (d - 1 - k) - sbar
        sh = a.shift(k)
        s = c * sh.fillna(0) if s is None else s + c * sh.fillna(0)
    valid = a.notna().rolling(d, min_periods=d).sum() == d
    return (s / denom).where(valid)

def _ts_quantile(a, d, q):
    return a.rolling(d, min_periods=d).quantile(q)

def _ts_product(a, d):
    return a.rolling(d, min_periods=d).apply(np.prod, raw=True)

OPS.update({
    "ema": _ema,
    "decay_linear": _decay_linear,
    "scale": _scale,
    "max": _emax,
    "min": _emin,
    "ts_slope": _ts_slope,
    "ts_quantile": _ts_quantile,
    "ts_product": _ts_product,
})
WINDOW_OPS.update({"ema", "decay_linear", "ts_slope", "ts_product"})


def _eval(node, wide):
    if isinstance(node, ast.Expression):
        return _eval(node.body, wide)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)):
            return float(node.value)
        raise ValueError(f"不支持的常数：{node.value!r}")
    if isinstance(node, ast.Name):
        if node.id in FIELDS:
            return wide[node.id]
        raise ValueError(f"不允许的字段名：{node.id}")
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_eval(node.operand, wide)
    if isinstance(node, ast.BinOp):
        a = _eval(node.left, wide)
        b = _eval(node.right, wide)
        if isinstance(node.op, ast.Add):
            return a + b
        if isinstance(node.op, ast.Sub):
            return a - b
        if isinstance(node.op, ast.Mult):
            return a * b
        if isinstance(node.op, ast.Div):
            out = a / b
            if hasattr(out, "replace"):
                out = out.replace([np.inf, -np.inf], np.nan)
            return out
        raise ValueError("只允许 + - * / 四种运算")
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in OPS:
            raise ValueError(f"不允许的算子：{ast.dump(node.func)[:40]}")
        name = node.func.id
        arity = {
            "neg": 1, "abs": 1, "log": 1, "rank": 1,
            "rank_sector": 1, "sector_mean": 1, "ts_corr": 3,
            "sign": 1, "sqrt": 1, "inverse": 1, "zscore": 1,
            "winsorize": 1, "where": 3, "ts_beta": 3,
            "scale": 1, "ts_quantile": 3,
        }.get(name, 2)
        if len(node.args) != arity:
            raise ValueError(f"算子 {name} 需要 {arity} 个参数，给了 {len(node.args)} 个")
        args = [_eval(a, wide) for a in node.args]
        if name == "ts_quantile":
            d = args[1]
            if not isinstance(d, float) or d < 1 or d != int(d):
                raise ValueError("算子 ts_quantile 的窗口 d 必须是正整数")
            return OPS[name](args[0], int(d), args[2])
        if name in WINDOW_OPS:
            d = args[-1]
            if not isinstance(d, float) or d < 1 or d != int(d):
                raise ValueError(f"算子 {name} 的窗口 d 必须是正整数")
            args[-1] = int(d)
        return OPS[name](*args)
    raise ValueError(f"不支持的表达式结构：{type(node).__name__}")

def eval_formula(expr, wide):
    """把一条表达式字符串算成因子宽表；不合法时抛 ValueError 并说明原因。"""
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as e:
        raise ValueError(f"表达式语法错误：{e.msg}") from e
    try:
        out = _eval(tree, wide)
    except TypeError as e:
        raise ValueError(f"公式结构错误：{e}") from e
    if not isinstance(out, pd.DataFrame):
        raise ValueError("公式结果必须是随股票与日期变化的数值，不能是常数")
    return out

# ============================================================
# 程序检查：白名单
# ============================================================
def check_whitelist(expr, allow_static_sector=None):
    """Check operators and fields; static sector operators require explicit opt-in."""
    if allow_static_sector is None:
        allow_static_sector = ALLOW_STATIC_SECTOR
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as e:
        return False, [f"语法错误：{e.msg}"]
    bad = []
    func_ids = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name):
                bad.append("非简单调用")
            elif node.func.id not in OPS:
                bad.append(f"算子 {node.func.id}")
        elif isinstance(node, ast.Name) and id(node) not in func_ids:
            if node.id not in FIELDS:
                bad.append(f"字段 {node.id}")
    if not allow_static_sector:
        sector_calls = {
            n.func.id for n in ast.walk(tree)
            if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Name)
            and n.func.id in {"rank_sector", "sector_mean"}
        }
        if sector_calls:
            bad.extend(
                f"算子 {name} 依赖当前静态行业分类，未确认历史 point-in-time 前禁止使用"
                for name in sorted(sector_calls)
            )
    return (len(bad) == 0), bad

# ============================================================
# 自检：直接运行本文件时执行（重复运行、截断、白名单）
# ============================================================
if __name__ == "__main__":
    wide = load_wide()
    print(
        "宽表 close 形状:", wide["close"].shape,
        "| 日期", wide["close"].index.min().date(),
        "→", wide["close"].index.max().date(),
    )
    expr = "-(close / delay(close, 5) - 1)"  # 手写示例：5 日反转
    fac = eval_formula(expr, wide)
    fac2 = eval_formula(expr, wide)
    print("重复运行一致:", fac.equals(fac2))
    cut = {f: w[w.index <= "2010-12-31"] for f, w in wide.items()}
    fac_cut = eval_formula(expr, cut)
    print("截断检验（无未来数据）:", fac_cut.equals(fac[fac.index <= "2010-12-31"]))
    print("白名单通过:", check_whitelist(expr)[0])
    print("白名单拒绝:", check_whitelist("foo(close) + bogus")[0] is False)
