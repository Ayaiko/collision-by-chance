import copy
import json
import unittest
from pathlib import Path
from gateway.rover_v1.serial_contract import (ContractError, LineDecoder, MAX_LINE_BYTES, decode_line, encode, validate)
from gateway.rover_v1.safety_reference import Gate

ROOT = Path(__file__).resolve().parents[2]

def telemetry(seq=1, now=1000, **changes):
    def sample(v): return dict(valid=True, sample_ms=now, value=v, reason=None)
    imu = {**{f'accel_{a}_ms2':0.0 for a in 'xyz'}, **{f'gyro_{a}_rad_s':0.0 for a in 'xyz'}, 'roll_deg':0.0,'pitch_deg':0.0}
    imu['accel_z_ms2']=9.81
    return dict(v=1, type='telemetry',device_id='rover01',boot_id='boot1',seq=seq,uptime_ms=now,simulated=True,
                samples=dict(distance=sample(800), motion=sample(imu), light=sample(1400), obstacle=sample(False)), **changes)

def command(kind='drive', seq=2, observed_seq=1, session='s1', **changes):
    payload=dict(v=1,type=kind,boot_id='boot1',session_id=session,command_id=f'c{seq}',seq=seq,observed_seq=observed_seq)
    if kind=='drive': payload.update(action='FORWARD',speed_pct=20,ttl_ms=300)
    payload.update(changes)
    return payload

def stop(): return dict(v=1,type='stop',command_id='stop1')

class WireTests(unittest.TestCase):
    def test_roundtrip(self):
        for obj in (telemetry(), command('arm',1), command(), stop()):
            with self.subTest(kind=obj['type']):
                self.assertEqual(decode_line(encode(obj).rstrip(b'\n')),obj)
    def test_chunked_and_multiple(self):
        d=LineDecoder(); wire=encode(telemetry())+encode(stop()); frames=[]; errors=[]
        for i in range(0,len(wire),7):
            f,e=d.feed(wire[i:i+7]); frames+=f; errors+=e
        self.assertEqual(frames,[telemetry(),stop()]); self.assertEqual(errors,[])
    def test_overflow_resync(self):
        d=LineDecoder(); f,e=d.feed(b'x'*(MAX_LINE_BYTES+100)+b'\n'+encode(stop()))
        self.assertEqual(f,[stop()]);self.assertEqual(e,['oversize_line']);self.assertFalse(d.buffer)
    def test_malformed_resync(self):
        f,e=LineDecoder().feed(b'{bad}\n'+encode(stop()));self.assertEqual(f,[stop()]);self.assertEqual(len(e),1)
    def test_duplicate_key(self):
        with self.assertRaises(ContractError): decode_line(b'{"v":1,"v":1,"type":"stop","command_id":"s"}')
    def test_nan_and_infinity(self):
        for value in (b'NaN', b'Infinity', b'1e999'):
            with self.subTest(value=value),self.assertRaises(ContractError):decode_line(b'{"v":'+value+b'}')
    def test_wrong_version(self):
        with self.assertRaises(ContractError):validate(dict(stop(),v=2))
    def test_extra_fields(self):
        with self.assertRaises(ContractError):validate(dict(stop(),extra=True))
    def test_invalid_sample_cannot_be_numeric(self):
        t=telemetry();t['samples']['distance']['valid']=False;t['samples']['distance']['reason']='timeout'
        with self.assertRaises(ContractError):validate(t)
    def test_invalid_sample_null(self):
        t=telemetry();t['samples']['distance'].update(valid=False,reason='timeout',value=None);validate(t)
    def test_future_sample(self):
        t=telemetry();t['samples']['distance']['sample_ms']=1001
        with self.assertRaises(ContractError):validate(t)
    def test_float_counter(self):
        with self.assertRaises(ContractError):validate(command(seq=2.0))
    def test_boolean_counter(self):
        with self.assertRaises(ContractError):validate(command(seq=True))
    def test_ttl_bounds(self):
        for ttl in (0,301):
            with self.subTest(ttl=ttl),self.assertRaises(ContractError):validate(command(ttl_ms=ttl))
    def test_status_cannot_claim_motion_without_session(self):
        s=dict(v=1,type='status',device_id='rover01',boot_id='boot1',seq=3,uptime_ms=1000,command_id='c2',session_id=None,accepted=True,actual_action='FORWARD',motor_enabled=True,reason='ok')
        with self.assertRaises(ContractError):validate(s)
    def test_rejected_duplicate_can_report_prior_applied_state(self):
        s=dict(v=1,type="status",device_id="rover01",boot_id="boot1",seq=3,uptime_ms=1000,command_id="c2",session_id="s1",accepted=False,actual_action="FORWARD",motor_enabled=True,reason="old_input")
        validate(s)
    def test_wrong_units_or_missing_sensor(self):
        t=telemetry();t['samples']['motion']['value']['gyro_x_dps']=0
        with self.assertRaises(ContractError):validate(t)
        t=telemetry();del t['samples']['obstacle']
        with self.assertRaises(ContractError):validate(t)
    def test_topics_and_labels(self):
        topics=json.loads((ROOT/'shared/rover_v1/mqtt-topics.json').read_text())
        self.assertGreaterEqual(len(topics['topics']),3)
        self.assertTrue(all(t.startswith('rover/v1/') for t in topics['topics']))
        self.assertFalse(any('command' in t for t in topics['topics']))
        labels=json.loads((ROOT/'shared/rover_v1/classes.json').read_text())
        self.assertEqual(labels['labels'],['green_circle','red_triangle','blue_square','unknown'])

class GateTests(unittest.TestCase):
    def setUp(self): self.g=Gate('boot1');self.g.observe(telemetry(),1000)
    def arm(self): self.assertEqual(self.g.receive(command('arm',1),1000),'armed_no_motion')
    def drive(self): self.arm();self.assertEqual(self.g.receive(command(),1010),'accepted_reference_only')
    def test_boot_idle(self): self.assertEqual(self.g.action,'STOP');self.assertIsNone(self.g.session)
    def test_no_motion_before_arm(self): self.assertEqual(self.g.receive(command(),1000),'invalid_session');self.assertEqual(self.g.action,'STOP')
    def test_arm_no_motion(self): self.arm();self.assertEqual(self.g.action,'STOP')
    def test_drive_and_timeout(self):
        self.drive();self.g.observe(telemetry(2,1100),1100);self.g.tick(1310);self.assertEqual(self.g.action,'STOP');self.assertIsNone(self.g.session)
    def test_stale_sensor(self): self.drive();self.g.tick(1300);self.assertEqual(self.g.action,'STOP')
    def test_ir_immediate_stop(self):
        self.drive();t=telemetry(2,1020);t['samples']['obstacle']['value']=True;self.g.observe(t,1020);self.assertEqual(self.g.action,'STOP')
    def test_distance_stop(self):
        self.drive();t=telemetry(2,1020);t['samples']['distance']['value']=100;self.g.observe(t,1020);self.assertEqual(self.g.action,'STOP')
    def test_slope_stop(self):
        self.drive();t=telemetry(2,1020);t['samples']['motion']['value']['pitch_deg']=16;self.g.observe(t,1020);self.assertEqual(self.g.action,'STOP')
    def test_invalid_distance(self):
        self.drive();t=telemetry(2,1020);t['samples']['distance'].update(valid=False,value=None,reason='timeout');self.g.observe(t,1020);self.assertEqual(self.g.action,'STOP')
    def test_duplicate_not_renewed(self):
        self.drive();deadline=self.g.deadline;self.assertEqual(self.g.receive(command(),1100),'old_input');self.assertEqual(deadline,self.g.deadline)
    def test_wrong_boot(self): self.drive();self.g.receive(command(seq=3,boot_id='old'),1020);self.assertEqual(self.g.action,'STOP')
    def test_wrong_session(self): self.drive();self.g.receive(command(seq=3,session='wrong'),1020);self.assertEqual(self.g.action,'STOP')
    def test_stop_requires_no_session(self): self.drive();self.g.receive(stop(),1020);self.assertIsNone(self.g.session);self.assertEqual(self.g.action,'STOP')
    def test_stop_rejects_pre_stop_arm(self):
        self.drive();self.g.receive(stop(),1020);self.assertEqual(self.g.receive(command('arm',3,session='s2'),1030),'invalid_session')
    def test_new_session_requires_new_observation(self):
        self.drive();self.g.receive(stop(),1020);self.g.observe(telemetry(2,1030),1030)
        self.assertEqual(self.g.receive(command('arm',1,2,'s2'),1031),'armed_no_motion');self.assertEqual(self.g.action,'STOP')
    def test_old_session_not_reused(self):
        self.drive();self.g.receive(stop(),1020);self.g.observe(telemetry(2,1030),1030)
        self.assertEqual(self.g.receive(command('arm',1,2),1031),'invalid_session')
    def test_turn_and_reverse_locked(self):
        for action in ('LEFT','RIGHT','REVERSE'):
            with self.subTest(action=action):
                g=Gate('boot1');g.observe(telemetry(),1000);g.receive(command('arm',1),1000)
                self.assertEqual(g.receive(command(action=action),1010),'movement_not_permitted');self.assertEqual(g.action,'STOP')
    def test_excess_speed_locked(self): self.arm();self.assertEqual(self.g.receive(command(speed_pct=50),1010),'movement_not_permitted')
    def test_recent_not_only_latest(self):
        self.arm();self.g.observe(telemetry(2,1020),1020)
        self.assertEqual(self.g.receive(command(observed_seq=1),1021),'accepted_reference_only')
    def test_malformed_stops(self): self.drive();self.g.receive({'bad':True},1020);self.assertEqual(self.g.action,'STOP')
    def test_fresh_frame_stale_sample(self):
        self.drive();t=telemetry(2,1300);t['samples']['distance']['sample_ms']=1000;self.g.observe(t,1300);self.assertEqual(self.g.action,'STOP')
    def test_stale_observed_seq(self):
        self.drive();self.g.observe(telemetry(2,1200),1200);self.g.receive(command(seq=3,observed_seq=1),1300);self.assertEqual(self.g.action,'STOP')

if __name__=='__main__':unittest.main()
