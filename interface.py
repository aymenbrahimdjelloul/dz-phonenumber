"""
Algerian Phone Number CLI

Usage:
    algerian_phone_cli 0555123456          -> print info for the number
    algerian_phone_cli 0555123456 --json   -> same, as JSON
    algerian_phone_cli 0555123456 --no-color
    algerian_phone_cli --version           -> print program version
    algerian_phone_cli                     -> interactive prompt (double-click friendly)

Colors are disabled automatically when output is piped, when NO_COLOR is set,
or with --no-color. Set FORCE_COLOR=1 to force them on.

Build a standalone exe:
    pip install pyinstaller
    pyinstaller --onefile --name algerian_phone algerian_phone_cli.py
"""

import argparse
import json
import os
import sys
from typing import List, Optional, Tuple
from __dz_phone_number import NumberType, PhoneNumber

# Define Globals
__AUTHOR__: str = "Aymen Brahim Djelloul"
__DESCRIPTION__: str = "Algerian Phone Number Parser"
__GITHUB__: str = "github.com/aymenbrahimdjelloul"
__version__: str = "0.2"
PROGRAM: str = "Algerian Phone Number Parser"
WIDTH: int = 52


# --------------------------------------------------------------------------- #
# Styling
# --------------------------------------------------------------------------- #

class Style:
    """Tiny ANSI helper; every method returns plain text when disabled."""

    CODES = {
        "reset": "0", "bold": "1", "dim": "2",
        "red": "91", "green": "92", "yellow": "93",
        "blue": "94", "magenta": "95", "cyan": "96", "gray": "90",
    }

    def __init__(self, enabled: bool):
        self.enabled = enabled

    def __call__(self, text: str, *styles: str) -> str:
        if not self.enabled or not styles:
            return text
        start = "".join(f"\033[{self.CODES[s]}m" for s in styles)
        return f"{start}{text}\033[0m"


def color_supported(disabled: bool) -> bool:
    if disabled or os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    if not sys.stdout.isatty():
        return False
    if os.name == "nt":
        os.system("")  # enables ANSI escape processing on Windows 10+
    return True


TYPE_COLORS = {
    NumberType.MOBILE: "cyan",
    NumberType.LANDLINE: "blue",
    NumberType.EMERGENCY: "red",
    NumberType.VOIP: "magenta",
    NumberType.VSAT: "magenta",
    NumberType.IOT: "magenta",
}


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #

def about(s: Style) -> str:
    rows = [
        ("Program", PROGRAM),
        ("Version", __version__),
        ("Author", __AUTHOR__),
        ("GitHub", __GITHUB__),
        ("Language", "Python"),
        ("Country", "Algeria (+213)"),
        ("Purpose", "Phone number parsing and identification"),
        ("Features", "Validation, metadata, carrier and location"),
        ("Supported", "Mobile, Landline, Emergency, VoIP, VSAT, IoT"),
    ]

    lines = [
        "",
        s(" ABOUT ", "bold", "cyan") + s("─" * (WIDTH - 9), "gray"),
    ]

    for key, value in rows:
        lines.append(
            f"   {s(key.ljust(12), 'gray')} {s(value, 'bold')}"
        )

    lines.append("")
    lines.append(
        s("   Algerian Phone Number Parser - Built with Python", "dim")
    )

    return "\n".join(lines)

def banner(s: Style) -> str:
    title = f"{PROGRAM}  v{__version__}"
    pad = WIDTH - 2 - len(title)
    left, right = pad // 2, pad - pad // 2
    return "\n".join([
        s("╭" + "─" * (WIDTH - 2) + "╮", "cyan"),
        s("│", "cyan") + " " * left + s(title, "bold") + " " * right + s("│", "cyan"),
        s("╰" + "─" * (WIDTH - 2) + "╯", "cyan"),
    ])


def section(s: Style, title: str, rows: List[Tuple[str, str]]) -> List[str]:
    """Render a titled block of aligned label/value rows."""
    rows = [(k, v) for k, v in rows if v not in (None, "")]
    if not rows:
        return []
    label_w = max(len(k) for k, _ in rows)
    out = ["", s(f" {title} ", "bold", "cyan") + s("─" * (WIDTH - len(title) - 2), "gray")]
    for key, value in rows:
        out.append(f"   {s(key.ljust(label_w), 'gray')}  {s(value, 'bold')}")
    return out


def render(phone: PhoneNumber, s: Style) -> str:
    lines: List[str] = []

    if not phone.is_valid:
        lines.append(f" {s(' ✘ INVALID ', 'bold', 'red')}  {s(str(phone.original_number), 'bold')}")
        lines += section(s, "ERROR", [
            ("Reason", phone.error_message or ""),
            ("Code", phone.error_code.value if phone.error_code else ""),
        ])
        lines.append("")
        lines.append(s("   Tip: try formats like 0555 12 34 56 or +213 555 12 34 56", "dim"))
        return "\n".join(lines)

    ntype = phone.number_type
    badge = s(" ✔ VALID ", "bold", "green")
    kind = s(f" {ntype.value.upper()} ", "bold", TYPE_COLORS.get(ntype, "yellow"))
    lines.append(f" {badge} {kind}")

    if ntype is NumberType.EMERGENCY:
        info = phone.carrier_info or {}
        lines += section(s, "EMERGENCY SERVICE", [
            ("Number", phone.national_number),
            ("Service", info.get("service", "")),
            ("Category", info.get("category", "").replace("_", " ").title()),
        ])
        return "\n".join(lines)

    f = phone.get_formatted_number
    lines += section(s, "NUMBER", [
        ("International", f("international")),
        ("National", f("national")),
        ("E.164", f("e164")),
        ("RFC 3966", f("rfc3966")),
    ])

    if phone.carrier:
        ci = phone.carrier_info or {}
        lines += section(s, "CARRIER", [
            ("Name", phone.carrier),
            ("Network", ci.get("type", "")),
            ("Founded", ci.get("founded", "")),
        ])

    if phone.locations:
        loc = phone.locations[0]
        lon, lat = loc.get_coordinates()
        names = " / ".join(g.name for g in phone.locations)
        lines += section(s, "LOCATION", [
            ("Region" if len(phone.locations) == 1 else "Regions", names),
            ("Area code", phone.area_code or ""),
            ("Wilaya code", " / ".join(g.wilaya_code for g in phone.locations)),
            ("Coordinates", f"{lat:.4f}, {lon:.4f}  (lat, lon)"),
            ("Altitude", f"{loc.altitude:g} m"),
            ("Timezone", loc.timezone),
        ])

    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Modes
# --------------------------------------------------------------------------- #

def show(number: str, s: Style, as_json: bool = False) -> bool:
    phone = PhoneNumber(number)
    if as_json:
        print(json.dumps(phone.get_all_info(), ensure_ascii=False, indent=2))
    else:
        print(render(phone, s))
    return phone.is_valid


def interactive(s: Style) -> int:
    print(banner(s))
    print(s("  Type a phone number and press Enter.  q = quit\n", "dim"))
    while True:
        try:
            raw = input(s("Number", "bold", "cyan") + s(" ❯ ", "cyan")).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if raw.lower() in {"q", "quit", "exit"}:
            break
        if not raw:
            continue
        print()
        show(raw, s)
        print("\n" + s("─" * WIDTH, "gray"))
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    # Avoid crashes on consoles that can't print some characters
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")

    parser = argparse.ArgumentParser(
        prog="algerian_phone",
        description="Parse and validate an Algerian phone number.",
    )
    parser.add_argument("number", nargs="*", help="phone number, e.g. 0555123456 or '+213 555 12 34 56'")
    parser.add_argument("--json", action="store_true", help="output JSON")
    parser.add_argument("--no-color", action="store_true", help="disable colored output")
    parser.add_argument("-v", "--version", action="version", version=f"{PROGRAM} v{__version__}")
    parser.add_argument("--about", action="store_true", help="show information about this program")

    args = parser.parse_args(argv)

    s = Style(color_supported(args.no_color or args.json))

    if args.about:
        s = Style(color_supported(args.no_color))
        print(banner(s))
        print(about(s))
        return 0

    if not args.number:
        return interactive(s)

    # Allow unquoted numbers with spaces: algerian_phone 0555 12 34 56
    number = " ".join(args.number)
    if not args.json:
        print(banner(s))
        print()
    ok = show(number, s, args.json)
    if not args.json:
        print()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
