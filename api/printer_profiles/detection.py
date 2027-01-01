"""Read-only evidence for the X4 family; a match is not physical identification."""
import http.client
import json
import math
from pathlib import Path
import re

MAX_RESPONSE = 2 * 1024 * 1024
BOARD_MODEL = Path('/proc/device-tree/model')
# Only a board identity actually observed on the owner's factory X4 image.
KNOWN_BOARDS = {'makerbase mks pi'}


def valid_z(z):
    return type(z) in (int,float) and 0 < z <= 1e9 and math.isfinite(z)


def detect(z, entries):
    """The agreed 300 mm rule is a geometry hint, not a permission check."""
    if not valid_z(z):
        return None
    matches = []
    for profile in entries:
        for model in profile['models']:
            rule = model.get('z_max')
            if rule and (('gt' not in rule or z > rule['gt']) and
                         ('lte' not in rule or z <= rule['lte'])):
                matches.append({'manufacturer': profile['manufacturer']['id'], 'model': model['id']})
    return matches[0] if len(matches) == 1 else None


def read_board(path=BOARD_MODEL):
    try:
        with path.open('rb') as stream:
            raw=stream.read(257)
        if len(raw)>256:return None
        value=raw.rstrip(b'\0').decode('ascii').strip()
        return value if value and all(32<=ord(c)<=126 for c in value) else None
    except (OSError,UnicodeError):
        return None


def observation(connection=None,board_reader=read_board):
    """Use one bounded local query so readiness and settings refer to one response."""
    result=dict(board=board_reader(),z_max=None,kinematics=None,klipper_state=None)
    conn=None
    try:
        conn=(connection or http.client.HTTPConnection)('127.0.0.1',7125,timeout=2)
        conn.request('GET','/printer/objects/query?configfile=settings&webhooks',headers={'Accept':'application/json'})
        response=conn.getresponse()
        if response.status!=200:return result
        raw=response.read(MAX_RESPONSE+1)
        if len(raw)>MAX_RESPONSE:return result
        status=json.loads(raw)['result']['status']
        settings=status['configfile']['settings']
        z=settings['stepper_z']['position_max']
        result['z_max']=z if valid_z(z) else None
        kinematics=settings['printer']['kinematics']
        result['kinematics']=kinematics if isinstance(kinematics,str) and len(kinematics)<=40 else None
        state=status['webhooks']['state']
        result['klipper_state']=state if isinstance(state,str) and len(state)<=40 else None
    except (OSError,ValueError,TypeError,KeyError,AttributeError,http.client.HTTPException,RecursionError):
        pass
    finally:
        if conn is not None:conn.close()
    return result


def board_supported(board):
    return isinstance(board,str) and re.sub(r'[\s_-]+',' ',board.strip().lower()) in KNOWN_BOARDS


def z_supported(z):
    # Broad plausibility guard, not a nominal specification or model boundary.
    return valid_z(z) and 100<=z<=600


def evidence_status(observed):
    """Fail closed on missing/conflicting evidence; never infer model from board alone."""
    board=observed.get('board')
    if not board_supported(board):
        return 'board_unknown'
    if observed.get('klipper_state')!='ready':return 'klipper_unavailable'
    if observed.get('kinematics')!='cartesian':return 'kinematics_unknown'
    z=observed.get('z_max')
    # Broad plausibility guard, not a nominal specification or model boundary.
    if not z_supported(z):return 'z_unknown'
    return 'supported'


def x4_model(observed):
    """A root helper uses the same evidence and agreed Pro/Plus boundary."""
    if evidence_status(observed)!='supported':return None
    return 'x4-plus' if observed['z_max']>300 else 'x4-pro'
