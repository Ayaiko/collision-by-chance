#!/usr/bin/env python3
"""Raspberry Pi operator commands and read-only rover policy preview."""

import argparse
import json
import math
import sys
import time
import uuid
from pathlib import Path

import paho.mqtt.client as mqtt

CONFIG = Path.home() / '.config/rover-gateway/gateway.json'
COMMAND = 'rover/control/command'
STATUS = 'rover/control/status'
HEARTBEAT = 'rover/device/heartbeat'
INTENT = 'rover/preview/manual'
DISTANCE = 'rover/node/distance'
OBSTACLE = 'rover/node/obstacle'
SAMPLE_TTL_S = 0.30


class Link:
    def __init__(self, config, topics, on_message):
        self.topics = topics
        self.ready = False
        self.error = None
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                                  protocol=mqtt.MQTTv5, reconnect_on_failure=False)
        self.client.username_pw_set(config['username'], config['password'])
        self.client.on_connect = self.on_connect
        self.client.on_subscribe = self.on_subscribe
        self.client.on_message = on_message
        self.client.connect_timeout = 4
        self.client.connect(config['host'], config['port'], keepalive=10)

    def on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            self.error = f'MQTT login failed: {reason_code}'
        elif self.topics:
            client.subscribe([(topic, 1) for topic in self.topics])
        else:
            self.ready = True

    def on_subscribe(self, client, userdata, mid, reasons, properties):
        if not reasons or any(reason.is_failure for reason in reasons):
            self.error = f'MQTT subscribe failed: {reasons}'
        else:
            self.ready = True

    def step(self):
        result = self.client.loop(timeout=0.10)
        if self.error or result != mqtt.MQTT_ERR_SUCCESS:
            raise RuntimeError(self.error or mqtt.error_string(result))

    def wait(self, predicate, seconds):
        deadline = time.monotonic() + seconds
        while not predicate() and time.monotonic() < deadline:
            self.step()
        return predicate()

    def publish(self, topic, payload, timeout):
        result = []
        self.client.on_publish = lambda client, ud, mid, reason, props: result.append(reason)
        info = self.client.publish(topic, json.dumps(payload), qos=1, retain=False)
        if info.rc or not self.wait(lambda: result, timeout):
            raise RuntimeError('MQTT publish did not receive a broker acknowledgment')
        if result[0].is_failure:
            raise RuntimeError(f'Broker rejected publish: {result[0]}')
        return str(result[0])


def run(args, config):
    reply = None
    command_id = uuid.uuid4().hex
    samples = {}

    def on_message(client, userdata, message):
        nonlocal reply
        if message.retain:
            return
        try:
            payload = json.loads(message.payload)
        except (UnicodeDecodeError, ValueError):
            if message.topic in (DISTANCE, OBSTACLE):
                samples.pop(message.topic, None)
            return
        if not isinstance(payload, dict):
            if message.topic in (DISTANCE, OBSTACLE):
                samples.pop(message.topic, None)
            return
        if message.topic in (DISTANCE, OBSTACLE):
            previous = samples.get(message.topic)
            if previous and same_boot(previous[1], payload):
                if type(payload.get('seq')) is int and type(previous[1].get('seq')) is int:
                    if payload['seq'] <= previous[1]['seq']:
                        return
            samples[message.topic] = (time.monotonic(), payload)
        elif message.topic == STATUS and payload.get('command_id') == command_id:
            reply = payload
        elif message.topic == HEARTBEAT:
            reply = payload

    topics = {
        'ping': (STATUS,), 'stop': (STATUS,), 'status': (HEARTBEAT,),
        'intent': (), 'auto-preview': (DISTANCE, OBSTACLE),
    }[args.operation]
    link = Link(config, topics, on_message)
    try:
        if not link.wait(lambda: link.ready, 4):
            raise RuntimeError('MQTT connection or subscription timed out')
        if args.operation == 'auto-preview':
            previous = None
            deadline = time.monotonic() + args.timeout
            while time.monotonic() < deadline:
                link.step()
                state = preview(samples, time.monotonic(), args.minimum_mm)
                if state != previous:
                    print(state, flush=True)
                    previous = state
            return 0
        if args.operation == 'intent':
            now = time.time_ns() // 1_000_000
            reason = link.publish(INTENT, {
                'id': command_id, 'action': args.action, 'mode': 'manual',
                'issued_at_ms': now, 'expires_at_ms': now + 350,
            }, args.timeout)
            print(f'Broker accepted preview {args.action} ({reason}); topic={INTENT}')
            return 0
        if args.operation in ('ping', 'stop'):
            now = int(time.time())
            reason = link.publish(COMMAND, {
                'id': command_id, 'action': args.operation,
                'issued_at': now, 'expires_at': now + 10,
            }, args.timeout)
            print(f'Broker accepted {args.operation} ({reason}); id={command_id}', flush=True)
        if not link.wait(lambda: reply is not None, args.timeout):
            print('No fresh rover response.', file=sys.stderr)
            return 2
        print(json.dumps(reply, sort_keys=True))
        return 0 if args.operation == 'status' or reply.get('result') == 'ack_bench_only' else 3
    finally:
        link.client.disconnect()


def same_boot(left, right):
    return all(isinstance(left.get(key), str) and left[key] and left[key] == right.get(key)
               for key in ('node', 'boot'))


def preview(samples, now, minimum_mm):
    if any(topic not in samples or now - samples[topic][0] > SAMPLE_TTL_S
           for topic in (DISTANCE, OBSTACLE)):
        return 'STOP sensor_missing_or_stale'
    distance, obstacle = (samples[topic][1] for topic in (DISTANCE, OBSTACLE))
    if not same_boot(distance, obstacle):
        return 'STOP mismatched_node_or_boot'
    millimeters, detected = distance.get('value'), obstacle.get('value')
    if (distance.get('valid') is not True or obstacle.get('valid') is not True
            or type(millimeters) is not int or millimeters <= 0 or type(detected) is not bool):
        return 'STOP invalid_sensor'
    if detected or millimeters <= minimum_mm:
        return 'STOP obstacle'
    return 'PATH_CLEAR preview_only'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=CONFIG)
    parser.add_argument('--timeout', type=float, default=7)
    subcommands = parser.add_subparsers(dest='operation', required=True)
    for action in ('ping', 'stop', 'status'):
        subcommands.add_parser(action)
    intent = subcommands.add_parser('intent', help='publish a direction to a preview topic')
    intent.add_argument('action', choices=('forward', 'reverse', 'left', 'right'))
    auto = subcommands.add_parser('auto-preview', help='display read-only ToF + IR decisions')
    auto.add_argument('--minimum-mm', type=int, default=350)
    args = parser.parse_args()
    if not math.isfinite(args.timeout) or not 0 < args.timeout <= 300:
        parser.error('--timeout must be in (0, 300]')
    if args.operation == 'auto-preview' and args.minimum_mm <= 0:
        parser.error('--minimum-mm must be positive')
    try:
        return run(args, json.loads(args.config.read_text(encoding='utf-8')))
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        print(f'roverctl: {error}', file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == '__main__':
    sys.exit(main())
