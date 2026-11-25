param([string]$CredentialDirectory = 'D:\chronos-data\credentials\broker-readonly-20261106')

# Native local input only. No credential is accepted through argv, env or console.
$ErrorActionPreference = 'Stop'
$VerbosePreference = 'SilentlyContinue'
$DebugPreference = 'SilentlyContinue'
Set-StrictMode -Version Latest
Set-PSDebug -Off
# This child process must use Windows PowerShell's own Security module, even
# when launched by PowerShell 7. No persisted environment or policy change.
$env:PSModulePath = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\Modules'
$contract = 'chronos.broker_readonly_credentials.v1'
$repoRoot = [IO.Path]::GetFullPath($PSScriptRoot)
if ($repoRoot -ine 'D:\chronos-system\chronos-fleet') { $repoRoot = 'D:\chronos-fleet' }
$expectedDirectory = Join-Path (Split-Path $repoRoot -Parent) 'chronos-data\credentials\broker-readonly-20261106'
if (-not $PSBoundParameters.ContainsKey('CredentialDirectory')) { $CredentialDirectory = $expectedDirectory }
$credentialFile = Join-Path $expectedDirectory 'credentials.dpapi.json'
$allowedSids = @('S-1-5-18', 'S-1-5-32-544', 'S-1-5-19')
$script:credentialSaved = $false
$script:saveAttempted = $false
$script:credentialInputs = @()
$form = $null

function Assert-NoLinkedPath([string]$Path) {
    $part = $Path
    while ($part) {
        if (Test-Path -LiteralPath $part) {
            $item = Get-Item -LiteralPath $part -Force
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'BROKER_LINKED_PATH' }
        }
        $parent = [IO.Path]::GetDirectoryName($part.TrimEnd('\'))
        if ($parent -eq $part) { break }
        $part = $parent
    }
}

function Assert-PrivateAcl([string]$Path) {
    $acl = Get-Acl -LiteralPath $Path
    $ids = @($acl.Access | ForEach-Object { $_.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value })
    $owner = $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value
    if ($owner -notin @('S-1-5-18', 'S-1-5-32-544') -or -not $acl.AreAccessRulesProtected `
        -or $acl.Access.Count -ne 3 -or @($ids | Select-Object -Unique).Count -ne 3 `
        -or @($ids | Where-Object { $_ -notin $allowedSids }).Count -gt 0 `
        -or @($allowedSids | Where-Object { $_ -notin $ids }).Count -gt 0 `
        -or @($acl.Access | Where-Object { $_.IsInherited -or $_.AccessControlType -ne 'Allow' }).Count -gt 0) {
        throw 'BROKER_PRIVATE_ACL_REQUIRED'
    }
    $expectedFlags = if ((Get-Item -LiteralPath $Path -Force).PSIsContainer) { 3 } else { 0 }
    foreach ($rule in $acl.Access) {
        $sid = $rule.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value
        $mask = [int64]$rule.FileSystemRights
        $validMask = if ($sid -eq 'S-1-5-19') { $mask -in @(0x200A9, 0x1200A9) } else { $mask -eq 0x1F01FF }
        if (-not $validMask -or [int]$rule.InheritanceFlags -ne $expectedFlags -or [int]$rule.PropagationFlags -ne 0) {
            throw 'BROKER_PRIVATE_ACL_REQUIRED'
        }
    }
}

function Set-NewPrivateAcl([string]$Path, [bool]$Directory) {
    $acl = if ($Directory) { New-Object Security.AccessControl.DirectorySecurity } else { New-Object Security.AccessControl.FileSecurity }
    $acl.SetAccessRuleProtection($true, $false)
    $acl.SetOwner((New-Object Security.Principal.SecurityIdentifier('S-1-5-32-544')))
    foreach ($sidText in $allowedSids) {
        $sid = New-Object Security.Principal.SecurityIdentifier($sidText)
        $rights = if ($sidText -eq 'S-1-5-19') { [Security.AccessControl.FileSystemRights]::ReadAndExecute } else { [Security.AccessControl.FileSystemRights]::FullControl }
        $rule = if ($Directory) {
            New-Object Security.AccessControl.FileSystemAccessRule($sid, $rights, 'ContainerInherit,ObjectInherit', 'None', 'Allow')
        } else {
            New-Object Security.AccessControl.FileSystemAccessRule($sid, $rights, 'Allow')
        }
        [void]$acl.AddAccessRule($rule)
    }
    Set-Acl -LiteralPath $Path -AclObject $acl
    Assert-PrivateAcl $Path
}

try {
    if ($env:OS -ne 'Windows_NT' -or [IO.Path]::GetFullPath($CredentialDirectory) -cne $expectedDirectory `
        -or $CredentialDirectory -cne $expectedDirectory -or [Threading.Thread]::CurrentThread.ApartmentState -ne 'STA') {
        throw 'BROKER_FIXED_WINDOWS_STA_PATH_REQUIRED'
    }
    Assert-NoLinkedPath $expectedDirectory
    if (-not (Test-Path -LiteralPath ([IO.Path]::GetDirectoryName($expectedDirectory)) -PathType Container)) {
        throw 'BROKER_EXISTING_PARENT_REQUIRED'
    }
    if (Test-Path -LiteralPath $expectedDirectory) {
        if (-not (Test-Path -LiteralPath $expectedDirectory -PathType Container)) { throw 'BROKER_DIRECTORY_REQUIRED' }
        Assert-PrivateAcl $expectedDirectory
    } else {
        [void](New-Item -ItemType Directory -Path $expectedDirectory -ErrorAction Stop)
        Set-NewPrivateAcl $expectedDirectory $true
    }
    if (Test-Path -LiteralPath $credentialFile) { throw 'BROKER_EXISTING_FILE_PRESERVED' }
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing
    Add-Type -TypeDefinition @'
using System;
using System.ComponentModel;
using System.Runtime.InteropServices;
public static class ChronosBrokerDpapi {
    [StructLayout(LayoutKind.Sequential)] private struct Blob { public int Size; public IntPtr Data; }
    [DllImport("crypt32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    private static extern bool CryptProtectData(ref Blob input, string description, IntPtr entropy,
        IntPtr reserved, IntPtr prompt, uint flags, out Blob output);
    [DllImport("kernel32.dll")] private static extern IntPtr LocalFree(IntPtr value);
    public static byte[] Protect(byte[] value, string description) {
        Blob input = new Blob(), output = new Blob();
        input.Size = value.Length; input.Data = Marshal.AllocHGlobal(value.Length);
        try {
            Marshal.Copy(value, 0, input.Data, value.Length);
            // UI_FORBIDDEN=1; LOCAL_MACHINE=4. No entropy or user prompt.
            if (!CryptProtectData(ref input, description, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, 5, out output))
                throw new Win32Exception();
            byte[] result = new byte[output.Size];
            Marshal.Copy(output.Data, result, 0, output.Size);
            return result;
        } finally {
            if (input.Data != IntPtr.Zero) {
                for (int i=0; i<input.Size; i++) Marshal.WriteByte(input.Data, i, 0);
                Marshal.FreeHGlobal(input.Data);
            }
            if (output.Data != IntPtr.Zero) LocalFree(output.Data);
        }
    }
}
'@
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class ChronosBrokerWindow {
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr handle, int command);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr handle);
}
'@
    [Windows.Forms.Application]::EnableVisualStyles()
    $form = New-Object Windows.Forms.Form
    $form.Text = '크로노스 증권사 조회 연결 키 보관'
    $form.ClientSize = New-Object Drawing.Size(620, 370)
    $form.StartPosition = 'CenterScreen'
    $form.FormBorderStyle = 'FixedDialog'
    $form.MaximizeBox = $false
    $note = New-Object Windows.Forms.Label
    $note.Location = New-Object Drawing.Point(20, 15)
    $note.Size = New-Object Drawing.Size(580, 65)
    $note.Text = "네 항목은 이 PC의 보호된 새 파일에만 암호화 보관합니다.`r`n저장은 로그인·실제 자료 조회·주문을 실행하지 않습니다.`r`n다른 PC 복원은 인증되지 않았으며 키 재발급이 필요합니다."
    $form.Controls.Add($note)
    $labels = @('메리츠 App Key', '메리츠 App Secret', '토스 Client ID', '토스 Client Secret')
    for ($index = 0; $index -lt 4; $index++) {
        $label = New-Object Windows.Forms.Label
        $label.Text = $labels[$index]
        $label.Location = New-Object Drawing.Point(20, (95 + $index * 45))
        $label.Size = New-Object Drawing.Size(165, 25)
        $form.Controls.Add($label)
        $inputBox = New-Object Windows.Forms.TextBox
        $inputBox.Location = New-Object Drawing.Point(190, (90 + $index * 45))
        $inputBox.Size = New-Object Drawing.Size(405, 26)
        $inputBox.UseSystemPasswordChar = $true
        # Accept enough text to reject an overlong paste; never silently truncate a valid prefix.
        $inputBox.MaxLength = 8192
        $form.Controls.Add($inputBox)
        $script:credentialInputs += $inputBox
    }
    $save = New-Object Windows.Forms.Button
    $save.Text = '암호화 저장'
    $save.Location = New-Object Drawing.Point(370, 290)
    $save.Size = New-Object Drawing.Size(125, 35)
    $form.Controls.Add($save)
    $cancel = New-Object Windows.Forms.Button
    $cancel.Text = '취소'
    $cancel.Location = New-Object Drawing.Point(510, 290)
    $cancel.Size = New-Object Drawing.Size(85, 35)
    $cancel.Add_Click({ $form.Close() })
    $form.Controls.Add($cancel)
    $form.CancelButton = $cancel
    $save.Add_Click({
        if ($script:saveAttempted) { return }
        for ($index = 0; $index -lt $script:credentialInputs.Count; $index++) {
            $inputBox = $script:credentialInputs[$index]
            $maximum = if ($index % 2 -eq 0) { 512 } else { 2048 }
            if ($inputBox.Text.Length -lt 8 -or $inputBox.Text.Length -gt $maximum -or -not [regex]::IsMatch($inputBox.Text, '\A[\x21-\x7e]+\z')) {
                [void][Windows.Forms.MessageBox]::Show('공백 없는 ASCII 문자로 ID/Key는 8~512자, Secret은 8~2048자를 입력해 주세요. 키 내용은 표시하지 않습니다.', '입력 확인')
                return
            }
        }
        $script:saveAttempted = $true
        $save.Enabled = $false
        $plainBytes = $null
        $cipherBytes = $null
        $jsonText = $null
        $values = $null
        $stream = $null
        try {
            Assert-NoLinkedPath $expectedDirectory
            Assert-PrivateAcl $expectedDirectory
            if (Test-Path -LiteralPath $credentialFile) { throw 'BROKER_EXISTING_FILE_PRESERVED' }
            $values = @{meritz=@{client_id=$script:credentialInputs[0].Text;client_secret=$script:credentialInputs[1].Text};toss=@{client_id=$script:credentialInputs[2].Text;client_secret=$script:credentialInputs[3].Text}}
            $jsonText = ConvertTo-Json -InputObject $values -Depth 4 -Compress
            $plainBytes = [Text.Encoding]::ASCII.GetBytes($jsonText)
            $cipherBytes = [ChronosBrokerDpapi]::Protect($plainBytes, $contract)
            $envelope = @{contract=$contract;protection='WINDOWS_DPAPI_LOCAL_MACHINE_UI_FORBIDDEN';created_at=[DateTime]::UtcNow.ToString('o');machine_bound=$true;recovery=@{state='REISSUE_REQUIRED_ON_OTHER_MACHINE';other_machine_restore_verified=$false};ciphertext_b64=[Convert]::ToBase64String($cipherBytes)}
            $outputBytes = (New-Object Text.UTF8Encoding($false)).GetBytes((ConvertTo-Json -InputObject $envelope -Depth 4 -Compress))
            $stream = New-Object IO.FileStream($credentialFile, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
            Set-NewPrivateAcl $credentialFile $false
            $stream.Write($outputBytes, 0, $outputBytes.Length)
            $stream.Flush($true)
            $stream.Dispose(); $stream = $null
            Assert-PrivateAcl $credentialFile
            $script:credentialSaved = $true
            $form.Close()
        } catch {
            [void][Windows.Forms.MessageBox]::Show('키 보관을 완료하지 못했습니다. 기존 파일과 부분 파일은 보존합니다. 창을 닫고 상태를 확인해 주세요.', '보관 실패')
        } finally {
            if ($null -ne $stream) { $stream.Dispose() }
            if ($null -ne $plainBytes) { [Array]::Clear($plainBytes, 0, $plainBytes.Length) }
            foreach ($inputBox in $script:credentialInputs) { $inputBox.Clear() }
            if ($null -ne $values) { $values.Clear() }
            $plainBytes=$null; $cipherBytes=$null; $jsonText=$null; $values=$null
        }
    })
    # A hidden launcher can pass SW_HIDE to the process's initial window show.
    # Explicitly show only this form after that initial show; never touch a console.
    $form.Add_Shown({
        param($sender, $eventArgs)
        try {
            [void][ChronosBrokerWindow]::ShowWindow($sender.Handle, 1)
            $sender.Activate()
            [void][ChronosBrokerWindow]::SetForegroundWindow($sender.Handle)
        } catch {
            # Foreground activation is best effort; no private diagnostics leave the UI.
        }
    })
    [void]$form.ShowDialog()
    if ($script:credentialSaved) { Write-Output 'BROKER_CREDENTIALS_SAVED'; exit 0 }
    Write-Output 'BROKER_CREDENTIALS_NOT_SAVED'; exit 2
} catch {
    Write-Output 'BROKER_CREDENTIAL_SETUP_FAILED'; exit 1
} finally {
    foreach ($inputBox in $script:credentialInputs) { $inputBox.Clear(); $inputBox.Dispose() }
    if ($null -ne $form) { $form.Dispose() }
}
