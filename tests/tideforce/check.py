"""Compare Tidal Latch box and joint dynamics on three hosts."""
import argparse
import ctypes as C
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def build(folder):
    folder.mkdir(parents=True, exist_ok=True)
    blood = os.environ.get("BLOOD", "blood")
    if os.sep in blood:
        blood = str(Path(blood).resolve())
    release = re.search(r'toolchain:\s*"([^"]+)"', (ROOT / "workspace.blood").read_text())[1]
    with tempfile.TemporaryDirectory() as temp:
        workspace = Path(temp)
        (workspace / "workspace.blood").write_text(
            'Workspace { members: ["engine", "play", "tideforce", "testtide"], toolchain: "' + release + '" }\n')
        for target, source in (("engine", ROOT / "engine"), ("play", ROOT / "play"), ("tideforce", ROOT / "tideforce"), ("testtide", HERE)):
            (workspace / target).mkdir()
            for file in source.glob("*.blood"):
                shutil.copyfile(file, workspace / target / file.name)
        for output, flags in (("testtide.so", []), ("testtide.wasm", ["--target", "wasm32-unknown-unknown"])):
            subprocess.run([blood, "build", "testtide", *flags, "--release", "--emit", "cdylib", "-o", output],
                           cwd=workspace, check=True, timeout=150)
            shutil.copyfile(workspace / output, folder / output)


FRAME=1248
SNAP=7320
BYTES=FRAME*8
# Strength, gate intervals, manual release, phase, mooring break, checkpoints.
ROUTES=[
    (6,[(720,2)],0,2,0,[0,12,155,440,720]),
    (6,[(720,1)],0,4,73,[72,73,74]),
    (6,[(720,3)],0,4,58,[57,58]),
    (8,[(720,3)],0,3,0,[130]),
    (6,[(720,2)],100,5,100,[99,100]),
    (6,[],0,3,0,[350]),
    (6,[(180,2)],0,3,0,[180,360]),
    (6,[(360,2)],0,2,0,[361]),
]


class Game:
    def __init__(self,folder,strength):
        api=self.api=C.CDLL(str((folder/'testtide.so').resolve()))
        p=C.c_void_p
        u=C.c_uint32
        for k,args in dict(reset=[p,C.c_double],step=[p,u,u],read=[p,p,C.c_size_t],
                           save=[p,p,C.c_size_t],restore=[p,p,C.c_size_t]).items():
            getattr(api,'px_tide_'+k).argtypes=args
        self.size=api.px_tide_size()
        assert 0<self.size<262144
        self.s=C.create_string_buffer(self.size)
        assert api.px_tide_reset(self.s,strength)

    def save(self):
        data=C.create_string_buffer(SNAP)
        assert self.api.px_tide_save(self.s,data,SNAP)==SNAP
        return bytes(data)

    def resume(self,data):
        api=self.api
        assert not api.px_tide_restore(self.s,data,SNAP-1)
        assert not api.px_tide_save(self.s,C.create_string_buffer(SNAP),SNAP-1)
        assert not api.px_tide_read(self.s,(C.c_double*FRAME)(),FRAME-1)
        assert not api.px_tide_reset(self.s,0)
        assert not api.px_tide_step(self.s,4,0)
        assert not api.px_tide_step(self.s,1,2)
        for i in [0,16,736,7319]:
            bad=bytearray(data)
            bad[i]^=1
            assert not api.px_tide_restore(self.s,bytes(bad),SNAP)
        for i in [4,16,736]:
            bad=bytearray(data)
            bad[i]^=1
            bad[-32:]=sha256(bad[:-32]).digest()
            assert not api.px_tide_restore(self.s,bytes(bad),SNAP)
        assert self.save()==data
        fresh=C.create_string_buffer(self.size)
        assert api.px_tide_restore(fresh,data,SNAP)
        self.s=fresh
        assert self.save()==data


def check(folder):
    runs=[]
    volume=momentum=gap=correction=contacts=patches=0
    snapshots=0
    for index,(strength,schedule,release,phase,broke,restores) in enumerate(ROUTES):
        game=Game(folder,strength)
        replay=Game(folder,strength)
        trace=bytearray()
        saves=bytearray()
        peak=drift=0.0
        for tick in range(721):
            if tick:
                cmd=next((gate for end,gate in schedule if tick<=end),0)
                assert game.api.px_tide_step(game.s,cmd,int(tick==release))
                assert replay.api.px_tide_step(replay.s,cmd,int(tick==release))
            if tick in restores:
                data=game.save()
                assert data==replay.save()
                game.resume(data)
                saves.extend(data)
                snapshots+=1
            f=(C.c_double*FRAME)()
            other=(C.c_double*FRAME)()
            assert game.api.px_tide_read(game.s,f,FRAME)==FRAME
            assert replay.api.px_tide_read(replay.s,other,FRAME)==FRAME
            assert bytes(f)==bytes(other),(index,tick)
            assert all(math.isfinite(x) for x in f)
            assert f[0]==tick and f[18]==(broke if tick>=broke else 0)
            assert f[19]==bool(release and tick>=release)
            assert f[21]==0 and f[55]==0 and f[32]<=64 and f[33]<=f[32]
            assert f[7]<=12.000001 and f[9]<=25 and f[10]==0
            volume=max(volume,abs(f[5]),abs(f[4]-29.5))
            momentum=max(momentum,abs(f[39]+f[41]),abs(f[40]+f[42]))
            gap=max(gap,f[30],f[29] if not f[18] else 0)
            correction=max(correction,f[38])
            contacts=max(contacts,f[32])
            patches=max(patches,f[33])
            peak=max(peak,f[17])
            drift=max(drift,abs(f[39]),abs(f[40]))
            assert abs(sum(f[132::7])-f[45]-f[46])<1e-11
            assert abs(sum(f[133::7])-f[41])<1e-11 and abs(sum(f[134::7])-f[42])<1e-11
            trace.extend(bytes(f))
        assert f[28]==phase and bool(f[27])==(f[26]<=f[25])
        assert not game.api.px_tide_step(game.s,0,0)
        assert abs(f[26]-math.hypot(f[75]-4.78,f[77]-2.25))<1e-13
        if schedule:assert drift>.1
        else:assert drift<1e-9
        trace.extend(saves)
        (folder/f'run-{index}.bin').write_bytes(trace)
        runs.append(dict(strength=strength,schedule=schedule,phase=phase,release=release,rupture=broke,
                         offset=f[26],peak_impulse=peak,max_exchange=drift,restores=restores,
                         trace=sha256(trace).hexdigest()))
    assert volume<1e-10 and momentum<1e-10 and correction<=0.00025 and gap<1e-10
    (folder/'routes.json').write_text(json.dumps(ROUTES))
    subprocess.run(['node',str(HERE/'check.cjs'),str(folder)],check=True,timeout=240)
    report=dict(hosts=['native','Node','offline Chrome'],samples=721*len(ROUTES),snapshots=snapshots,
                max_volume_error_m3=volume,max_exchange_error_ns=momentum,max_gap_m=gap,
                max_correction_m=correction,max_candidates=contacts,max_wet_patches=patches,runs=runs)
    (folder/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='runs'}))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--build-only',action='store_true')
    args=parser.parse_args()
    args.folder.mkdir()
    build(args.folder)
    if not args.build_only:
        check(args.folder)
