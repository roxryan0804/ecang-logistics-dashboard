"""永久剔除的 SKU：同步时不写入，并从库中清除。"""

from __future__ import annotations

# 精确匹配
EXCLUDED_EXACT: frozenset[str] = frozenset(
    {
        "HYZ-3003-45-MBS",
        "MBS-JDT-3002",
        "SZ-CWG-2077-01",
        "SZ-CWG-2077-02",
        "SZ-CWG-2077-03",
        "SZ-CWG-2077-04",
        "YQN-1536-SZ-SG-S01-4/4",
        "YQN-1568-SZ-SF-0006-01-2/2",
        "YQN-4084-SZ-SF-0005-1/1",
        "YQN-6061-SZ-SF-0006-02-1/2",
        "YQN-7847-SZ-SF-0006-02-2/2",
        "YQN-8643-SZ-SF-0006-01-1/2",
    }
)

# 前缀匹配（含该前缀的全部分件 SKU）
EXCLUDED_PREFIXES: tuple[str, ...] = (
    "MBS-HYZ-3001-",
    "MBS-HYZ-3002-",
    "MBS-HYZ-3003-",
    "MBS-JDT-3001-01-",
    "MBS-JDT-3001-02-",
)


# 子串匹配（SKU 任意位置包含即剔除）
EXCLUDED_CONTAINS: tuple[str, ...] = (
    "SJZJ",
)


def is_sku_excluded(sku: str | None) -> bool:
    if not sku:
        return False
    s = sku.strip()
    if s in EXCLUDED_EXACT:
        return True
    upper = s.upper()
    if any(token in upper for token in EXCLUDED_CONTAINS):
        return True
    return any(s.startswith(p) for p in EXCLUDED_PREFIXES)
