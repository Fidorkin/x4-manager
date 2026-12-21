"""Small bounded progress protocol. Only fixed stage identifiers leave the API."""
import json
import os
import selectors
import subprocess
import time

STAGES = frozenset(('check','backup','archive_download_verify','archive_verify',
                    'switch_repositories','apt_plan','apt_apply','download','unpack',
                    'configure','remove','repair_config','start_service','verify'))
PREFIX = 'X4-PROGRESS '
MIME = 'application/x-ndjson'


def announce(stage):
    if stage in STAGES:
        print(PREFIX + stage, flush=True)


def consume(args, timeout, on_line, env=None, stderr=subprocess.STDOUT):
    """Read output as it arrives, with a deadline and bounded buffering."""
    deadline = time.monotonic() + timeout
    with subprocess.Popen(args, cwd='/', env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=stderr) as child:
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(child.stdout, selectors.EVENT_READ)
                pending = b''
                discard = False
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not selector.select(remaining):
                        raise subprocess.TimeoutExpired(args, timeout)
                    data = os.read(child.stdout.fileno(), 4096)
                    if not data:
                        if pending and not discard:
                            on_line(pending.decode('utf-8', 'replace'))
                        break
                    for part in data.splitlines(keepends=True):
                        # APT may use CR for terminal progress; both terminate a line.
                        terminated = part.endswith((b'\n', b'\r'))
                        if not discard:
                            pending += part.rstrip(b'\r\n')
                            if len(pending) > 8192:
                                pending = b''
                                discard = True
                        if terminated:
                            if not discard:
                                on_line(pending.decode('utf-8', 'replace'))
                            pending = b''
                            discard = False
            return child.wait(timeout=max(0.01, deadline-time.monotonic()))
        except BaseException:
            child.kill()
            child.wait()
            raise


def helper_stage(line, progress):
    if line.startswith(PREFIX):
        stage = line[len(PREFIX):]
        if stage in STAGES:
            progress(stage)


def respond(handler, operation):
    """Keep the original action lock; disconnects never cancel maintenance."""
    handler.send_response(200)
    handler.send_header('Content-Type', MIME + '; charset=utf-8')
    handler.send_header('Connection', 'close')
    handler._security_headers()
    handler.end_headers()
    handler.close_connection = True
    connected = True
    previous = None

    def send(record):
        nonlocal connected
        if connected:
            try:
                handler.wfile.write((json.dumps(record,separators=(',',':'))+'\n').encode())
                handler.wfile.flush()
            except OSError:
                connected = False

    def progress(stage):
        nonlocal previous
        if stage in STAGES and stage != previous:
            previous = stage
            send({'stage':stage})

    try:
        result = operation(progress)
    except Exception:
        result = {'ok':False,'reason':'operation_failed'}
    send({'result':result})
