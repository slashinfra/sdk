#!/usr/bin/env python3
"""Build standalone Rust CLI targets and write release files from their exact bytes."""
import argparse
import datetime
import gzip
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import tomllib

ROOT = pathlib.Path(__file__).resolve().parents[1]
TARGETS = {
    'darwin-arm64': 'aarch64-apple-darwin',
    'darwin-x64': 'x86_64-apple-darwin',
    'linux-arm64': 'aarch64-unknown-linux-gnu',
    'linux-x64': 'x86_64-unknown-linux-gnu',
}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--target', choices=TARGETS)
    parser.add_argument('--output', type=pathlib.Path, default=ROOT/'out')
    parser.add_argument('--source', default=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip())
    parser.add_argument('--assemble', action='store_true')
    arguments = parser.parse_args()
    output = arguments.output.resolve()
    output.mkdir(parents=True,exist_ok=True)
    version = tomllib.loads((ROOT/'Cargo.toml').read_text())['package']['version']
    rust = subprocess.check_output(['rustc','--version'],text=True).strip()
    if not rust.startswith('rustc 1.100.0 '): raise RuntimeError('release builds require Rust 1.100.0')
    if not arguments.assemble:
        for name,target in TARGETS.items():
            if arguments.target and arguments.target != name: continue
            environment = {**os.environ,'SI_SOURCE_SHA':arguments.source,'MACOSX_DEPLOYMENT_TARGET':'11.0', 'RUSTFLAGS':'--remap-path-prefix='+str(ROOT)+'=/source'}
            cargo_target = target+'.2.28' if name.startswith('linux') else target
            subprocess.run(['cargo','zigbuild' if name.startswith('linux') else 'build','--manifest-path',str(ROOT/'Cargo.toml'),'--locked','--release','--target',cargo_target],env=environment,check=True)
            shutil.copy2(ROOT/'target'/target/'release/si',output/('si-'+name))
    selected = [arguments.target] if arguments.target and not arguments.assemble else list(TARGETS)
    targets = {}
    for name in selected:
        path = output/('si-'+name)
        data = path.read_bytes()
        targets[name] = {'path':'cli/v'+version+'/'+path.name,'size':len(data),'sha256':hashlib.sha256(data).hexdigest(), 'minimum': {'os':'macOS 11.0' if name.startswith('darwin') else 'Linux', 'libc':None if name.startswith('darwin') else 'glibc 2.28', 'kernel':None if name.startswith('darwin') else ('4.1' if name.endswith('arm64') else '3.2'), 'cpu':'ARMv8-A' if name.endswith('arm64') else 'x86-64 baseline', 'launch_validation':'required before public launch'}}
    source_time = subprocess.check_output(['git','show','-s','--format=%cI',arguments.source],cwd=ROOT,text=True).strip()
    release_time = datetime.datetime.fromisoformat(source_time).astimezone(datetime.timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
    manifest = {'schema_version':1,'version':version,'source_commit':arguments.source,'rust_version':rust,'release_time':release_time,'targets':targets}
    (output/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    # The installer downloads the gzip copy (a third of the bytes) and `si update` the plain binary; mtime 0 keeps the copy reproducible.
    compressed = {}
    for name in selected:
        data = gzip.compress((output/('si-'+name)).read_bytes(),compresslevel=9,mtime=0)
        (output/('si-'+name+'.gz')).write_bytes(data)
        compressed[name] = hashlib.sha256(data).hexdigest()
    (output/'checksums.txt').write_text(''.join(target['sha256']+'  si-'+name+'\n'+compressed[name]+'  si-'+name+'.gz\n' for name,target in targets.items()))
    (output/'changelog.md').write_text(changelog_section(version))

def changelog_section(version):
    lines = (ROOT/'CHANGELOG.md').read_text().splitlines(keepends=True)
    heading = '## '+version
    linked = re.compile(r'## \['+re.escape(version)+r'\]\([^)]+\)(?: \([^)]+\))?$')
    start = next((index for index,line in enumerate(lines)
        if line.rstrip() == heading or linked.match(line.rstrip())), None)
    if start is None: raise RuntimeError('CHANGELOG.md has no '+heading+' section')
    end = next((index for index in range(start+1,len(lines)) if lines[index].startswith('## ')), len(lines))
    # release-please links the heading; `si update` prints the notes without it, so keep the plain one.
    notes = ''.join(lines[start+1:end]).rstrip('\n')
    return heading+'\n'+(notes+'\n' if notes else '')

if __name__ == '__main__': main()
