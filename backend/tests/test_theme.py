"""Срез 036 (T-36002): проверки дизайн-системы по исходникам.

Тесты читают CSS и шаблоны как текст и не требуют базы. Пока идёт шаг 1
среза, большинство из них падает — это и есть RED.
"""
import re
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
STATIC = BACKEND / "static"
TEMPLATES = BACKEND / "templates"
THEME = STATIC / "theme" / "portal.css"
ASSETS = TEMPLATES / "_assets.html"

COLOR = re.compile(r"#[0-9a-fA-F]{3,8}\b|\brgba?\([^)]*\)|\bhsla?\([^)]*\)")
PRINT_BLOCK = re.compile(r"@media[^{]*print[^{]*\{", re.IGNORECASE)

TYPE_SCALE = {0.75, 0.8125, 0.875, 1.0, 1.25, 1.5}

TOKENS = {
    "--portal-canvas": "#f3f6fb",
    "--portal-card": "#ffffff",
    "--portal-sunken": "#e8eef9",
    "--portal-border": "#d7deeb",
    "--portal-line-strong": "#7c8aa3",
    "--portal-text": "#17233b",
    "--portal-ink-2": "#47536b",
    "--portal-muted": "#5b6a85",
    "--portal-navy-900": "#0f1f3d",
    "--portal-navy-800": "#14284d",
    "--portal-primary": "#1f4f99",
    "--portal-primary-hover": "#173f7c",
    "--portal-primary-active": "#123369",
    "--portal-primary-subtle": "#e8eefb",
    "--portal-accent": "#8fb4ff",
    "--portal-ok": "#146c43",
    "--portal-ok-bg": "#d8f0e3",
    "--portal-ok-line": "#a8d5bd",
    "--portal-warn": "#7a5200",
    "--portal-warn-bg": "#fff3cd",
    "--portal-warn-line": "#f5d98b",
    "--portal-danger": "#b02a37",
    "--portal-danger-bg": "#fbe3e5",
    "--portal-danger-line": "#f2b6bc",
    "--portal-info": "#0b5d78",
    "--portal-info-bg": "#d6f0f7",
    "--portal-info-line": "#a6dbe8",
}

PAIRS = [
    ("--portal-text", "--portal-canvas"),
    ("--portal-ink-2", "--portal-card"),
    ("--portal-muted", "--portal-canvas"),
    ("--portal-ok", "--portal-ok-bg"),
    ("--portal-ok", "--portal-card"),
    ("--portal-warn", "--portal-warn-bg"),
    ("--portal-warn", "--portal-card"),
    ("--portal-danger", "--portal-danger-bg"),
    ("--portal-danger", "--portal-card"),
    ("--portal-info", "--portal-info-bg"),
    ("--portal-info", "--portal-card"),
    ("--portal-primary", "--portal-card"),
    ("--portal-navy-900", "--portal-accent"),
    ("--portal-accent", "--portal-navy-800"),
]


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def theme() -> str:
    return read(THEME)


def app_css_files() -> list[Path]:
    return [
        p for p in sorted(STATIC.rglob("*.css"))
        if "vendor" not in p.parts
    ]


def strip_print(css: str) -> str:
    """Удаляет блоки @media print (счётчик фигурных скобок)."""
    out, i = [], 0
    while True:
        match = PRINT_BLOCK.search(css, i)
        if match is None:
            out.append(css[i:])
            return "".join(out)
        out.append(css[i:match.start()])
        depth, j = 1, match.end()
        while j < len(css) and depth:
            if css[j] == "{":
                depth += 1
            elif css[j] == "}":
                depth -= 1
            j += 1
        i = j


def root_values(css: str) -> dict[str, str]:
    block = css.split(":root {", 1)[1].split("}", 1)[0]
    values = {}
    for name, value in re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", block):
        values[name.strip()] = value.strip()
    return values


def var_value(token: str, values: dict[str, str]) -> str:
    value = values[token].strip()
    if value.startswith("var("):
        ref = re.match(r"var\((--[\w-]+)\)", value)
        if ref:
            return var_value(ref.group(1), values)
    return value.lower()


def rgb(value: str) -> tuple[int, int, int]:
    value = value.strip().lstrip("#")
    if len(value) == 3:
        value = "".join(c * 2 for c in value)
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def luminance(value: str) -> float:
    def channel(c: int) -> float:
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(c) for c in rgb(value))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_tokens_are_declared():
    """FR-1213: все цветовые токены, три пары на состояние и шкалы объявлены."""
    values = root_values(theme())
    missing = {name: value for name, value in TOKENS.items() if values.get(name, "").lower() != value}
    assert not missing, f"нет или неверны токены: {missing}"
    for state in ("ok", "warn", "danger", "info"):
        for suffix in ("", "-bg", "-line"):
            assert f"--portal-{state}{suffix}" in values
    for name in ("--portal-text-xs", "--portal-text-sm", "--portal-text-md", "--portal-text-base",
                 "--portal-text-lg", "--portal-text-xl"):
        assert name in values, name


def test_text_pairs_meet_aa():
    """NFR-875, FR-1218: текстовые пары не ниже 4.5:1."""
    values = root_values(theme())
    bad = []
    for fg, bg in PAIRS:
        ratio = contrast(var_value(fg, values), var_value(bg, values))
        if ratio < 4.5:
            bad.append((fg, bg, round(ratio, 2)))
    assert not bad, f"ниже AA: {bad}"


def test_menu_badge_contrast():
    """FR-1216: счётчик меню читается на тёмной панели."""
    values = root_values(theme())
    accent = var_value("--portal-accent", values)
    navy = var_value("--portal-navy-800", values)
    ink = var_value("--portal-navy-900", values)
    assert contrast(accent, navy) >= 4.5, "подложка счётчика сливается с меню"
    assert contrast(ink, accent) >= 4.5, "текст счётчика не читается"


def test_bootstrap_variables_remapped():
    """FR-1214: компонентные переменные Bootstrap получают значения токенов."""
    values = root_values(theme())
    expected = {
        "--bs-card-bg": "--portal-card",
        "--bs-border-color-translucent": "--portal-border",
        "--bs-secondary-color": "--portal-muted",
        "--bs-secondary-bg": "--portal-sunken",
        "--bs-tertiary-bg": "--portal-sunken",
        "--bs-primary-bg-subtle": "--portal-primary-subtle",
        "--bs-success-bg-subtle": "--portal-ok-bg",
        "--bs-danger-bg-subtle": "--portal-danger-bg",
        "--bs-warning-bg-subtle": "--portal-warn-bg",
        "--bs-info-bg-subtle": "--portal-info-bg",
    }
    for variable, token in expected.items():
        assert values.get(variable) == f"var({token})", f"{variable} → ожидался var({token})"
    for solid in ("--bs-success", "--bs-danger", "--bs-warning", "--bs-info"):
        assert solid not in values, f"{solid} менять нельзя"
    css = theme()
    assert re.search(r"\.btn-primary\s*\{[^}]*--bs-btn-focus-shadow-rgb:\s*31,\s*79,\s*153", css)


def test_bootstrap_secondary_button_uses_tokens():
    """FR-1214: вариант, который Bootstrap задаёт литералом, перекрашен правилом."""
    css = strip_print(theme())
    block = re.search(r"\.btn-outline-secondary\s*\{([^}]*)\}", css)
    assert block, "нет правила .btn-outline-secondary"
    body = block.group(1)
    assert "--bs-btn-color: var(--portal-ink-2)" in body
    assert "--bs-btn-border-color: var(--portal-border)" in body
    assert "--bs-btn-disabled-color:" in body
    assert "--bs-btn-disabled-border-color:" in body


def test_no_literal_colors_outside_theme():
    """FR-1213, NFR-878: вне theme/ и vendor/ литеральных цветов нет."""
    allowed = {"transparent", "currentcolor", "inherit", "none"}
    bad = []
    for path in app_css_files():
        if path == THEME:
            continue
        css = strip_print(read(path))
        for match in COLOR.finditer(css):
            if match.group(0).lower() not in allowed:
                line = css.count("\n", 0, match.start()) + 1
                bad.append(f"{path.relative_to(BACKEND)}:{line} {match.group(0)}")
    assert not bad, "литеральные цвета вне темы: " + "; ".join(bad[:10])


def test_no_bootstrap_blue():
    """FR-1215: чужого синего Bootstrap нет."""
    bad = [str(p.relative_to(BACKEND)) for p in app_css_files() if "#0d6efd" in read(p).lower()]
    assert not bad, f"#0d6efd остался: {bad}"


def test_menu_active_uses_accent_bar():
    """FR-1215: активный пункт — полупрозрачная подложка и полоска accent."""
    css = theme()
    block = re.search(r"\.menu-item\.active\s*\{([^}]*)\}", css)
    assert block, "нет правила .menu-item.active"
    body = re.sub(r"\s+", " ", block.group(1))
    assert "rgba(255, 255, 255, 0.1)" in body or "rgba(255,255,255,.1)" in body
    assert "inset 3px 0 0 var(--portal-accent)" in body
    assert "var(--portal-navy-600)" not in body


def test_no_inline_style_attributes():
    """FR-1222: CSP запрещает атрибут style."""
    bad = []
    for path in sorted(TEMPLATES.rglob("*.html")):
        text = read(path)
        text = re.sub(r"\{#.*?#\}", "", text, flags=re.S)
        for match in re.finditer(r"\sstyle\s*=", text):
            line = text.count("\n", 0, match.start()) + 1
            bad.append(f"{path.relative_to(BACKEND)}:{line}")
    assert not bad, f"атрибут style= под CSP: {bad}"


def test_stylesheet_linked_once():
    """FR-1222: один файл стилей не подключается дважды."""
    text = read(ASSETS)
    links = re.findall(r"static '([^']+\.css)'", text)
    duplicates = {name for name in links if links.count(name) > 1}
    assert not duplicates, f"повторное подключение: {sorted(duplicates)}"


def test_no_path_prefix_stylesheets():
    """FR-1222: стили не выбираются по префиксу адреса."""
    text = read(ASSETS)
    bad = []
    for line in text.splitlines():
        if "<link" in line and "request.path" in line:
            bad.append(line.strip()[:120])
    assert not bad, f"стили по request.path: {bad}"


def test_no_duplicate_component_selectors():
    """FR-1221: у общих компонентов одно определение."""
    css = theme()
    duplicates = []
    for selector in (r"\.empty-state", r"\.person-photo", r"\.top-link", r"\.grid-table thead th"):
        starts = re.findall(rf"^{selector}\s*\{{", css, flags=re.M)
        if len(starts) > 1:
            duplicates.append((selector, len(starts)))
    assert not duplicates, f"повторные определения: {duplicates}"


def test_type_and_space_scales():
    """FR-1219, FR-1220: размеры шрифта — только из шкалы."""
    bad = []
    for path in app_css_files():
        css = strip_print(read(path))
        for match in re.finditer(r"font-size:\s*([0-9.]+)rem", css):
            size = float(match.group(1))
            if size not in TYPE_SCALE:
                line = css.count("\n", 0, match.start()) + 1
                bad.append(f"{path.relative_to(BACKEND)}:{line} {match.group(1)}rem")
    assert not bad, "размеры вне шкалы: " + "; ".join(bad[:10])


def test_shadow_budget():
    """NFR-880: без фильтров и фоновых картинок; тень не больше двух слоёв и 48 px размытия."""
    for path in app_css_files():
        css = read(path)
        for prop in ("filter:", "backdrop-filter:", "background-image:"):
            assert prop not in css, f"{path.relative_to(BACKEND)}: {prop}"
        for shadow in re.findall(r"box-shadow:\s*([^;]+);", css):
            assert shadow.count("rgba") + shadow.count("rgb") <= 2, f"слоёв тени больше двух: {shadow}"
            for blur in re.findall(r"([0-9.]+)(rem|px)", shadow):
                size = float(blur[0]) * (16 if blur[1] == "rem" else 1)
                assert size <= 48 or "inset" in shadow, f"размытие больше 48 px: {shadow}"