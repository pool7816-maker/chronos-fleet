"""Protected local credential boundaries, using synthetic values only."""
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import traceback

import pytest

import broker_credentials as credentials


SYNTHETIC = {"meritz": {"client_id": "SYNTHETIC_MERITZ_ID", "client_secret": "SYNTHETIC_MERITZ_SECRET"},
             "toss": {"client_id": "SYNTHETIC_TOSS_ID", "client_secret": "SYNTHETIC_TOSS_SECRET"}}
STAMP = "2026-11-06T01:02:03+00:00"


def acl_entries(directory=False):
    flags = 3 if directory else 0
    return [(credentials.SYSTEM_SID, 0, flags, credentials.FULL_CONTROL),
            (credentials.ADMINISTRATORS_SID, 0, flags, credentials.FULL_CONTROL),
            (credentials.LOCAL_SERVICE_SID, 0, flags, credentials.READ_AND_EXECUTE | credentials.SYNCHRONIZE)]


@pytest.mark.parametrize("owner,protected,mutation", [
    (credentials.LOCAL_SERVICE_SID, True, None),
    ("S-1-5-21-1-2-3-1001", True, None),
    (credentials.ADMINISTRATORS_SID, False, None),
    (credentials.ADMINISTRATORS_SID, True, "service_write"),
    (credentials.ADMINISTRATORS_SID, True, "admin_read"),
    (credentials.ADMINISTRATORS_SID, True, "system_read"),
    (credentials.ADMINISTRATORS_SID, True, "inherited"),
    (credentials.ADMINISTRATORS_SID, True, "deny"),
    (credentials.ADMINISTRATORS_SID, True, "extra"),
])
def test_acl_owner_rights_and_inheritance_drift_fail_closed(owner, protected, mutation):
    aces = acl_entries()
    if mutation == "service_write": aces[2] = (*aces[2][:3], credentials.FULL_CONTROL)
    elif mutation == "admin_read": aces[1] = (*aces[1][:3], credentials.READ_AND_EXECUTE)
    elif mutation == "system_read": aces[0] = (*aces[0][:3], credentials.READ_AND_EXECUTE)
    elif mutation == "inherited": aces[2] = (aces[2][0], 0, 0x10, aces[2][3])
    elif mutation == "deny": aces[2] = (aces[2][0], 1, 0, aces[2][3])
    elif mutation == "extra": aces.append(("S-1-5-32-545", 0, 0, credentials.READ_AND_EXECUTE))
    with pytest.raises(credentials.CredentialError, match="PRIVATE_ACL_REQUIRED"):
        credentials._validate_acl(owner=owner, protected=protected, aces=aces, directory=False)


@pytest.mark.parametrize("directory", [True, False])
def test_exact_acl_contract_is_accepted(directory):
    credentials._validate_acl(owner=credentials.ADMINISTRATORS_SID, protected=True,
                              aces=acl_entries(directory), directory=directory)


def envelope():
    return credentials.make_envelope(SYNTHETIC, protector=lambda _: b"SYNTHETIC_CIPHER" * 4, created_at=STAMP)


@pytest.fixture
def protected_path(tmp_path, monkeypatch):
    directory = tmp_path / "synthetic-credentials"
    directory.mkdir()
    monkeypatch.setattr(credentials, "CREDENTIAL_DIRECTORY", directory)
    path = credentials.credential_path()
    path.write_text(json.dumps(envelope()), encoding="utf-8")
    return path


def plain():
    return json.dumps(SYNTHETIC).encode("ascii")


def test_envelope_contains_ciphertext_and_reissue_boundary_only():
    value = envelope()
    serialized = json.dumps(value)
    assert value["recovery"] == credentials.RECOVERY
    assert value["machine_bound"] is True
    for broker in SYNTHETIC.values():
        assert all(secret not in serialized for secret in broker.values())


@pytest.mark.parametrize("bad", ["short", "leading SPACE", "\tSYNTHETIC", "SYNTHETIC\n", "한글SYNTHETIC", "SYNTHETIC\x00", "A" * 513])
def test_invalid_key_is_rejected_without_echo(bad):
    value = {key: dict(row) for key, row in SYNTHETIC.items()}
    value["meritz"]["client_id"] = bad
    with pytest.raises(credentials.CredentialError) as caught:
        credentials.validate_credentials(value)
    assert str(caught.value) == "BROKER_CREDENTIAL_FORMAT"


def test_unknown_broker_or_extra_secret_fields_are_rejected():
    with pytest.raises(credentials.CredentialError, match="FIELDS"):
        credentials.validate_credentials({**SYNTHETIC, "other": SYNTHETIC["toss"]})
    with pytest.raises(credentials.CredentialError, match="FIELDS"):
        credentials.validate_credentials({**SYNTHETIC, "toss": {**SYNTHETIC["toss"], "token": "synthetic"}})


def test_load_checks_directory_and_file_before_decrypt(protected_path):
    calls = []
    actual = credentials.load(protected_path, acl_check=lambda p: calls.append(p),
                              unprotector=lambda _: plain())
    assert actual == SYNTHETIC
    assert calls == [protected_path.parent, protected_path]


def test_inspection_never_decrypts_or_returns_ciphertext(protected_path, monkeypatch):
    monkeypatch.setattr(credentials, "_dpapi_unprotect", lambda _: pytest.fail("must not decrypt"))
    actual = credentials.inspect(protected_path, acl_check=lambda _: None)
    assert "ciphertext_b64" not in actual
    assert actual["recovery"]["other_machine_restore_verified"] is False


def test_failed_acl_stops_before_decrypt_and_hides_cause(protected_path):
    def denied(_):
        raise ValueError(SYNTHETIC["toss"]["client_secret"])
    with pytest.raises(credentials.CredentialError) as caught:
        credentials.load(protected_path, acl_check=denied, unprotector=lambda _: pytest.fail("must not decrypt"))
    formatted = "".join(traceback.format_exception(caught.type, caught.value, caught.tb))
    assert "SYNTHETIC_TOSS_SECRET" not in formatted
    assert str(caught.value) == "BROKER_CREDENTIAL_LOAD_FAILED"


def test_outside_filename_relative_and_parent_alias_fail_before_read(protected_path):
    for path in (protected_path.with_name("other.json"), Path("credentials.dpapi.json"),
                 protected_path.parent / ".." / protected_path.parent.name / protected_path.name):
        with pytest.raises(credentials.CredentialError, match="FIXED_PATH"):
            credentials.load(path, acl_check=lambda _: pytest.fail("must not check outside ACL"))


def test_corrupt_or_duplicated_envelope_never_decrypts(protected_path):
    for raw in ('{"contract":"x","contract":"y"}', json.dumps({**envelope(), "machine_bound": False}),
                json.dumps({**envelope(), "ciphertext_b64": "not base64"}), "{" + " " * credentials.MAX_FILE_BYTES):
        protected_path.write_text(raw, encoding="utf-8")
        with pytest.raises(credentials.CredentialError):
            credentials.load(protected_path, acl_check=lambda _: None,
                             unprotector=lambda _: pytest.fail("must not decrypt"))


def test_decrypt_failure_and_invalid_plaintext_do_not_echo(protected_path):
    secret = SYNTHETIC["meritz"]["client_secret"]
    def failed(_):
        raise RuntimeError(secret)
    with pytest.raises(credentials.CredentialError) as caught:
        credentials.load(protected_path, acl_check=lambda _: None, unprotector=failed)
    assert secret not in "".join(traceback.format_exception(caught.type, caught.value, caught.tb))
    with pytest.raises(credentials.CredentialError, match="DUPLICATE_FIELD"):
        credentials.load(protected_path, acl_check=lambda _: None,
                         unprotector=lambda _: b'{"meritz":{},"meritz":{}}')


def test_protect_failure_does_not_expose_raw_input():
    seen = []
    def failed(raw):
        seen.append(raw)
        raise RuntimeError(bytes(raw).decode())
    with pytest.raises(credentials.CredentialError) as caught:
        credentials.make_envelope(SYNTHETIC, protector=failed)
    assert seen[0] == bytearray(len(seen[0]))
    assert SYNTHETIC["meritz"]["client_secret"] not in "".join(traceback.format_exception(caught.type, caught.value, caught.tb))


@pytest.mark.skipif(os.name != "nt", reason="Windows DPAPI only")
def test_real_machine_dpapi_synthetic_roundtrip_without_operating_path(protected_path):
    value = credentials.make_envelope(SYNTHETIC, created_at=STAMP)
    protected_path.write_text(json.dumps(value), encoding="utf-8")
    assert credentials.load(protected_path, acl_check=lambda _: None) == SYNTHETIC
    corrupted = bytearray(base64.b64decode(value["ciphertext_b64"]))
    corrupted[-1] ^= 0x80
    value["ciphertext_b64"] = base64.b64encode(corrupted).decode()
    protected_path.write_text(json.dumps(value), encoding="utf-8")
    with pytest.raises(credentials.CredentialError, match="DECRYPT_FAILED"):
        credentials.load(protected_path, acl_check=lambda _: None)


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell parser only")
def test_native_ui_parses_without_starting_ui_or_touching_credentials():
    script = Path(__file__).resolve().parents[1] / "setup_broker_credentials.ps1"
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    literal = str(script).replace("'", "''")
    command = "$t=$null;$e=$null;[void][Management.Automation.Language.Parser]::ParseFile('" + literal + "',[ref]$t,[ref]$e);if($e.Count){exit 1}"
    result = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command", command],
                            capture_output=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
    assert result.returncode == 0


@pytest.mark.skipif(os.name != "nt", reason="Native DPAPI interoperability only")
def test_native_ui_cipher_can_be_loaded_by_python(protected_path):
    script = Path(__file__).resolve().parents[1] / "setup_broker_credentials.ps1"
    source = script.read_text(encoding="utf-8-sig")
    native = re.search(r"Add-Type -TypeDefinition @'\r?\n(.*?)\r?\n'@", source, re.S).group(1)
    encoded = base64.b64encode(plain()).decode("ascii")
    command = ("Add-Type -TypeDefinition @'\n" + native + "\n'@\n"
               "$p=[Convert]::FromBase64String('" + encoded + "');"
               "$c=[ChronosBrokerDpapi]::Protect($p,'" + credentials.CONTRACT + "');"
               "[Array]::Clear($p,0,$p.Length);[Console]::Out.Write([Convert]::ToBase64String($c))")
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command", command],
                            capture_output=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
    assert result.returncode == 0
    value = envelope()
    value["ciphertext_b64"] = result.stdout.decode("ascii")
    protected_path.write_text(json.dumps(value), encoding="utf-8")
    assert credentials.load(protected_path, acl_check=lambda _: None) == SYNTHETIC


@pytest.mark.skipif(os.name != "nt", reason="Native ACL contract only")
def test_native_acl_protects_synthetic_directory_and_file(protected_path):
    script = Path(__file__).resolve().parents[1] / "setup_broker_credentials.ps1"
    source = script.read_text(encoding="utf-8-sig")
    functions = source[source.index("function Assert-NoLinkedPath"):source.index("\ntry {")]
    directory = str(protected_path.parent).replace("'", "''")
    path = str(protected_path).replace("'", "''")
    command = ("$ErrorActionPreference='Stop';$env:PSModulePath=Join-Path $env:SystemRoot 'System32/WindowsPowerShell/v1.0/Modules';"
               "$allowedSids=@('S-1-5-18','S-1-5-32-544','S-1-5-19');\n"
               + functions + "\nSet-NewPrivateAcl '" + directory + "' $true;Set-NewPrivateAcl '" + path + "' $false")
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command", command],
                            capture_output=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
    assert result.returncode == 0
    from setup_drive_credentials import private_directory
    private_directory(protected_path.parent)
    private_directory(protected_path)
    # The loader checks these real ACLs before the synthetic injected decrypt.
    assert credentials.load(protected_path, unprotector=lambda _: plain()) == SYNTHETIC
    drift = ("$ErrorActionPreference='Stop';$env:PSModulePath=Join-Path $env:SystemRoot 'System32/WindowsPowerShell/v1.0/Modules';"
             "$allowedSids=@('S-1-5-18','S-1-5-32-544','S-1-5-19');\n" + functions +
             "\n$a=Get-Acl -LiteralPath '" + directory + "';"
             "$sid=New-Object Security.Principal.SecurityIdentifier('S-1-5-19');"
             "$rule=New-Object Security.AccessControl.FileSystemAccessRule($sid,'FullControl','ContainerInherit,ObjectInherit','None','Allow');"
             "$a.SetAccessRule($rule);Set-Acl -LiteralPath '" + directory + "' -AclObject $a;"
             "$rejected=$false;try{Assert-PrivateAcl '" + directory + "'}catch{$rejected=$true};if(-not $rejected){exit 1}")
    result = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command", drift],
                            capture_output=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
    assert result.returncode == 0
    with pytest.raises(credentials.CredentialError, match="PRIVATE_ACL_REQUIRED"):
        credentials.load(protected_path, unprotector=lambda _: pytest.fail("must not decrypt unsafe ACL"))


@pytest.mark.skipif(os.name != "nt", reason="Windows native hidden-startup form regression only")
def test_hidden_startup_shows_only_own_synthetic_form_and_closes_itself():
    script = Path(__file__).resolve().parents[1] / "setup_broker_credentials.ps1"
    source = script.read_text(encoding="utf-8-sig")
    native = next(block for block in re.findall(r"Add-Type -TypeDefinition @'\r?\n(.*?)\r?\n'@", source, re.S)
                  if "class ChronosBrokerWindow" in block)
    shown = re.search(r"(?m)^    \$form\.Add_Shown\((\{[\s\S]*?^    \})\)", source).group(1)
    # The production script never obtains, shows or activates a console handle.
    assert "GetConsoleWindow" not in source
    assert "IsWindowVisible" not in source
    probe = r'''
using System;
using System.Runtime.InteropServices;
public static class ChronosSyntheticWindowProbe {
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr handle);
    [DllImport("kernel32.dll")] public static extern IntPtr GetConsoleWindow();
}
'''
    command = ("$ErrorActionPreference='Stop';Add-Type -AssemblyName System.Windows.Forms;"
               "Add-Type -AssemblyName System.Drawing;Add-Type -TypeDefinition @'\n" + native + "\n'@\n"
               "Add-Type -TypeDefinition @'\n" + probe + "\n'@\n"
               "$script:checked=$false;$script:visible=$false;$script:consoleHidden=$false;"
               "$form=New-Object Windows.Forms.Form;$form.Text='Chronos synthetic window check';"
               "$form.ClientSize=New-Object Drawing.Size(120,60);$form.StartPosition='Manual';"
               "$form.Location=New-Object Drawing.Point(0,0);$form.Add_Shown(" + shown + ");"
               "$probeTimer=New-Object Windows.Forms.Timer;$probeTimer.Interval=250;"
               "$probeTimer.Add_Tick({$probeTimer.Stop();$script:checked=$true;"
               "$script:visible=[ChronosSyntheticWindowProbe]::IsWindowVisible($form.Handle);"
               "$console=[ChronosSyntheticWindowProbe]::GetConsoleWindow();"
               "$script:consoleHidden=($console -eq [IntPtr]::Zero -or -not [ChronosSyntheticWindowProbe]::IsWindowVisible($console));"
               "$form.Close()});"
               "$guard=New-Object Windows.Forms.Timer;$guard.Interval=3000;$guard.Add_Tick({$guard.Stop();$form.Close()});"
               "$probeTimer.Start();$guard.Start();try{[void]$form.ShowDialog()}"
               "finally{$probeTimer.Dispose();$guard.Dispose();$form.Dispose()};"
               "[Console]::Out.Write((@{checked=$script:checked;visible=$script:visible;console_hidden=$script:consoleHidden}|ConvertTo-Json -Compress))")
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0  # SW_HIDE reproduces the real hidden launcher startup info.
    result = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-STA", "-Command", command],
                            capture_output=True, timeout=15, startupinfo=startup,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    assert result.returncode == 0
    assert json.loads(result.stdout.decode("ascii")) == {"checked": True, "visible": True, "console_hidden": True}
