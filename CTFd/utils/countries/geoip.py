from ipaddress import ip_address

import geoacumen_city
import maxminddb
from flask import current_app

IP_ADDR_LOOKUP = maxminddb.open_database(
    current_app.config.get("GEOIP_DATABASE_PATH", geoacumen_city.db_path)
)


def lookup_ip_address(addr):
    try:
        # The database reader would also take short forms such as "8.8" as
        # addresses, so the text is parsed first
        response = IP_ADDR_LOOKUP.get(ip_address(addr))
        return response["country"]["iso_code"]
    except (KeyError, ValueError, TypeError, maxminddb.InvalidDatabaseError):
        return None


def lookup_ip_address_city(addr):
    try:
        response = IP_ADDR_LOOKUP.get(ip_address(addr))
        return response["city"]["names"]["en"]
    except (KeyError, ValueError, TypeError, maxminddb.InvalidDatabaseError):
        return None
