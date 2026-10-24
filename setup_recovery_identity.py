"""Explicit NEW recovery identity on removable USB. Never print a secret key."""
import argparse
import ctypes
import json
import os
from pathlib import Path
import subprocess

import recovery_kit as kit
from recovery_vault import load_tool, _recipient
from server_backup import sha256, _new_json


def removable(path):
    path = kit.absolute(path)
    if os.name != 'nt' or ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) != 2:
        raise ValueError('Explicit removable USB storage required')
    return path


def create(tool, usb_directory, public_directory, *, usb_check=removable, acl_check=kit._default_acl):
    for key in ('age', 'keygen'):
        if sha256(tool[key+'_exe']) != tool[key+'_sha256']: raise ValueError('Reviewed helper changed')
    usb_directory = kit.absolute(usb_directory)
    usb_check(usb_directory)
    public_directory = kit.absolute(public_directory)
    if (usb_directory.anchor == public_directory.anchor or usb_directory.exists() or public_directory.exists()
            or not usb_directory.parent.is_dir() or not public_directory.parent.is_dir()):
        raise ValueError('NEW separate USB and protected public directories required')
    acl_check(public_directory.parent)
    usb_directory.mkdir(); public_directory.mkdir()
    private = usb_directory/'chronos-recovery-identity.txt'
    public = public_directory/'recipient.txt'
    # keygen writes the secret straight to USB, never stdout/local temp/env/argv.
    for arguments, destination in ((['-o',str(private)], None), (['-y',str(private)], public)):
        with (destination.open('xb') if destination else open(os.devnull,'wb')) as output:
            result = subprocess.run([tool['keygen_exe'],*arguments],stdin=subprocess.DEVNULL,stdout=output,
                                    stderr=subprocess.DEVNULL,timeout=30,check=False,
                                    creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if result.returncode: raise ValueError('USB identity provisioning failed; preserve partial outputs')
    _, checksum = _recipient(public)
    if sha256(tool['keygen_exe']) != tool['keygen_sha256']: raise ValueError('Key helper changed')
    proof = {'contract':'chronos.usb_recovery_identity.v1','recipient_sha256':checksum,
             'private_key_on_usb':True,'private_key_copied_to_server':False,
             'physical_offline_separation_confirmed':False,'key_loss_means_unrecoverable':True}
    _new_json(public_directory/'identity-proof.json',proof)
    return proof


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tool',type=Path,required=True)
    parser.add_argument('--usb-directory',type=Path,required=True)
    parser.add_argument('--public-directory',type=Path,required=True)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args(argv)
    try:
        tool=load_tool(args.tool)
        result=(create(tool,args.usb_directory,args.public_directory) if args.apply else
                {'plan':'NEW identity on removable USB; public recipient only on server','executed':False})
        print(json.dumps(result));return 0
    except Exception:
        print(json.dumps({'ok':False,'reason':'USB_IDENTITY_SETUP_FAILED'}));return 1


if __name__=='__main__':raise SystemExit(main())
