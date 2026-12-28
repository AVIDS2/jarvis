"""Optional self-hosted installation. Does not require or write to an X3."""
import ipaddress
import json
import os
import subprocess
import sys

import continuity
import relay
from launch import STATE, physical_sources, vps_args

def install(address):
    target = 'root@' + str(ipaddress.IPv4Address(address))
    if not os.getenv('DEEPSEEK_API_KEY', '').strip():
        raise ValueError('Missing provider credential')
    STATE.mkdir(parents=True,exist_ok=True)
    config = STATE/'endpoints.json'
    settings = json.loads(config.read_text('utf-8-sig')) if config.exists() else {}
    if settings.get('vps') and settings['vps'] != target:
        raise ValueError('Another server is already paired')
    source = physical_sources(target)[0]
    subprocess.run(vps_args(source)+[target,'test "$(uname -m)" = x86_64 && test -d /run/systemd/system && command -v openssl && command -v curl'],
                   timeout=20,check=True)
    # Save one target before deployment. A retry must reuse the same admin and certificate.
    if not settings.get('vps'):
        settings['vps']=target
        stage=config.with_suffix('.provision')
        stage.write_text(json.dumps(settings),encoding='utf8')
        stage.replace(config)
    relay.deploy(target)
    continuity.deploy()
    with continuity.dial():
        print('Verified portable service. Restart the gateway in Device Center.')

if __name__=='__main__':
    install(sys.argv[1])
