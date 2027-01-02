import copy
import json
from pathlib import Path
import tempfile
import unittest
from api.printer_profiles import config_facts, hardware_facts, observations
from api.printer_profiles.criteria import checks
from api.printer_profiles.rule_table import FIELDS, RANGES, validate
from api.printer_profiles.detection import x4_model

BASE = dict(board='Makerbase MKS PI', klipper_state='ready', kinematics='cartesian', z_max=260, architecture='aarch64')
SETTINGS = {
    'printer': {'kinematics':'cartesian'},
    'stepper_x': {'position_max':260,'position_min':0,'endstop_pin':'!PA1'},
    'stepper_y': {'position_max':260,'position_min':-3,'endstop_pin':'tmc2209_stepper_y:virtual_endstop'},
    'stepper_z': {'position_max':260,'position_min':-5,'endstop_pin':'probe:z_virtual_endstop'},
    'safe_z_home': {}, 'probe': {}, 'bed_mesh': {'mesh_min':[10,20],'mesh_max':[240,250]},
    'mcu': {'serial':'/dev/serial/by-id/SECRET-UNIQUE-ID'},
    'tmc2209 stepper_x':{}, 'tmc2209 stepper_y':{}, 'tmc2209 stepper_z':{},
    'extruder':{'nozzle_diameter':0.4,'filament_diameter':1.75,'gear_ratio':[[50,17]],'sensor_type':'Generic 3950'},
    'heater_bed': {'sensor_type':'Generic 3950'}, 'filament_switch_sensor private_label': {},
    'fan': {}, 'heater_fan hotend': {}, 'temperature_sensor hidden_label': {}
}


def table(pro=(), plus=()):
    return {'schema':1,'models':{'x4-pro':list(pro),'x4-plus':list(plus)}}


def rule(id,mode,value):
    return {'id':id,'mode':mode,'value':value}


class OptionalFacts(unittest.TestCase):
    def test_arbitrary_subset_and_zero_required(self):
        for rules in [[],[rule('x_max','ignore',{'min':0,'max':500,'exclusive_min':False})]]:
            result=checks(BASE,table(rules))
            self.assertEqual(result['x4-pro'],{'rows':[],'status':'unknown'})
        additional=rule('architecture','additional','aarch64')
        self.assertEqual(checks(BASE,table([additional]))['x4-pro']['status'],'match')
        self.assertEqual(checks(dict(BASE,architecture='other'),table([additional]))['x4-pro']['status'],'unknown')
        self.assertEqual(checks(dict(BASE,board='other'),table([additional]))['x4-pro']['status'],'unknown')
        self.assertEqual(x4_model(dict(BASE,board='other')),None)
        required=rule('x_max','required',{'min':250,'max':270,'exclusive_min':False})
        for actual,status in [(None,'unknown'),(260,'match'),(300,'mismatch')]:
            self.assertEqual(checks(dict(BASE,x_max=actual),table([required,additional]))['x4-pro']['status'],status)
        self.assertEqual(checks(BASE,table([], [rule('architecture','additional','aarch64')]))['x4-plus']['status'],'mismatch')
    def test_validation(self):
        full=[rule(id,'additional',{'min':1,'max':2,'exclusive_min':False} if id in RANGES else 'an example') for id in FIELDS]
        validate(table(full,[]))
        for bad in ([rule('unknown','additional','x')], [full[0],full[0]], [rule('board','additional','a\ncommand')], [rule('ram','required',{'min':1,'max':10**500,'exclusive_min':False})]):
            with self.assertRaises(ValueError):
                validate(table(bad))
    def test_config_extraction(self):
        data=config_facts.collect(SETTINGS)
        self.assertEqual(data['x_max'],260)
        self.assertEqual(data['y_max'],260)
        self.assertEqual(data['axis_min'],'x=0; y=-3; z=-5')
        self.assertEqual(data['endstops'],'x=physical; y=virtual; z=probe; safe_z_home=yes')
        self.assertEqual(data['probe'],'probe=1')
        self.assertEqual(data['bed_mesh'],'min=10,20; max=240,250')
        self.assertEqual(data['mcu_serial'],'usb')
        self.assertEqual(data['drivers'],'stepper_x=tmc2209; stepper_y=tmc2209; stepper_z=tmc2209')
        self.assertIn('nozzle_diameter=0.4',data['extruder_config'])
        self.assertEqual(data['filament_sensor'],'filament_switch_sensor=1')
        self.assertIn('heater_bed=Generic 3950',data['heater_config'])
        self.assertIn('temperature_sensor=1',data['fans_config'])
        self.assertNotIn('SECRET',json.dumps(data));self.assertNotIn('private_label',json.dumps(data))
        self.assertEqual(config_facts.collect({}),{})
        missing=copy.deepcopy(SETTINGS);del missing['stepper_x']['position_min']
        self.assertIsNone(config_facts.collect(missing)['axis_min'])
    def test_host_facts(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work);(root/'device-tree').mkdir()
            (root/'device-tree/compatible').write_bytes(b'rockchip,rk3328\0makerbase,mks-pi\0')
            (root/'cpuinfo').write_text('Hardware : Rockchip RK3328\n')
            (root/'meminfo').write_text('MemTotal: 1000000 kB\n')
            data=hardware_facts.collect(root,root/'missing',root)
            self.assertEqual(data['device_compatible'],'rockchip,rk3328; makerbase,mks-pi')
            self.assertTrue(data['cpu'].startswith('Rockchip RK3328; cores='))
            self.assertAlmostEqual(data['ram'],1000000/1024)
            self.assertIsNone(data['emmc_model'])
    def test_moonraker_only_gets_and_missing_fields(self):
        requests=[]
        class Connection:
            def __init__(self,host,port,timeout):
                if (host,port,timeout)!=('127.0.0.1',7125,2):
                    raise AssertionError('not local/read-bounded')
            def request(self,method,path,headers):
                requests.append((method,path));self.path=path
            def getresponse(self):
                status={'mcu':{'mcu_constants':{'MCU':'stm32f401xc'}}} if self.path.endswith('mcu_constants') else {'configfile':{'settings':SETTINGS},'webhooks':{'state':'ready'}}
                return type('Response',(),{'status':200,'read':lambda s,n:json.dumps({'result':{'status':status}}).encode()})()
            def close(self): pass
        result=observations.observation(Connection,lambda:'Makerbase MKS PI',lambda:{'ram':512})
        self.assertEqual(result['z_max'],260);self.assertEqual(result['mcu_info'],'stm32f401xc')
        self.assertEqual(result['ram'],512);self.assertEqual(len(requests),2)
        self.assertTrue(all(method=='GET' for method,_ in requests))
        self.assertEqual(x4_model(result),'x4-pro')
