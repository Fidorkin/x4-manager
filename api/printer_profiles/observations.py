"""Optional local observations for the editable table; the root safety probe is unchanged."""
import http.client
import json
from .detection import read_board, MAX_RESPONSE, valid_z
from . import config_facts, hardware_facts


def query(path, connection):
    conn = None
    try:
        conn = connection('127.0.0.1', 7125, timeout=2)
        conn.request('GET', path, headers={'Accept':'application/json'})
        response = conn.getresponse()
        if response.status != 200:
            return {}
        raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            return {}
        status = json.loads(raw)['result']['status']
        return status if isinstance(status, dict) else {}
    except (OSError, ValueError, TypeError, KeyError, AttributeError, http.client.HTTPException, RecursionError):
        return {}
    finally:
        if conn is not None:
            conn.close()


def observation(connection=None, board_reader=read_board, host_reader=hardware_facts.collect):
    connection = connection or http.client.HTTPConnection
    observed = dict(board=board_reader(), z_max=None, kinematics=None, klipper_state=None)
    observed.update(host_reader())
    # Get the core evidence and optional configuration from one read-only snapshot.
    status = query('/printer/objects/query?configfile=settings&webhooks', connection)
    settings = config_facts.section(config_facts.section(status, 'configfile'), 'settings')
    z = config_facts.section(settings, 'stepper_z').get('position_max')
    state = config_facts.section(status, 'webhooks').get('state')
    kin = config_facts.section(settings, 'printer').get('kinematics')
    observed['z_max'] = z if valid_z(z) else None
    observed['klipper_state'] = state if isinstance(state, str) and len(state) <= 40 else None
    observed['kinematics'] = kin if isinstance(kin, str) and len(kin) <= 40 else None
    if state != 'ready':
        return observed
    observed.update(config_facts.collect(settings))
    mcu = query('/printer/objects/query?mcu=mcu_constants', connection)
    constants = config_facts.section(config_facts.section(mcu, 'mcu'), 'mcu_constants')
    observed['mcu_info'] = hardware_facts.text(constants.get('MCU'))
    return observed
