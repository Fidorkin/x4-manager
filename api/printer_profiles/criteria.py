"""Display the read-only evidence used by detection, without granting permissions."""
from .detection import board_supported, z_supported, x4_model


def checks(observed):
    """Match each observed value to each supported X4 model; unknown is not a match."""
    board=observed.get('board')
    klipper=observed.get('klipper_state')
    kinematics=observed.get('kinematics')
    z=observed.get('z_max')
    def item(identity,actual,expected,status):
        return dict(id=identity,actual=actual,expected=expected,status=status)
    common=[
        item('board',board,'Makerbase MKS PI',
             'match' if board_supported(board) else 'mismatch' if board else 'unknown'),
        item('klipper',klipper,'ready','match' if klipper=='ready' else 'unknown'),
        item('kinematics',kinematics,'cartesian',
             'match' if kinematics=='cartesian' else 'mismatch' if kinematics else 'unknown')]
    result={}
    detected=x4_model(observed)
    for model,expected in (('x4-pro','100–300'),('x4-plus','>300–600')):
        status='unknown' if not z_supported(z) else 'match' if (z>300)==(model=='x4-plus') else 'mismatch'
        rows=common+[item('z_max',z,expected,status)]
        # A match must agree with the same fail-closed detection used by API and helper.
        overall='match' if detected==model else 'mismatch' if detected is not None else 'unknown'
        result[model]=dict(rows=rows,status=overall)
    return result
