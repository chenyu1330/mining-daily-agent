"""矿种识别与基准数据 —— 供价格 server 与 mock 数据共用。"""
from __future__ import annotations

# 规范矿种 -> 基准价（USD/吨，铁矿石为 USD/干吨）。用于价格仿真与合理性校验。
BASE_PRICES: dict[str, float] = {
    "copper": 9500.0,
    "zinc": 2800.0,
    "nickel": 16500.0,
    "lithium": 13500.0,  # 碳酸锂
    "iron_ore": 105.0,
    "gold": 2350.0,  # USD/oz
}

# 单位
PRICE_UNITS: dict[str, str] = {
    "copper": "t",
    "zinc": "t",
    "nickel": "t",
    "lithium": "t",
    "iron_ore": "dmt",
    "gold": "oz",
}

# 关键词 -> 规范矿种（中英混合，便于从自然语言 topic 推断）
_ALIASES: dict[str, str] = {
    "copper": "copper", "铜": "copper",
    "zinc": "zinc", "锌": "zinc",
    "nickel": "nickel", "镍": "nickel",
    "lithium": "lithium", "锂": "lithium", "pilbara": "lithium", "spodumene": "lithium",
    "iron": "iron_ore", "iron_ore": "iron_ore", "铁矿": "iron_ore", "铁矿石": "iron_ore",
    "gold": "gold", "金": "gold", "newmont": "gold", "barrick": "gold",
}


def normalize_commodity(text: str) -> str:
    """从任意文本（矿种名 / 项目名 / 自然语言）推断规范矿种，默认 lithium。"""
    lowered = text.lower()
    for alias, canon in _ALIASES.items():
        if alias in lowered:
            return canon
    return "lithium"


def is_known_commodity(name: str) -> bool:
    return name in BASE_PRICES
