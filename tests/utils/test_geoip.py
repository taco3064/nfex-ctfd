"""IP address lookups and the admin address window, as an admin gets them.

The tests reach the lookups through the template globals and never use the
database library's own interface, so they hold across versions of it.
"""

import html
import ipaddress
import re
import sys

import pytest

from CTFd.config import TestingConfig
from tests.helpers import (
    create_ctfd,
    destroy_ctfd,
    gen_tracking,
    gen_user,
    login_as_user,
)

# The database is opened when this module is first imported
GEOIP_MODULE = "CTFd.utils.countries.geoip"

# Networks reserved for documentation, with invented city names that no real
# database can answer with
SMALL_DATABASE = {
    "192.0.2.0/24": {
        "country": {"iso_code": "SE"},
        "city": {"names": {"en": "Testholm"}},
    },
    "198.51.100.0/24": {"country": {"iso_code": "AU"}},
    "2001:db8::/32": {
        "country": {"iso_code": "NO"},
        "city": {"names": {"en": "Fixtureby"}},
    },
}


def encode(value, number_type=None):
    """Encode one value of the MaxMind DB format, shorter than 29 items or bytes"""
    if isinstance(value, dict):
        type_id, size = 7, len(value)
        payload = b"".join(encode(k) + encode(v) for k, v in value.items())
    elif isinstance(value, list):
        type_id, size = 11, len(value)
        payload = b"".join(encode(item) for item in value)
    elif isinstance(value, str):
        type_id, payload = 2, value.encode()
        size = len(payload)
    else:
        # 5 is uint16, 6 is uint32 and 9 is uint64
        type_id = number_type
        payload = value.to_bytes((value.bit_length() + 7) // 8, "big")
        size = len(payload)

    assert size < 29
    if type_id > 7:
        return bytes([size, type_id - 7]) + payload
    return bytes([type_id << 5 | size]) + payload


def write_database(path, records):
    """
    Write an IPv6 database in the format described at
    https://maxmind.github.io/MaxMind-DB/
    """
    data = b""
    nodes = [[None, None]]
    for network, record in records.items():
        network = ipaddress.ip_network(network)
        address = int(network.network_address)
        length = network.prefixlen
        if network.version == 4:
            length += 96  # IPv4 networks live under ::/96

        node = 0
        for depth in range(length - 1):
            bit = address >> (127 - depth) & 1
            if nodes[node][bit] is None:
                nodes[node][bit] = len(nodes)
                nodes.append([None, None])
            node = nodes[node][bit]
        # A leaf is kept as bytes to tell its data offset from a node number
        nodes[node][address >> (128 - length) & 1] = len(data).to_bytes(3, "big")
        data += encode(record)

    tree = b""
    for node in nodes:
        for child in node:
            if child is None:
                child = len(nodes)
            elif isinstance(child, bytes):
                child = len(nodes) + 16 + int.from_bytes(child, "big")
            tree += child.to_bytes(3, "big")

    uint16, uint32, uint64 = 5, 6, 9
    numbers = {
        "binary_format_major_version": (2, uint16),
        "binary_format_minor_version": (0, uint16),
        "ip_version": (6, uint16),
        "record_size": (24, uint16),
        "node_count": (len(nodes), uint32),
        "build_epoch": (1, uint64),
    }
    strings = {
        "database_type": "Test",
        "languages": ["en"],
        "description": {"en": "Test database"},
    }
    metadata = bytes([7 << 5 | len(numbers) + len(strings)])
    for key, (value, number_type) in numbers.items():
        metadata += encode(key) + encode(value, number_type)
    for key, value in strings.items():
        metadata += encode(key) + encode(value)

    path.write_bytes(tree + bytes(16) + data + b"\xab\xcd\xefMaxMind.com" + metadata)


@pytest.fixture
def create_geoip_app():
    """Create apps that open the database their own settings name"""
    apps = []

    def create(**settings):
        sys.modules.pop(GEOIP_MODULE, None)
        config = type("GeoipTestingConfig", (TestingConfig,), settings)
        app = create_ctfd(config=config)
        apps.append(app)
        return app

    try:
        yield create
    finally:
        # Later tests in this process must not keep a database opened here
        sys.modules.pop(GEOIP_MODULE, None)
        for app in apps:
            destroy_ctfd(app)


@pytest.fixture
def small_database(tmp_path):
    path = tmp_path / "geoip.mmdb"
    write_database(path, SMALL_DATABASE)
    return str(path)


def lookup(app, address):
    country = app.jinja_env.globals["lookup_ip_address"](address)
    city = app.jinja_env.globals["lookup_ip_address_city"](address)
    return country, city


def test_packaged_database_ipv4_with_city(create_geoip_app):
    country, city = lookup(create_geoip_app(), "8.8.8.8")

    assert country == "US"
    # The city's name may change with a data release
    assert isinstance(city, str)
    assert city


def test_packaged_database_ipv6(create_geoip_app):
    country, _ = lookup(create_geoip_app(), "2001:67c:2e8:22::c100:68b")

    assert country == "NL"


@pytest.mark.parametrize(
    "address",
    ["10.0.0.1", "192.0.2.1", "2001:db8::1", "not an ip", ""],
    ids=["private", "unknown-ipv4", "unknown-ipv6", "not-an-address", "empty"],
)
def test_packaged_database_without_an_answer(create_geoip_app, address):
    country, city = lookup(create_geoip_app(), address)

    assert country is None
    assert city is None


@pytest.mark.parametrize(
    "address, expected",
    [
        ("192.0.2.1", ("SE", "Testholm")),
        ("198.51.100.1", ("AU", None)),
        ("2001:db8::1", ("NO", "Fixtureby")),
        ("8.8.8.8", (None, None)),
        ("10.0.0.1", (None, None)),
        ("not an ip", (None, None)),
        ("", (None, None)),
    ],
    ids=[
        "ipv4",
        "ipv4-without-city",
        "ipv6",
        "only-in-packaged-database",
        "private",
        "not-an-address",
        "empty",
    ],
)
def test_database_named_by_setting(create_geoip_app, small_database, address, expected):
    app = create_geoip_app(GEOIP_DATABASE_PATH=small_database)

    assert lookup(app, address) == expected


def test_admin_address_window(create_geoip_app, small_database):
    app = create_geoip_app(GEOIP_DATABASE_PATH=small_database)
    # Address: the city, country name and flag class its row shows
    expected = {
        "192.0.2.1": ("Testholm", "Sweden", "flag-se"),
        "198.51.100.1": ("", "Australia", "flag-au"),
        "2001:db8::1": ("Fixtureby", "Norway", "flag-no"),
        "10.0.0.1": ("", "", None),
        "not an ip": ("", "", None),
    }

    with app.app_context():
        user_id = gen_user(app.db).id
        for address in expected:
            gen_tracking(app.db, user_id=user_id, ip=address)

        with login_as_user(app, name="admin") as admin:
            response = admin.get(f"/admin/users/{user_id}")

    assert response.status_code == 200
    page = response.get_data(as_text=True)
    window = page.split('id="user-addresses-modal"', 1)[1].split("</table>", 1)[0]
    body = window.split("<tbody>", 1)[1]

    rows = {}
    for row in re.findall(r"<tr>(.*?)</tr>", body, re.DOTALL):
        address, _, _, city, country = re.findall(
            r"<td[^>]*>(.*?)</td>", row, re.DOTALL
        )
        flag = re.search(r"flag-[\w-]*", country)
        rows[text_of(address)] = (
            text_of(city),
            text_of(country),
            flag.group() if flag else None,
        )

    assert rows == expected


def text_of(fragment):
    return html.unescape(re.sub(r"<[^>]*>", "", fragment)).strip()


@pytest.mark.parametrize("address", ["8.8", "134744072", "0x8.8.8.8"])
def test_packaged_database_abbreviated_number(create_geoip_app, address):
    # Each is an old short way to write 8.8.8.8, not an address to look up
    assert lookup(create_geoip_app(), address) == (None, None)


def test_damaged_record(create_geoip_app, tmp_path):
    path = tmp_path / "damaged.mmdb"
    write_database(path, SMALL_DATABASE)
    content = path.read_bytes()
    # Spoils the country code of one record and leaves the file able to open
    assert content.count(b"\x42SE") == 1
    path.write_bytes(content.replace(b"\x42SE", b"\x00\xffE"))
    app = create_geoip_app(GEOIP_DATABASE_PATH=str(path))

    assert lookup(app, "192.0.2.1") == (None, None)
    assert lookup(app, "198.51.100.1") == ("AU", None)
