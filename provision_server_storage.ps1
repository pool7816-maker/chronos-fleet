[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$StorageRoot,[switch]$Apply)
$ErrorActionPreference='Stop'
$repoRoot=[IO.Path]::GetFullPath($PSScriptRoot)
$storage=[IO.Path]::GetFullPath($StorageRoot)
if (-not [IO.Path]::IsPathRooted($StorageRoot) -or $storage.TrimEnd('\') -eq [IO.Path]::GetPathRoot($storage).TrimEnd('\') -or
    $storage.TrimEnd('\') -ieq $repoRoot.TrimEnd('\') -or
    $storage.StartsWith($repoRoot.TrimEnd('\')+'\',[StringComparison]::OrdinalIgnoreCase)) {
    throw 'Absolute new private storage outside checkout required.'
}
if (-not $Apply) {
    @{storageRoot=$storage;directories=@('db','backups','credentials');userSid='S-1-5-19';
        provision=$false;permissionsChanged=$false;databaseCreated=$false} | ConvertTo-Json
    exit 0
}
if (Test-Path -LiteralPath $storage) { throw 'Existing storage root requires separate permission review; not modified.' }
$disk=[IO.DriveInfo]::new([IO.Path]::GetPathRoot($storage))
if ($disk.DriveType -ne 'Fixed') { throw 'Local fixed SSD/HDD volume required.' }
# Restrict the NEW root before any private credentials/database are copied.
New-Item -ItemType Directory -Path $storage | Out-Null
$acl=Get-Acl -LiteralPath $storage
$acl.SetAccessRuleProtection($true,$false)
foreach($sid in @('S-1-5-18','S-1-5-32-544')) {
    $rule=[Security.AccessControl.FileSystemAccessRule]::new([Security.Principal.SecurityIdentifier]::new($sid),
        'FullControl','ContainerInherit,ObjectInherit','None','Allow')
    $acl.AddAccessRule($rule)
}
$readRule=[Security.AccessControl.FileSystemAccessRule]::new([Security.Principal.SecurityIdentifier]::new('S-1-5-19'),
    'ReadAndExecute','ContainerInherit,ObjectInherit','None','Allow')
$acl.AddAccessRule($readRule)
Set-Acl -LiteralPath $storage -AclObject $acl
foreach($name in @('db','backups','credentials')) {
    $directory=Join-Path $storage $name
    New-Item -ItemType Directory -Path $directory | Out-Null
    $localAcl=Get-Acl -LiteralPath $directory
    $localAcl.SetAccessRuleProtection($true,$true)
    $modify=[Security.AccessControl.FileSystemAccessRule]::new([Security.Principal.SecurityIdentifier]::new('S-1-5-19'),
        'Modify','ContainerInherit,ObjectInherit','None','Allow')
    $localAcl.AddAccessRule($modify)
    Set-Acl -LiteralPath $directory -AclObject $localAcl
}
# An allow-Read rule alone is insufficient when Authenticated Users inherit
# Modify from the volume. Deny only this service identity's code mutations;
# preserve other users' existing permissions. Explicit logs Modify is separate.
$codeAcl=Get-Acl -LiteralPath $repoRoot
$denyRights=[Security.AccessControl.FileSystemRights]::Write -bor [Security.AccessControl.FileSystemRights]::Delete -bor `
    [Security.AccessControl.FileSystemRights]::DeleteSubdirectoriesAndFiles -bor `
    [Security.AccessControl.FileSystemRights]::ChangePermissions -bor [Security.AccessControl.FileSystemRights]::TakeOwnership
$denyRule=[Security.AccessControl.FileSystemAccessRule]::new([Security.Principal.SecurityIdentifier]::new('S-1-5-19'),
    $denyRights,'ContainerInherit,ObjectInherit','None','Deny')
$codeAcl.AddAccessRule($denyRule)
$codeAcl.AddAccessRule($readRule)
Set-Acl -LiteralPath $repoRoot -AclObject $codeAcl
$logs=Join-Path $repoRoot 'logs'
New-Item -ItemType Directory -Path $logs -Force | Out-Null
$logsAcl=Get-Acl -LiteralPath $logs
$logsAcl.AddAccessRule($modify)
Set-Acl -LiteralPath $logs -AclObject $logsAcl
$rootReadback=Get-Acl -LiteralPath $storage
if (-not $rootReadback.AreAccessRulesProtected) { throw 'Private root inheritance protection failed.' }
$sids=@($rootReadback.Access | ForEach-Object { $_.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value } | Select-Object -Unique)
if (@($sids | Where-Object { $_ -notin @('S-1-5-18','S-1-5-32-544','S-1-5-19') }).Count) {
    throw 'Unexpected identity has private storage access.'
}
Write-Output 'PRIVATE_STORAGE_PROVISIONED: no DB copied/created; verify actual LocalService access before activation.'
