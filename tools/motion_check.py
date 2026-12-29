"""Compare matched High Cinematic replay crops on a POSIX development host.

  python3 -I -B tools/motion_check.py projects/tug --output bin/tug-check
  python3 -I -B tools/motion_check.py projects/tug --baseline ../old/bin/parallax \
      --start 45 --count 12 --crop 640,380,320,240 --output bin/tug-pair
  python3 -I -B tools/motion_check.py --self-test

The baseline needs its own ../shaders relative to the binary. Each replay
runs to completion. Only the selected RGB crops survive. PNG panels follow
the report's left-to-right order. Pixel changes include motion, lighting,
AA and jitter. Treat the spatial pass as another view of the same motion.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import struct
import subprocess
import sys
import tempfile
import time
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from project_mcp import Project, check, dependencies, runtime_env

WIDTH, HEIGHT = 1600, 900
INTRO, END, LIMIT = 90, 45, 3600
FINISH = r"^Course complete \| (\d+)/(\d+) \| (\d+) points \| (\d+) ticks$"


def crop(frame, box):
    """Native RGBA is bottom up. Use top left coordinates and discard alpha."""
    x, y, w, h = box
    data = bytearray()
    for row in range(HEIGHT - 1 - y, HEIGHT - 1 - y - h, -1):
        start = 4 * (row * WIDTH + x)
        data.extend(frame[start:start + 4*w])
    del data[3::4]
    return data


def panels(images, width, height):
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))

    header = struct.pack('>IIBBBBB', width * len(images), height, 8, 2, 0, 0, 0)
    rows = bytearray()
    for start in range(0, height * width * 3, width * 3):
        rows.append(0)
        for image in images:
            rows.extend(image[start:start + width*3])
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) +
            chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))


def completion(log, frames, temporal):
    matches = re.findall(FINISH, log, re.MULTILINE)
    check(len(matches) == 1, 'Missing or ambiguous replay completion')
    done, total, points, ticks = map(int, matches[0])
    check(done == total > 0 and ticks > 0, 'Incomplete course')
    # Match studio.blood's floor(frame * 1e9 / 30) endpoints, then the
    # 120 Hz integer clock. Frame 311 ends at tick 1243, not 1244.
    finish_ns = (ticks * 1_000_000_000 + 119) // 120
    gameplay = (finish_ns * 30 + 999_999_999) // 1_000_000_000
    check(frames == INTRO + gameplay + END,
          f'Film length {frames} disagrees with {ticks} ticks ({gameplay} gameplay frames)')
    mode = 'off' if temporal == 'off' else '8-phase'
    check(f'High | temporal {mode} |' in log, f'Expected High Cinematic temporal {mode}')
    return dict(frames=frames, completed=done, points=points, ticks=ticks)


def stream(process, args):
    # Drain stderr independently. No unbounded communicate() on multi-GiB films.
    raw = memoryview(bytearray(WIDTH * HEIGHT * 4))
    frames = used = 0
    samples, log = [], bytearray()
    deadline = time.monotonic() + 300
    with selectors.DefaultSelector() as poll:
        poll.register(process.stdout, selectors.EVENT_READ)
        poll.register(process.stderr, selectors.EVENT_READ)
        while poll.get_map():
            events = poll.select(deadline - time.monotonic())
            check(events and time.monotonic() < deadline, 'Replay timed out')
            for key, _ in events:
                if key.fileobj is process.stderr:
                    text = os.read(key.fd, 65536)
                    if not text:
                        poll.unregister(key.fd)
                    log.extend(text)
                    check(len(log) <= 65536, 'Excessive replay diagnostics')
                    continue
                size = os.readv(key.fd, [raw[used:]])
                if not size:
                    poll.unregister(key.fd)
                    continue
                used += size
                if used == len(raw):
                    if args.start <= frames - INTRO < args.start + args.count:
                        samples.append(crop(raw, args.crop))
                    frames += 1
                    check(frames <= INTRO + LIMIT + END, 'Excessive film length')
                    used = 0
    text = log.decode(errors='replace')
    check(process.wait(timeout=10) == 0, 'Replay failed\n' + text[-900:])
    check(not used, 'Truncated RGBA frame')
    check(args.start + args.count <= frames - INTRO - END, 'Crop range exceeds gameplay')
    return samples, frames, text


def capture(exe, mode, project, args):
    command = [exe.resolve(strict=True), '--' + project.doc['play'] + '-replay', project.root,
               '--quality', 'high', '--look', 'cinematic', '--temporal', mode, '--film']
    with subprocess.Popen(command, env=runtime_env(), stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0) as proc:
        try:
            samples, frames, log = stream(proc, args)
        finally:
            if proc.poll() is None:
                proc.kill()
    info = completion(log, frames, mode)
    check(Project(project.root).revision == project.revision, 'Replay mutated the staged project')
    return samples, info, log


def delta(a, b):
    return round(sum(abs(x-y) for x, y in zip(a, b, strict=True)) / len(a), 4)


def compare(args):
    x, y, w, h = args.crop
    check(0 <= x < x+w <= WIDTH and 0 <= y < y+h <= HEIGHT, 'Crop outside 1600x900')
    check(0 <= args.start < LIMIT and 1 <= args.count <= 30 and args.count*w*h <= 3_000_000,
          'Select 1–30 gameplay frames totaling at most 3 million pixels per run')
    source = Project(args.project.resolve(strict=True))
    game = source.doc.get('play')
    check(game in ('salvage', 'circuit', 'tempest'), 'Use a Salvage, Circuit or Tempest project')
    if args.output:
        args.output.mkdir(mode=0o700)
    runs = [('off', args.exe, 'off'), ('current', args.exe, 'on')]
    if args.baseline:
        runs.append(('baseline', args.baseline, 'on'))
    report = dict(game=game, world=source.doc.get('world'), crop=args.crop, start=args.start,
                  count=args.count, panels=[], runs={}, units='mean absolute RGB channel difference (0–255)',
                  interpretation='Visible differences only. Includes motion, jitter, shading and AA.')
    samples = {}
    with tempfile.TemporaryDirectory(prefix='motion-') as scratch:
        staged = Path(scratch) / 'project'
        source.stage(staged)
        check(Project(source.root).revision == source.revision, 'Project changed during staging')
        project = Project(staged)
        report['inputs_sha256'] = hashlib.sha256(project.raw + dependencies(project).encode()).hexdigest()
        for label, exe, mode in runs:
            images, info, log = capture(exe, mode, project, args)
            check(report.setdefault('completion', info) == info, 'Replay outcome or ticks changed')
            samples[label] = images
            report['panels'].append(label)
            report['runs'][label] = dict(
                renderer=next((line for line in log.splitlines() if line.startswith('GL ')), ''),
                temporal=mode, ticks=info['ticks'],
                consecutive=[delta(a, b) for a, b in zip(images, images[1:])],
                versus_off=[delta(a, b) for a, b in zip(images, samples['off'])] if label != 'off' else [])
            print(f"{label} completed in {info['ticks']} ticks, {info['frames']} frames", file=sys.stderr)
    if args.baseline:
        report['current_vs_baseline'] = [delta(a, b) for a, b in zip(samples['current'], samples['baseline'])]
    result = json.dumps(report, indent=2) + '\n'
    if args.output:
        for i, images in enumerate(zip(*samples.values(), strict=True), args.start):
            with (args.output / f'frame-{i:04}.png').open('xb') as out:
                out.write(panels(images, w, h))
        with (args.output / 'report.json').open('x') as out:
            out.write(result)
    print(result, end='')


def self_test():
    frame = bytearray(WIDTH * HEIGHT * 4)
    row = (HEIGHT - 1) * WIDTH * 4
    frame[row:row+4] = bytes([3, 2, 1, 99])
    check(crop(frame, (0, 0, 1, 2)) == bytes([3, 2, 1, 0, 0, 0]), 'Crop orientation')
    log = 'High | temporal 8-phase | mist 35\nCourse complete | 2/2 | 500 points | 2441 ticks\n'
    check(completion(log, 746, 'on')['ticks'] == 2441, 'Completion')
    circuit = log.replace('2441', '1244')
    check(completion(circuit, 447, 'on')['ticks'] == 1244, 'Circuit rounded frame')
    check(completion(log.replace('2441', '4068'), 1152, 'on')['ticks'] == 4068, 'Tempest exact frame')
    for text, count in [(circuit, 446), ('', 746), (log + log, 746), (log, 745), (log.replace('2/2', '1/2'), 746),
                        (log.replace('8-phase', 'off'), 746)]:
        try:
            completion(text, count, 'on')
        except ValueError:
            continue
        raise AssertionError('Invalid replay accepted')
    print('Motion crop, completion, truncation and temporal fallback checks passed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('project', nargs='?', type=Path)
    parser.add_argument('--exe', type=Path, default=ROOT / 'bin/parallax')
    parser.add_argument('--baseline', type=Path)
    parser.add_argument('--output', type=Path, help='New directory for PNG panels and report.json')
    parser.add_argument('--start', type=int, default=30, help='First gameplay frame, zero-based at 30 fps')
    parser.add_argument('--count', type=int, default=8)
    parser.add_argument('--crop', default='640,380,320,240', help='X,Y,WIDTH,HEIGHT from top left')
    parser.add_argument('--self-test', action='store_true')
    args = parser.parse_args()
    if args.self_test:
        self_test()
    elif not args.project:
        parser.error('supply a project directory or --self-test')
    else:
        try:
            args.crop = list(map(int, args.crop.split(',')))
            compare(args)
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            parser.exit(1, f'Motion check failed. {exc}\n')
