"""
Algerian Phone Number Parser and Validator

@author: Aymen Brahim Djelloul
@version: 0.2
@date: 06.12.2026
@license: MIT License

Changes in 0.2
 - Fixed: duplicate dict keys in the landline table silently dropped regions
   (38, 43, 24, 26 are shared by several wilayas; every region is now kept).
 - Fixed: ``lstrip('213')`` stripped a *set of characters* instead of a prefix
   and corrupted numbers such as 021 23 45 67.
 - Fixed: VoIP / VSAT / IoT numbers were unreachable (shadowed by the landline
   branch because they share the same length).
 - Fixed: landline / special numbers were formatted with mobile grouping.
 - Fixed: strict mode re-wrapped its own ValidationError.
 - Fixed: a bare "213..." prefix is only treated as a country code when the
   remainder has a valid length; "+33..." / "0033..." are rejected explicitly.
 - New: Arabic-Indic / Persian digits, "00213" prefix, "+213 (0) 555 ..." style.
 - New: ErrorCode enum, masking (privacy), "compact" format, equality/hashing.
 - New: Formatter.extract_numbers / deduplicate / group_by_type / group_by_carrier.
 - New: to_e164() helper and a small command line interface.
 - Performance: precompiled regex, parse results cached (LRU) in an immutable
   record, __slots__ on PhoneNumber, no datetime.now() on the hot path, O(1)
   dispatch on the first digit instead of a chain of length/prefix checks.

Requires Python 3.10+

Sources:
 - https://en.wikipedia.org/wiki/Telephone_numbers_in_Algeria
 - https://www.howtocallabroad.com/algeria/

Note: the landline area-code table only covers a subset of wilayas. Landline
numbers whose area code is not in the table are reported as UNKNOWN_AREA.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from functools import lru_cache
from typing import Dict, Iterable, List, Mapping, Optional, Tuple, Union


# --------------------------------------------------------------------------- #
# Enums / exceptions
# --------------------------------------------------------------------------- #

class NumberType(Enum):
    """Enumeration of phone number types."""
    MOBILE = "mobile"
    LANDLINE = "landline"
    EMERGENCY = "emergency"
    VOIP = "voip"
    VSAT = "vsat"
    IOT = "iot"
    UNKNOWN = "unknown"


class ErrorCode(Enum):
    """Machine-readable reason a number was rejected."""
    INVALID_INPUT = "invalid_input"
    EMPTY = "empty"
    WRONG_COUNTRY = "wrong_country"
    BAD_LENGTH = "bad_length"
    BAD_PREFIX = "bad_prefix"
    UNKNOWN_AREA = "unknown_area"


class ValidationError(Exception):
    """Custom exception for phone number validation errors."""
    pass


# --------------------------------------------------------------------------- #
# Data
# --------------------------------------------------------------------------- #

@dataclass(frozen=True, slots=True)
class GeoCoder:
    """Represents a geographical region with location data."""
    name: str
    longitude: float = 0.0
    latitude: float = 0.0
    altitude: float = 0.0
    timezone: str = "Africa/Algiers"
    wilaya_code: str = ""

    def get_coordinates(self) -> Tuple[float, float]:
        """Return coordinates as (longitude, latitude) tuple."""
        return (self.longitude, self.latitude)

    def get_full_location(self) -> str:
        """Return formatted location string."""
        return f"{self.name}, Algeria"


# (area code, region). Several wilayas share one area code, so this is a list
# of pairs rather than a dict literal (which silently drops duplicate keys).
_LANDLINE_ENTRIES: Tuple[Tuple[str, GeoCoder], ...] = (
    ('49', GeoCoder("Adrar", -0.2936, 27.8743, 258, wilaya_code="01")),
    ('27', GeoCoder("Ain Defla", 1.9594, 36.2509, 190, wilaya_code="44")),
    ('43', GeoCoder("Ain Temouchent", -1.1400, 35.2970, 120, wilaya_code="46")),
    ('21', GeoCoder("Algiers", 3.0588, 36.7538, 10, wilaya_code="16")),
    ('38', GeoCoder("Annaba", 7.7667, 36.9000, 3, wilaya_code="23")),
    ('33', GeoCoder("Batna", 6.1697, 35.5559, 1048, wilaya_code="05")),
    ('34', GeoCoder("Bejaia", 5.0667, 36.7500, 2, wilaya_code="06")),
    ('25', GeoCoder("Blida", 2.8276, 36.4700, 260, wilaya_code="09")),
    ('35', GeoCoder("Bordj Bou Arreridj", 4.7611, 36.0736, 928, wilaya_code="34")),
    ('26', GeoCoder("Bouira", 3.9000, 36.3667, 519, wilaya_code="10")),
    ('24', GeoCoder("Boumerdes", 3.4772, 36.7664, 10, wilaya_code="35")),
    ('31', GeoCoder("Constantine", 6.6147, 36.3650, 694, wilaya_code="25")),
    ('29', GeoCoder("Ghardaia", 3.6736, 32.4839, 572, wilaya_code="47")),
    ('37', GeoCoder("Guelma", 7.4264, 36.4614, 290, wilaya_code="24")),
    ('32', GeoCoder("El Oued", 6.8639, 33.3683, 76, wilaya_code="39")),
    ('45', GeoCoder("Mascara", 0.1408, 35.4000, 570, wilaya_code="29")),
    ('41', GeoCoder("Oran", -0.6333, 35.6911, 101, wilaya_code="31")),
    ('36', GeoCoder("Setif", 5.4089, 36.1919, 1096, wilaya_code="19")),
    ('38', GeoCoder("Skikda", 6.9094, 36.8667, 18, wilaya_code="21")),
    ('48', GeoCoder("Sidi Bel Abbes", -0.6333, 35.2000, 470, wilaya_code="22")),
    ('43', GeoCoder("Tlemcen", -1.3139, 34.8828, 842, wilaya_code="13")),
    ('24', GeoCoder("Tipaza", 2.4500, 36.5833, 120, wilaya_code="42")),
    ('26', GeoCoder("Tizi Ouzou", 4.0500, 36.7167, 200, wilaya_code="15")),
)


def _build_regions(
    entries: Iterable[Tuple[str, GeoCoder]],
) -> Dict[str, Tuple[GeoCoder, ...]]:
    grouped: Dict[str, List[GeoCoder]] = {}
    for code, geo in entries:
        grouped.setdefault(code, []).append(geo)
    return {code: tuple(geos) for code, geos in grouped.items()}


class _Constants:
    """Comprehensive Algerian telecommunications data repository."""

    # Country identifiers
    COUNTRY_CODE: str = '+213'
    COUNTRY_CODE_NUM: str = '213'
    INTERNATIONAL_PREFIX: str = '00'
    NATIONAL_PREFIX: str = '0'
    TRUNK_PREFIX: str = '0'

    # Number patterns (first digit of the national significant number)
    LANDLINE_PATTERNS: frozenset = frozenset('234')
    MOBILE_PATTERNS: frozenset = frozenset('567')
    SPECIAL_PATTERNS: frozenset = frozenset('9')

    # Mobile carriers with additional metadata
    MOBILE_CARRIERS: Dict[str, Dict[str, str]] = {
        '5': {'name': 'Ooredoo', 'type': 'GSM/3G/4G', 'founded': '2004'},
        '6': {'name': 'Mobilis', 'type': 'GSM/3G/4G', 'founded': '2003'},
        '7': {'name': 'Djezzy', 'type': 'GSM/3G/4G', 'founded': '2001'},
    }

    # Number lengths (national significant number, without trunk prefix)
    NUMBER_LENGTHS: Dict[str, Union[int, Tuple[int, ...]]] = {
        'mobile': 9,
        'landline': 8,
        'voip': 8,
        'vsat': 8,
        'iot': 8,
        'short_code': 4,
        'emergency': (2, 3, 4),
    }
    VALID_NATIONAL_LENGTHS: frozenset = frozenset({8, 9})

    # Landline regions: area code -> every region sharing that code
    LANDLINE_REGIONS: Dict[str, Tuple[GeoCoder, ...]] = _build_regions(_LANDLINE_ENTRIES)

    # Emergency services
    EMERGENCY_NUMBERS: Dict[str, Dict[str, str]] = {
        '1548': {'service': 'Police Nationale', 'category': 'law_enforcement'},
        '17': {'service': 'Police (Short Code)', 'category': 'law_enforcement'},
        '1055': {'service': 'Gendarmerie Nationale', 'category': 'law_enforcement'},
        '1054': {'service': 'Coast Guard', 'category': 'maritime'},
        '14': {'service': 'Protection Civile', 'category': 'emergency'},
        '1021': {'service': 'Civil Protection', 'category': 'emergency'},
        '1040': {'service': 'SAMU (Emergency Medical)', 'category': 'medical'},
        '1234': {'service': 'Electricity Emergency', 'category': 'utility'},
        '1235': {'service': 'Gas Emergency', 'category': 'utility'},
    }

    # Special services (2-digit prefix -> description / type)
    SPECIAL_NUMBERS: Dict[str, str] = {
        '98': 'VOIP',
        '96': 'VSAT',
        '97': 'IoT/M2M Services',
    }
    SPECIAL_TYPES: Dict[str, NumberType] = {
        '98': NumberType.VOIP,
        '96': NumberType.VSAT,
        '97': NumberType.IOT,
    }


# --------------------------------------------------------------------------- #
# Normalisation helpers
# --------------------------------------------------------------------------- #

# Arabic-Indic (U+0660..) and Extended Arabic-Indic / Persian (U+06F0..) digits
_DIGIT_MAP: Dict[int, str] = {}
for _i, _c in enumerate('٠١٢٣٤٥٦٧٨٩'):
    _DIGIT_MAP[ord(_c)] = str(_i)
for _i, _c in enumerate('۰۱۲۳۴۵۶۷۸۹'):
    _DIGIT_MAP[ord(_c)] = str(_i)
del _i, _c

_NON_DIGIT = re.compile(r'[^0-9]')

# Candidate numbers inside free text (digits already ASCII-fied).
_CANDIDATE = re.compile(r'(?<![0-9])(?:\+|00)?[0-9](?:[ .\-()]{0,2}[0-9]){7,15}(?![0-9])')


def _normalize_number(number: str) -> str:
    """Return digits only, keeping a single leading '+' if present."""
    s = number.strip().translate(_DIGIT_MAP)
    digits = _NON_DIGIT.sub('', s)
    return '+' + digits if s.startswith('+') else digits


def _mask_digits(text: str, keep_head: int, keep_tail: int, ch: str) -> str:
    total = sum('0' <= c <= '9' for c in text)
    out: List[str] = []
    i = 0
    for c in text:
        if '0' <= c <= '9':
            out.append(c if i < keep_head or i >= total - keep_tail else ch)
            i += 1
        else:
            out.append(c)
    return ''.join(out)


# --------------------------------------------------------------------------- #
# Parsing core (pure, cached)
# --------------------------------------------------------------------------- #

@dataclass(frozen=True, slots=True)
class _Parsed:
    """Immutable parse result; safe to share through the LRU cache."""
    number_type: NumberType = NumberType.UNKNOWN
    national: str = ""
    area_code: Optional[str] = None
    carrier: Optional[str] = None
    carrier_info: Optional[Mapping[str, str]] = None
    locations: Tuple[GeoCoder, ...] = ()
    error_code: Optional[ErrorCode] = None
    error_message: Optional[str] = None

    @property
    def is_valid(self) -> bool:
        return self.error_code is None


def _fail(code: ErrorCode, message: str) -> _Parsed:
    return _Parsed(error_code=code, error_message=message)


_INVALID_INPUT = _fail(ErrorCode.INVALID_INPUT, "Phone number must be a string")


@lru_cache(maxsize=8192)
def _parse_clean(clean: str) -> _Parsed:
    """Parse an already-normalised number string."""
    C = _Constants
    if not clean:
        return _fail(ErrorCode.EMPTY, "Empty number after normalization")

    has_plus = clean[0] == '+'
    digits = clean[1:] if has_plus else clean
    if not digits:
        return _fail(ErrorCode.EMPTY, "Empty number after normalization")

    international = False
    if has_plus:
        if not digits.startswith('213'):
            return _fail(ErrorCode.WRONG_COUNTRY, f"Not an Algerian country code: +{digits[:3]}")
        digits, international = digits[3:], True
    elif digits.startswith('00'):
        if not digits.startswith('00213'):
            return _fail(ErrorCode.WRONG_COUNTRY, f"Not an Algerian country code: {digits[:5]}")
        digits, international = digits[5:], True
    elif digits.startswith('213'):
        # Only treat as country code when what follows has a valid length;
        # otherwise it may be a national number that merely starts with 213.
        rest = digits[3:]
        trimmed = rest[1:] if rest.startswith('0') else rest
        if len(trimmed) in C.VALID_NATIONAL_LENGTHS:
            digits, international = rest, True

    # Emergency / short codes are only valid when dialled nationally.
    if not international:
        service = C.EMERGENCY_NUMBERS.get(digits)
        if service is not None:
            return _Parsed(number_type=NumberType.EMERGENCY, national=digits,
                           carrier_info=service)

    # Optional trunk prefix (also covers "+213 (0) 555 ...")
    if digits.startswith(C.TRUNK_PREFIX):
        digits = digits[1:]
    if not digits:
        return _fail(ErrorCode.EMPTY, "Empty number after normalization")

    first, n = digits[0], len(digits)

    if first in C.MOBILE_PATTERNS:
        if n != C.NUMBER_LENGTHS['mobile']:
            return _fail(ErrorCode.BAD_LENGTH,
                         f"Mobile numbers have {C.NUMBER_LENGTHS['mobile']} digits, got {n}: {digits}")
        info = C.MOBILE_CARRIERS[first]
        return _Parsed(number_type=NumberType.MOBILE, national=digits,
                       carrier=info['name'], carrier_info=info)

    if first in C.LANDLINE_PATTERNS:
        if n != C.NUMBER_LENGTHS['landline']:
            return _fail(ErrorCode.BAD_LENGTH,
                         f"Landline numbers have {C.NUMBER_LENGTHS['landline']} digits, got {n}: {digits}")
        area = digits[:2]
        regions = C.LANDLINE_REGIONS.get(area)
        if regions is None:
            return _fail(ErrorCode.UNKNOWN_AREA, f"Unknown area code: {area}")
        return _Parsed(number_type=NumberType.LANDLINE, national=digits,
                       area_code=area, locations=regions)

    if first in C.SPECIAL_PATTERNS:
        ntype = C.SPECIAL_TYPES.get(digits[:2])
        if ntype is None:
            return _fail(ErrorCode.BAD_PREFIX, f"Invalid special-service prefix: {digits[:2]}")
        if n != C.NUMBER_LENGTHS['voip']:
            return _fail(ErrorCode.BAD_LENGTH,
                         f"{ntype.value.upper()} numbers have 8 digits, got {n}: {digits}")
        return _Parsed(number_type=ntype, national=digits)

    return _fail(ErrorCode.BAD_PREFIX, f"Unrecognized number prefix: {first}")


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #

_FORMATS = ('international', 'national', 'e164', 'rfc3966', 'compact')


class PhoneNumber:
    """Algerian phone number parser, validator, and analyzer."""

    __slots__ = (
        'original_number', 'clean_number', 'national_number', 'number_type',
        'area_code', 'carrier', 'carrier_info', 'locations', 'is_valid',
        'error_message', 'error_code', '_ts',
    )

    def __init__(self, number: str, strict: bool = False):
        """
        Initialize phone number parser.

        Args:
            number: Phone number string to parse
            strict: If True, raise ValidationError for invalid numbers
        """
        self.original_number = number
        if isinstance(number, str):
            self.clean_number = _normalize_number(number)
            parsed = _parse_clean(self.clean_number)
        else:
            self.clean_number = ""
            parsed = _INVALID_INPUT

        self.national_number: str = parsed.national
        self.number_type: NumberType = parsed.number_type
        self.area_code: Optional[str] = parsed.area_code
        self.carrier: Optional[str] = parsed.carrier
        self.carrier_info: Optional[Mapping[str, str]] = parsed.carrier_info
        self.locations: Tuple[GeoCoder, ...] = parsed.locations
        self.is_valid: bool = parsed.is_valid
        self.error_message: Optional[str] = parsed.error_message
        self.error_code: Optional[ErrorCode] = parsed.error_code
        self._ts: float = time.time()

        if strict and not self.is_valid:
            raise ValidationError(self.error_message or "Invalid phone number")

    # Backwards-compatible helpers -------------------------------------------
    _normalize_number = staticmethod(_normalize_number)

    @property
    def location(self) -> Optional[GeoCoder]:
        """First matching region (several wilayas can share an area code)."""
        return self.locations[0] if self.locations else None

    @property
    def parsed_at(self) -> datetime:
        return datetime.fromtimestamp(self._ts)

    # Type checking methods --------------------------------------------------
    def is_mobile(self) -> bool:
        """Check if number is mobile."""
        return self.number_type is NumberType.MOBILE

    def is_landline(self) -> bool:
        """Check if number is landline."""
        return self.number_type is NumberType.LANDLINE

    def is_emergency(self) -> bool:
        """Check if number is emergency service."""
        return self.number_type is NumberType.EMERGENCY

    def is_voip(self) -> bool:
        """Check if number is VOIP."""
        return self.number_type is NumberType.VOIP

    def is_vsat(self) -> bool:
        """Check if number is VSAT."""
        return self.number_type is NumberType.VSAT

    def is_iot(self) -> bool:
        """Check if number is IoT/M2M."""
        return self.number_type is NumberType.IOT

    # Formatting -------------------------------------------------------------
    def get_formatted_number(self, format_type: str = 'international') -> str:
        """
        Format the phone number in various styles.

        Args:
            format_type: One of 'international', 'national', 'e164',
                         'rfc3966', 'compact'

        Returns:
            Formatted phone number string (the original input if invalid).

        Raises:
            ValueError: for an unknown format_type.
        """
        if format_type not in _FORMATS:
            raise ValueError(f"Unknown format_type {format_type!r}; expected one of {_FORMATS}")
        if not self.is_valid:
            return self.original_number

        nat = self.national_number
        if self.number_type is NumberType.EMERGENCY:
            return nat

        if self.number_type is NumberType.MOBILE:       # 555 12 34 56
            grouped = f"{nat[:3]} {nat[3:5]} {nat[5:7]} {nat[7:]}"
        else:                                           # 21 23 45 67
            grouped = f"{nat[:2]} {nat[2:4]} {nat[4:6]} {nat[6:]}"

        if format_type == 'international':
            return f"+213 {grouped}"
        if format_type == 'national':
            return f"0{grouped}"
        if format_type == 'e164':
            return f"+213{nat}"
        if format_type == 'rfc3966':
            return f"tel:+213-{nat}"
        return f"0{nat}"                                # compact

    def get_masked(self, mask_char: str = '*') -> str:
        """Return a privacy-friendly version, e.g. ``0555 ** ** 56``."""
        if not self.is_valid:
            return _mask_digits(str(self.original_number), 0, 2, mask_char)
        if self.number_type is NumberType.EMERGENCY:
            return self.national_number
        head = 4 if self.number_type is NumberType.MOBILE else 3
        return _mask_digits(self.get_formatted_number('national'), head, 2, mask_char)

    def get_all_info(self) -> Dict:
        """Get comprehensive information about the phone number."""
        loc = self.location
        valid = self.is_valid
        return {
            'original_number': self.original_number,
            'clean_number': self.clean_number,
            'national_number': self.national_number or None,
            'formatted_international': self.get_formatted_number('international') if valid else None,
            'formatted_national': self.get_formatted_number('national') if valid else None,
            'formatted_e164': self.get_formatted_number('e164') if valid else None,
            'masked': self.get_masked(),
            'type': self.number_type.value,
            'valid': valid,
            'carrier': self.carrier,
            'carrier_info': dict(self.carrier_info) if self.carrier_info else None,
            'area_code': self.area_code,
            'location': loc.name if loc else None,
            'locations': [g.name for g in self.locations],
            'location_full': loc.get_full_location() if loc else None,
            'coordinates': loc.get_coordinates() if loc else None,
            'timezone': loc.timezone if loc else None,
            'wilaya_code': loc.wilaya_code if loc else None,
            'error': self.error_message,
            'error_code': self.error_code.value if self.error_code else None,
            'parsed_at': self.parsed_at.isoformat(),
        }

    to_dict = get_all_info

    # Dunder methods ---------------------------------------------------------
    def _key(self) -> str:
        return self.get_formatted_number('e164') if self.is_valid else self.clean_number

    def __eq__(self, other: object) -> bool:
        return isinstance(other, PhoneNumber) and self._key() == other._key()

    def __hash__(self) -> int:
        return hash(self._key())

    def __str__(self) -> str:
        """String representation of phone number information."""
        if not self.is_valid:
            return f"Invalid Algerian phone number: {self.original_number}\nError: {self.error_message}"

        parts = [
            f"Phone Number: {self.get_formatted_number('international')}",
            f"Type: {self.number_type.value.upper()}",
        ]
        if self.number_type is NumberType.EMERGENCY and self.carrier_info:
            parts.append(f"Service: {self.carrier_info['service']}")
        elif self.carrier:
            parts.append(f"Carrier: {self.carrier}")
            if self.carrier_info:
                parts.append(f"Network: {self.carrier_info.get('type', 'N/A')}")

        if self.area_code:
            parts.append(f"Area Code: {self.area_code}")

        if self.locations:
            loc = self.locations[0]
            parts.append("Location: " + " / ".join(g.get_full_location() for g in self.locations))
            parts.append(f"Coordinates: {loc.get_coordinates()}")
            parts.append(f"Timezone: {loc.timezone}")

        return "\n".join(parts)

    def __repr__(self) -> str:
        """Developer-friendly representation."""
        return f"PhoneNumber('{self.original_number}', valid={self.is_valid}, type={self.number_type.value})"


class Formatter:
    """Utility class for formatting and bulk-processing phone numbers."""

    @staticmethod
    def format_batch(numbers: List[str], format_type: str = 'international') -> List[Dict]:
        """
        Format multiple phone numbers at once.

        Args:
            numbers: List of phone number strings
            format_type: Desired format type

        Returns:
            List of dictionaries with original and formatted numbers
        """
        results = []
        for num in numbers:
            phone = PhoneNumber(num)
            results.append({
                'original': num,
                'formatted': phone.get_formatted_number(format_type) if phone.is_valid else None,
                'valid': phone.is_valid,
                'error': phone.error_message,
                'error_code': phone.error_code.value if phone.error_code else None,
            })
        return results

    @staticmethod
    def validate_batch(numbers: List[str]) -> Dict[str, List[str]]:
        """
        Validate multiple numbers and categorize by validity.

        Returns:
            Dictionary with 'valid' and 'invalid' lists
        """
        valid: List[str] = []
        invalid: List[str] = []
        for num in numbers:
            (valid if PhoneNumber(num).is_valid else invalid).append(num)
        return {'valid': valid, 'invalid': invalid}

    @staticmethod
    def deduplicate(numbers: Iterable[str]) -> List[PhoneNumber]:
        """Return unique *valid* numbers (same number in any notation counts once)."""
        seen = set()
        unique: List[PhoneNumber] = []
        for raw in numbers:
            phone = PhoneNumber(raw)
            if phone.is_valid and phone not in seen:
                seen.add(phone)
                unique.append(phone)
        return unique

    @staticmethod
    def group_by_type(numbers: Iterable[str]) -> Dict[str, List[str]]:
        """Group valid numbers (E.164) by number type."""
        groups: Dict[str, List[str]] = {}
        for raw in numbers:
            phone = PhoneNumber(raw)
            if phone.is_valid:
                groups.setdefault(phone.number_type.value, []).append(phone.get_formatted_number('e164'))
        return groups

    @staticmethod
    def group_by_carrier(numbers: Iterable[str]) -> Dict[str, List[str]]:
        """Group valid mobile numbers (E.164) by carrier."""
        groups: Dict[str, List[str]] = {}
        for raw in numbers:
            phone = PhoneNumber(raw)
            if phone.is_mobile() and phone.carrier:
                groups.setdefault(phone.carrier, []).append(phone.get_formatted_number('e164'))
        return groups

    @staticmethod
    def extract_numbers(text: str, only_valid: bool = True) -> List[PhoneNumber]:
        """
        Find Algerian phone numbers inside free text.

        Separate numbers with commas, semicolons or line breaks; two numbers
        separated only by a single space may be read as one. Short emergency
        codes (e.g. 14, 17) are not extracted.
        """
        found: List[PhoneNumber] = []
        for match in _CANDIDATE.finditer(text.translate(_DIGIT_MAP)):
            phone = PhoneNumber(match.group())
            if phone.is_valid or not only_valid:
                found.append(phone)
        return found


def parse_number(number: str, strict: bool = False) -> PhoneNumber:
    """
    Convenience function to parse a phone number.

    Args:
        number: Phone number string
        strict: Raise ValidationError if invalid

    Returns:
        PhoneNumber instance
    """
    return PhoneNumber(number, strict=strict)


def is_valid_algerian_number(number: str) -> bool:
    """Quick validation check for Algerian phone numbers."""
    return PhoneNumber(number).is_valid


def to_e164(number: str) -> Optional[str]:
    """Return the E.164 form of a valid number, or None."""
    phone = PhoneNumber(number)
    return phone.get_formatted_number('e164') if phone.is_valid else None


__all__ = ['PhoneNumber', 'Formatter', 'NumberType', 'ErrorCode', 'ValidationError',
           'GeoCoder', 'parse_number', 'is_valid_algerian_number', 'to_e164']


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def _main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Parse and validate Algerian phone numbers.")
    ap.add_argument('numbers', nargs='+', help="phone numbers to parse")
    ap.add_argument('--json', action='store_true', help="output JSON")
    ap.add_argument('--format', choices=_FORMATS, help="print only this format (valid numbers)")
    ap.add_argument('--mask', action='store_true', help="mask digits in output")
    args = ap.parse_args(argv)

    phones = [PhoneNumber(n) for n in args.numbers]

    if args.json:
        print(json.dumps([p.get_all_info() for p in phones], ensure_ascii=False, indent=2))
    elif args.format or args.mask:
        for p in phones:
            if args.mask:
                print(p.get_masked())
            else:
                print(p.get_formatted_number(args.format) if p.is_valid else f"INVALID: {p.original_number}")
    else:
        for p in phones:
            print(p)
            print("-" * 50)

    return 0 if all(p.is_valid for p in phones) else 1


if __name__ == '__main__':
    sys.exit(_main())
