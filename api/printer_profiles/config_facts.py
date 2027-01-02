"""Convert selected Klipper settings to bounded, deterministic identification facts."""
from collections import Counter
import re
from .hardware_facts import text
from .rule_table import number


def section(settings, name):
    value = settings.get(name)
    return value if isinstance(value, dict) else {}


def fmt(value, depth=0):
    if depth > 3:
        return None
    if number(value):
        return format(value, '.10g')
    if isinstance(value, (list, tuple)) and value and len(value) <= 8:
        values = [fmt(v, depth + 1) for v in value]
        return ','.join(values) if all(v is not None for v in values) else None
    if isinstance(value, str) and 0 < len(value) <= 120 and re.fullmatch(r'[A-Za-z0-9 ._,:+()/-]+', value):
        return value
    return None


def facts(values):
    parts = ['{}={}'.format(key, value) for key, value in values if value is not None]
    return text('; '.join(parts))


def kinds(settings, names):
    count = Counter(key.split(' ', 1)[0] for key in settings if isinstance(key, str)
                    and key.split(' ', 1)[0] in names)
    return text('; '.join('{}={}'.format(name, count[name]) for name in sorted(count))) if count else 'none'


def endstop(value):
    if not isinstance(value, str) or not value:
        return None
    return 'probe' if 'probe:z_virtual_endstop' in value else 'virtual' if 'virtual_endstop' in value else 'physical'


def connection(settings):
    mcu = section(settings, 'mcu')
    if mcu.get('canbus_uuid'):
        return 'canbus'
    path = mcu.get('serial')
    if not isinstance(path, str) or not path:
        return None
    if path.startswith(('/dev/serial/', '/dev/ttyUSB', '/dev/ttyACM')):
        return 'usb'
    if path.startswith(('/dev/ttyS', '/dev/ttyAMA', '/dev/ttyTHS')):
        return 'uart'
    return 'other'


def sensors(settings):
    names = ('extruder', 'heater_bed', 'heater_generic')
    values = []
    for key in sorted(settings):
        if key.split(' ', 1)[0] in names:
            sensor = fmt(section(settings, key).get('sensor_type'))
            if sensor:
                # The user-chosen instance name is not an identification fact.
                values.append((key.split(' ', 1)[0], sensor))
    return facts(sorted(values))


def collect(settings):
    if not isinstance(settings, dict) or not section(settings, 'printer'):
        return {}
    axes = {axis:section(settings, 'stepper_' + axis) for axis in 'xyz'}
    def limit(axis, name):
        value = axes[axis].get(name)
        return value if number(value) and -2000 <= value <= 2000 else None
    minimum = [(axis, fmt(limit(axis, 'position_min'))) for axis in 'xyz']
    stops = [(axis, endstop(axes[axis].get('endstop_pin'))) for axis in 'xyz']
    drivers = []
    for key in sorted(settings):
        match = re.fullmatch(r'(tmc\d+) (stepper_[a-z][a-z0-9_]*|extruder\d*)', key)
        if match:
            drivers.append((match[2], match[1]))
    extruder = section(settings, 'extruder')
    mesh = section(settings, 'bed_mesh')
    return dict(
        x_max=limit('x', 'position_max'), y_max=limit('y', 'position_max'),
        axis_min=facts(minimum) if all(value is not None for _, value in minimum) else None,
        endstops=facts(stops + [('safe_z_home', 'yes' if 'safe_z_home' in settings else 'no')]) if all(value is not None for _, value in stops) else None,
        probe=kinds(settings, {'probe', 'bltouch', 'probe_eddy_current', 'scanner', 'cartographer'}),
        bed_mesh=facts([('min', fmt(mesh.get('mesh_min'))), ('max', fmt(mesh.get('mesh_max')))]) if mesh else 'none',
        mcu_serial=connection(settings), drivers=facts(sorted(drivers)) if drivers else 'none',
        extruder_config=facts([(key, fmt(extruder.get(key))) for key in ('nozzle_diameter', 'filament_diameter', 'gear_ratio', 'sensor_type')]),
        heater_config=sensors(settings), filament_sensor=kinds(settings, {'filament_switch_sensor', 'filament_motion_sensor'}),
        fans_config=kinds(settings, {'fan', 'heater_fan', 'controller_fan', 'fan_generic', 'temperature_fan', 'temperature_sensor', 'temperature_host'}))
