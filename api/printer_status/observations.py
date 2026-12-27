"""Read-only observations from local Moonraker and the factory web interface."""
from http.client import HTTPConnection, HTTPException
import ipaddress
import json
import re
from installer.printer_safety.check_print_state import print_state

MAX_CONFIG = 1024 * 1024
MAX_HTML = 65536


def request(host, port, path, limit, connection=HTTPConnection):
    conn = None
    try:
        conn = connection(host, port, timeout=2)
        conn.request('GET', path)
        response = conn.getresponse()
        raw = response.read(limit + 1)
        if response.status == 200 and len(raw) <= limit:
            return raw
    except (OSError, HTTPException, ValueError):
        pass
    finally:
        if conn is not None:
            conn.close()
    return None


def serial_observation(fetch=request):
    """Use the configuration actually loaded by Klipper, including its includes."""
    try:
        raw = fetch('127.0.0.1', 7125, '/printer/objects/query?configfile=settings&webhooks', MAX_CONFIG)
        status = json.loads(raw)['result']['status']
        value = status['configfile']['settings']['mcu']['serial']
        if not isinstance(value, str) or not value.startswith('/dev/') or len(value) > 256 or any(ord(c) < 32 for c in value):
            return {'serial': None, 'state': 'unknown'}
        return {'serial': value, 'state': 'ready' if status['webhooks']['state'] == 'ready' else 'configured'}
    except (ValueError, KeyError, TypeError, AttributeError):
        return {'serial': None, 'state': 'unknown'}


def fluidd_observation(local_address, fetch=request):
    """Never infer Fluidd from the presence of an IP address or another web UI."""
    try:
        address = ipaddress.IPv4Address(local_address)
        if not address.is_private or address.is_loopback or address.is_unspecified or address.is_multicast:
            return {'address': None, 'state': 'unknown'}
    except (ValueError, TypeError):
        return {'address': None, 'state': 'unknown'}
    raw = fetch(str(address), 80, '/', MAX_HTML)
    if raw and re.search(br'<title\b[^>]*>\s*Fluidd\s*</title\s*>', raw, re.I):
        return {'address': 'http://' + str(address) + '/', 'state': 'ready'}
    return {'address': None, 'state': 'unknown'}


def status(handler):
    if handler.path != '/api/printer-observation':
        return handler._send_json(400, {'error': 'invalid_query'})
    return handler._send_json(200, {
        'klipper': serial_observation(),
        'fluidd': fluidd_observation(handler.connection.getsockname()[0]),
    })


def printing(handler):
    if handler.path != '/api/print-state':
        return handler._send_json(400, {'error': 'invalid_query'})
    return handler._send_json(200, {'state': print_state()})
