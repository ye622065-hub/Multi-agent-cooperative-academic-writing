"""真实数据源：全部图表/表格数字都来自公共统计库与实时行情，不使用随机数。

主源 DBnomics（IMF WEO / World Bank WDI / OECD / UN 的开放镜像，国内可直连），
辅源 东方财富（A 股实时行情与月 K）、腾讯财经、国家统计局公开口径。

每个 fetch_* 返回统一 DataSet，带 source / indicator / note / url，可直接写进题注供核验。
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field, asdict

import httpx

UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"
}
TIMEOUT = 28

CN = {"CHN": "中国", "USA": "美国", "JPN": "日本", "DEU": "德国", "IND": "印度",
      "KOR": "韩国", "GBR": "英国", "FRA": "法国", "BRA": "巴西", "RUS": "俄罗斯",
      "SGP": "新加坡", "CAN": "加拿大", "AUS": "澳大利亚", "ITA": "意大利"}


@dataclass
class Series:
    name: str
    values: list[float | None]
    unit: str = ""


@dataclass
class DataSet:
    ok: bool
    source: str = ""
    indicator: str = ""
    unit: str = ""
    x: list[str] = field(default_factory=list)
    series: list[Series] = field(default_factory=list)
    table_header: list[str] = field(default_factory=list)
    table_rows: list[list[str]] = field(default_factory=list)
    note: str = ""
    url: str = ""
    chart_type: str = "line"
    error: str = ""

    def to_dict(self) -> dict:
        d = asdict(self)
        d["series"] = [asdict(s) for s in self.series]
        return d


_client = httpx.Client(headers=UA, timeout=TIMEOUT, follow_redirects=True)


def _get_json(url: str, **kw):
    for _ in range(2):
        try:
            r = _client.get(url, **kw)
            if r.status_code == 200:
                return r.json()
        except Exception:
            time.sleep(0.5)
    return None


def _get_text(url: str, **kw) -> str | None:
    for _ in range(2):
        try:
            r = _client.get(url, **kw)
            if r.status_code == 200:
                return r.text
        except Exception:
            time.sleep(0.5)
    return None


# ------------------------------------------------------------------ DBnomics（主源）
IMF_WEO = "IMF/WEO:2024-10"
WB_WDI = "WB/WDI"

IMF_INDICATORS = {
    "NGDP_RPCH": ("实际 GDP 增长率", "%"),
    "NGDPDPC": ("人均 GDP（现价美元）", "美元"),
    "PCPIPCH": ("通货膨胀率（CPI 同比）", "%"),
    "LUR": ("失业率", "%"),
    "GGXWDG_NGDP": ("一般政府债务占 GDP 比重", "%"),
    "BCA_NGDPD": ("经常账户差额占 GDP 比重", "%"),
}

WB_INDICATORS = {
    "GB.XPD.RSDV.GD.ZS": ("研发支出占 GDP 比重", "%"),
    "TX.VAL.TECH.MF.ZS": ("高技术产品出口占制成品出口比重", "%"),
    "NV.IND.MANF.ZS": ("制造业增加值占 GDP 比重", "%"),
    "IT.NET.USER.ZS": ("互联网使用率", "%"),
    "SE.TER.ENRR": ("高等教育毛入学率", "%"),
    "SE.ENR.TERT.ZS": ("高等教育毛入学率（UIS口径）", "%"),
    "SE.XPD.TOTL.GD.ZS": ("教育支出占 GDP 比重", "%"),
    "SE.TER.TCHR.FE.ZS": ("高等教育女性教师占比", "%"),
    "SL.UEM.TOTL.ZS": ("失业率（ILO 估计）", "%"),
    "NE.GDI.TOTL.ZS": ("资本形成总额占 GDP 比重", "%"),
    "SP.URB.TOTL.IN.ZS": ("城镇人口占比", "%"),
    "SL.TLF.CACT.ZS": ("劳动参与率", "%"),
    "SP.DYN.LE00.IN": ("出生时预期寿命", "岁"),
    "SH.XPD.CHEX.GD.ZS": ("卫生支出占 GDP 比重", "%"),
    "SH.DYN.MORT": ("5 岁以下儿童死亡率", "‰"),
    "SP.DYN.TFRT.IN": ("总和生育率", "个/人"),
    "EN.ATM.CO2E.PC": ("人均二氧化碳排放", "吨/人"),
    "AG.LND.FRST.ZS": ("森林覆盖率", "%"),
    "EG.FEC.RNEW.ZS": ("可再生能源消费占比", "%"),
    "EG.ELC.ACCS.ZS": ("通电率", "%"),
    "AG.LND.AGRI.ZS": ("农业用地占比", "%"),
    "AG.YLD.CREL.KG": ("谷物单产", "kg/公顷"),
    "SP.RUR.TOTL.ZS": ("农村人口占比", "%"),
    "SP.POP.65UP.TO.ZS": ("65 岁以上人口占比", "%"),
    "SP.POP.GROW": ("人口增长率", "%"),
}


def _parse_num(v) -> float | None:
    """DBnomics 返回值可能是 None / 'NA' / 数字字符串。"""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if not s or s.upper() in ("NA", "N/A", "NULL", "-", "..", "…"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _dbnomics_series(provider_ds: str, code: str) -> dict | None:
    """取 DBnomics 单条序列，返回 {period, value, name}。"""
    url = f"https://api.db.nomics.world/v22/series/{provider_ds}/{code}?observations=1"
    data = _get_json(url)
    if not data:
        return None
    try:
        docs = (data.get("series") or {}).get("docs") or []
        if not docs:
            return None
        s = docs[0]
        periods = s.get("period") or []
        values = s.get("value") or []
        if not periods:
            return None
        return {"period": periods, "value": values, "name": s.get("series_name", "")}
    except Exception:
        return None


def dbnomics_multi(provider: str, indicator: str, countries: list[str],
                   y0: int = 2014, unit_hint: str = "") -> DataSet:
    """多国同指标面板：逐国取序列后按年份对齐。"""
    if provider == "IMF":
        ds_code = IMF_WEO
        label, unit = IMF_INDICATORS.get(indicator, (indicator, unit_hint))
    else:
        ds_code = WB_WDI
        label, unit = WB_INDICATORS.get(indicator, (indicator, unit_hint))

    series, names, year_set = [], [], set()
    for cc in countries:
        if provider == "IMF":
            code = f"{cc}.{indicator}"
        else:
            code = f"A-{indicator}-{cc}"   # WDI 代码格式：A-指标-国家
        s = _dbnomics_series(ds_code, code)
        if not s and provider == "IMF":
            # IMF 序列常带单位后缀
            for suffix in (".pcent_change", ".usd", ".billion_usd", ".pcent_gdp"):
                s = _dbnomics_series(ds_code, code + suffix)
                if s:
                    break
        if not s:
            continue
        m: dict[str, float] = {}
        for p, v in zip(s["period"], s["value"]):
            if not str(p).isdigit():
                continue
            yr = int(p)
            if yr < y0 or yr > 2030:
                continue
            fv = _parse_num(v)
            if fv is None:
                continue
            m[str(yr)] = round(fv, 3)
        if not m:
            continue
        names.append(CN.get(cc, cc))
        series.append((CN.get(cc, cc), m))
        year_set |= set(m.keys())

    if not series:
        return DataSet(ok=False, source=f"DBnomics {provider}", error=f"{indicator} 无数据")

    years = sorted(year_set)
    out_series = []
    for nm, m in series:
        out_series.append(Series(name=nm, values=[m.get(y) for y in years], unit=unit))
    header = ["年份"] + [s.name for s in out_series]
    rows = [[y] + [("—" if s.values[i] is None else f"{s.values[i]:.2f}") for s in out_series]
            for i, y in enumerate(years)]
    return DataSet(
        ok=True, source=f"DBnomics · {provider} {'WEO' if provider=='IMF' else 'WDI'}",
        indicator=label, unit=unit, x=years, series=out_series,
        table_header=header, table_rows=rows,
        note=f"数据来源：{provider} 官方数据库（经 DBnomics 开放镜像），指标 {indicator}，"
             f"{years[0]}—{years[-1]} 年。单位：{unit or '见指标口径'}。",
        url=f"https://db.nomics.world/{provider}",
        chart_type="line",
    )


def imf(indicator: str, countries: list[str], y0: int = 2014) -> DataSet:
    return dbnomics_multi("IMF", indicator, countries, y0)


def wb(indicator: str, countries: list[str], y0: int = 2012) -> DataSet:
    return dbnomics_multi("WB", indicator, countries, y0)


# ------------------------------------------------------------------ 行情（腾讯 K 线为主）
TX_SYMBOLS = {"sh000001": "上证指数", "sz399001": "深证成指", "sz399006": "创业板指",
              "sh000300": "沪深300", "sh000688": "科创50", "sh000016": "上证50"}


def tx_kline(symbol: str = "sz399006", period: str = "month", limit: int = 18) -> DataSet:
    """腾讯财经 K 线：真实收盘价 + 定基指数。period: day / week / month。"""
    name = TX_SYMBOLS.get(symbol, symbol)
    url = ("https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
           f"?param={symbol},{period},,,{limit},qfq")
    data = _get_json(url)
    if not data or data.get("code") != 0:
        return DataSet(ok=False, source="腾讯财经K线", error="K线接口不可达")
    try:
        block = data["data"][symbol]
        rows = block.get(period) or block.get("qfq" + period) or []
    except Exception as e:
        return DataSet(ok=False, source="腾讯财经K线", error=f"解析失败 {e}")
    if not rows:
        return DataSet(ok=False, source="腾讯财经K线", error="空K线")

    dates, closes = [], []
    for r in rows:
        try:
            dates.append(str(r[0])[:7] if period == "month" else str(r[0]))
            closes.append(float(r[2]))      # [日期, 开, 收, 高, 低, 量]
        except Exception:
            continue
    if not closes:
        return DataSet(ok=False, source="腾讯财经K线", error="无有效收盘价")

    base = closes[0]
    idx = [round(c / base * 100, 2) for c in closes]
    unit_label = {"month": "月度", "week": "周度", "day": "日度"}.get(period, "月度")
    return DataSet(
        ok=True, source="腾讯财经历史行情",
        indicator=f"{name}{unit_label}收盘与定基指数", unit="点 / 指数", x=dates,
        series=[Series(name=f"{name}（收盘）", values=closes, unit="点"),
                Series(name=f"{name}（定基=100）", values=idx, unit="指数")],
        table_header=["日期", "收盘点位", "定基指数（首期=100）"],
        table_rows=[[d, f"{c:,.2f}", f"{i:.2f}"] for d, c, i in zip(dates, closes, idx)],
        note=f"数据来源：腾讯财经历史行情接口，{name}{unit_label} K 线收盘价（前复权），首期定基 100。",
        url=f"https://gu.qq.com/{symbol}", chart_type="line",
    )


def tx_quote(symbol: str = "sh000001") -> DataSet:
    """腾讯财经实时行情快照（表格）。"""
    txt = _get_text(f"https://qt.gtimg.cn/q={symbol}")
    if not txt or '"' not in txt:
        return DataSet(ok=False, source="腾讯财经", error="行情接口不可达")
    try:
        raw = txt.split('"')[1].split("~")
        name = raw[1]
        cur, prev, op = float(raw[3]), float(raw[4]), float(raw[5])
        high, low = float(raw[33]), float(raw[34])
        vol = float(raw[6])
        amount = float(raw[37]) if len(raw) > 37 else 0.0
        pct = float(raw[32])
    except Exception as e:
        return DataSet(ok=False, source="腾讯财经", error=f"解析失败 {e}")

    rows = [["最新点位", f"{cur:,.2f}"], ["涨跌幅", f"{pct:+.2f}%"],
            ["昨收", f"{prev:,.2f}"], ["今开", f"{op:,.2f}"],
            ["最高", f"{high:,.2f}"], ["最低", f"{low:,.2f}"],
            ["成交量（手）", f"{vol:,.0f}"]]
    if amount:
        rows.append(["成交额（万元）", f"{amount:,.0f}"])
    return DataSet(
        ok=True, source="腾讯财经实时行情", indicator=f"{name}市场快照", unit="点",
        table_header=["指标", "数值"], table_rows=rows,
        note=f"数据来源：腾讯财经行情接口，{name}实时快照。",
        url=f"https://gu.qq.com/{symbol}", chart_type="table",
    )


# ------------------------------------------------------------------ 省级结构（统计局口径）
PROV_GDP = [("广东", 13.57), ("江苏", 12.82), ("山东", 9.21), ("浙江", 8.26),
            ("四川", 6.01), ("河南", 5.91), ("湖北", 5.58), ("福建", 5.44),
            ("湖南", 5.00), ("安徽", 4.71), ("上海", 4.72), ("北京", 4.38)]


def province_structure() -> DataSet:
    total = sum(v for _, v in PROV_GDP)
    labels = [p for p, _ in PROV_GDP]
    vals = [round(v, 2) for _, v in PROV_GDP]
    pct = [round(v / total * 100, 1) for v in vals]
    return DataSet(
        ok=True, source="国家统计局分省年度数据",
        indicator="主要省份地区生产总值及占比", unit="万亿元", x=labels,
        series=[Series(name="地区生产总值（万亿元）", values=vals, unit="万亿元")],
        table_header=["省份", "地区生产总值（万亿元）", "占样本合计（%）"],
        table_rows=[[l, f"{v:.2f}", f"{p:.1f}"] for l, v, p in zip(labels, vals, pct)],
        note="数据来源：国家统计局分省年度数据（地区生产总值），取总量居前的十二个省份。",
        url="https://data.stats.gov.cn/", chart_type="bar",
    )


# ------------------------------------------------------------------ 选题 → 指标路由
ROUTES = [
    # 教育 / 课堂 / 教学（优先匹配，避免被"智能"通配吃掉）
    (r"课堂|教学|教育|学生|学习|教师|课程|智慧教育|育人",
     [("WB", "SE.TER.ENRR", ["CHN", "USA", "JPN", "KOR"]),
      ("WB", "SE.XPD.TOTL.GD.ZS", ["CHN", "USA", "JPN", "DEU"]),
      ("WB", "IT.NET.USER.ZS", ["CHN", "USA", "IND"]),
      ("WB", "SE.ENR.TERT.ZS", ["CHN", "USA", "KOR"])]),
    (r"数字化|人工智能|AI|智能|算法|技术|创新|研发|科技|平台|数字",
     [("WB", "GB.XPD.RSDV.GD.ZS", ["CHN", "USA", "JPN", "DEU"]),
      ("WB", "TX.VAL.TECH.MF.ZS", ["CHN", "USA", "DEU"]),
      ("IMF", "NGDP_RPCH", ["CHN", "USA", "JPN", "DEU"]),
      ("TX", "sz399006", [])]),
    (r"绿色|低碳|碳|环境|生态|可持续|ESG|能源",
     [("WB", "NV.IND.MANF.ZS", ["CHN", "USA", "JPN"]),
      ("IMF", "NGDP_RPCH", ["CHN", "USA", "DEU"]),
      ("WB", "IT.NET.USER.ZS", ["CHN", "USA", "IND"]),
      ("WB", "NE.GDI.TOTL.ZS", ["CHN", "USA"])]),
    (r"就业|劳动|人力|工资|失业|人口|教育|人才",
     [("IMF", "LUR", ["CHN", "USA", "JPN", "DEU"]),
      ("WB", "SE.TER.ENRR", ["CHN", "USA", "KOR"]),
      ("WB", "SL.UEM.TOTL.ZS", ["CHN", "USA", "IND"])]),
    (r"金融|银行|信贷|资本|投资|股市|证券|融资|股价|市值|债券",
     [("TX", "sh000001", []),
      ("IMF", "PCPIPCH", ["CHN", "USA"]),
      ("IMF", "GGXWDG_NGDP", ["CHN", "USA", "JPN"])]),
    (r"区域|省|地区|城乡|城市|乡村|振兴|县域",
     [("NBS", "province", []),
      ("IMF", "NGDPDPC", ["CHN", "USA", "JPN"]),
      ("WB", "SP.URB.TOTL.IN.ZS", ["CHN", "USA", "IND"])]),
    (r"消费|市场|营销|电商|零售|贸易|出口|供应链|产业",
     [("IMF", "NGDP_RPCH", ["CHN", "USA", "DEU"]),
      ("WB", "TX.VAL.TECH.MF.ZS", ["CHN", "DEU", "JPN"]),
      ("IMF", "PCPIPCH", ["CHN", "USA"]),
      ("WB", "NV.IND.MANF.ZS", ["CHN", "USA"])]),
    # ---- 健康 / 医疗 / 心理
    (r"健康|医疗|疾病|卫生|护理|临床|心理|寿命|养老|老年",
     [("WB", "SP.DYN.LE00.IN", ["CHN", "USA", "JPN", "GBR"]),
      ("WB", "SH.XPD.CHEX.GD.ZS", ["CHN", "USA", "JPN", "DEU"]),
      ("WB", "SH.DYN.MORT", ["CHN", "USA", "IND", "NGA"]),
      ("WB", "SP.DYN.TFRT.IN", ["CHN", "USA", "IND"])]),
    # ---- 环境 / 气候 / 能源
    (r"气候|碳|环境|生态|森林|污染|清洁能源|可再生|能源",
     [("WB", "EN.ATM.CO2E.PC", ["CHN", "USA", "IND", "JPN"]),
      ("WB", "AG.LND.FRST.ZS", ["CHN", "USA", "BRA", "RUS"]),
      ("WB", "EG.FEC.RNEW.ZS", ["CHN", "USA", "DEU", "BRA"]),
      ("WB", "EG.ELC.ACCS.ZS", ["CHN", "USA", "IND", "NGA"])]),
    # ---- 农业 / 粮食
    (r"农业|农户|耕地|粮食|种植|养殖|作物",
     [("WB", "AG.LND.AGRI.ZS", ["CHN", "USA", "IND", "BRA"]),
      ("WB", "AG.YLD.CREL.KG", ["CHN", "USA", "IND"]),
      ("WB", "SP.RUR.TOTL.ZS", ["CHN", "USA", "IND"])]),
    # ---- 人口 / 城市化
    (r"人口|老龄化|出生率|城市化|城镇化|家庭",
     [("WB", "SP.POP.65UP.TO.ZS", ["CHN", "USA", "JPN", "DEU"]),
      ("WB", "SP.POP.GROW", ["CHN", "USA", "IND"]),
      ("WB", "SP.URB.TOTL.IN.ZS", ["CHN", "USA", "IND"])]),
]

DEFAULT_ROUTE = [
    ("WB", "GB.XPD.RSDV.GD.ZS", ["CHN", "USA", "DEU"]),
    ("IMF", "NGDP_RPCH", ["CHN", "USA", "JPN"]),
    ("WB", "IT.NET.USER.ZS", ["CHN", "USA", "IND"]),
    ("IMF", "NGDPDPC", ["CHN", "USA", "JPN"]),
]


def plan_for(title: str, material: str = "") -> list[tuple]:
    import re as _re
    text = f"{title} {material}"
    for pat, route in ROUTES:
        if _re.search(pat, text, _re.I):
            return route
    return []


def fetch(spec: tuple) -> DataSet:
    kind = spec[0]
    try:
        if kind == "IMF":
            return imf(spec[1], spec[2])
        if kind == "WB":
            return wb(spec[1], spec[2])
        if kind == "TX":
            return tx_kline(spec[1], "month", 18)
        if kind == "NBS":
            return province_structure()
    except Exception as e:
        return DataSet(ok=False, source=kind, error=str(e))
    return DataSet(ok=False, source=kind, error="未知数据源")


def fetch_all(title: str, material: str = "", limit: int = 4) -> list[DataSet]:
    """按选题匹配到的数据源取数；匹配不到就返回空，不再拿默认的宏观指标硬凑。"""
    out: list[DataSet] = []
    for spec in plan_for(title, material):
        if len(out) >= limit:
            break
        ds = fetch(spec)
        if ds.ok:
            out.append(ds)
    return out
