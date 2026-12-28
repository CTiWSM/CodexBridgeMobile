[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$Spec, [switch]$Remove)
$ErrorActionPreference='Stop'
$group='Codex Bridge Mobile Community (18463)'
$program=[IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\BridgeMobile.exe'))
if(-not (Test-Path -LiteralPath $program -PathType Leaf)){throw 'Missing program'}
if(-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)){exit 4}
$old=@(Get-NetFirewallRule -Group $group -ErrorAction SilentlyContinue | Where-Object {($_ | Get-NetFirewallApplicationFilter).Program -eq $program})
if ($Remove) {
 foreach ($r in $old){Remove-NetFirewallRule -Name $r.Name -Confirm:$false}
 exit 0
}
$data=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($Spec))|ConvertFrom-Json
if(@($data).Count -lt 1 -or @($data).Count -gt 6){throw 'Invalid selection'}
$created=@()
try {
 foreach ($pair in $data){
  $addr=[ipaddress]::Parse($pair.address)
  if ($addr.AddressFamily.ToString() -ne 'InterNetwork'){throw 'IPv4 required'}
  $ip=$addr.IPAddressToString
  $aliasName=[string]$pair.alias
  if ([string]::IsNullOrWhiteSpace($aliasName) -or [Management.Automation.WildcardPattern]::ContainsWildcardCharacters($aliasName)){throw 'Invalid interface'}
  $nic=Get-NetAdapter -Name $aliasName
  if(@($nic).Count -ne 1 -or $nic.Name -ne $aliasName){throw 'Interface changed'}
  $localScope=$ip
  if ($pair.kind -eq 'tailscale' -and $aliasName -eq 'Tailscale'){
    if($pair.network -notmatch '^([0-9.]+)/32$'){throw 'Expected one Tailscale peer'}
    $peer=[ipaddress]::Parse($Matches[1])
    $own=$addr.GetAddressBytes()
    if($own[0] -ne 100 -or $own[1] -lt 64 -or $own[1] -gt 127){throw 'Invalid Tailscale interface'}
    $bytes=$peer.GetAddressBytes()
    if($bytes.Length -ne 4 -or $bytes[0] -ne 100 -or $bytes[1] -lt 64 -or $bytes[1] -gt 127){throw 'Invalid Tailscale peer'}
    $scope=$peer.IPAddressToString
  }else{
    if($pair.kind -ne 'lan' -or !$nic.HardwareInterface){throw 'Unexpected virtual adapter'}
    if($ip -notmatch '^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[0-1])\.)'){throw 'LAN only'}
    if($pair.network -notmatch '^([0-9.]+)/([0-9]{1,2})$'){throw 'Expected one approved subnet'}
    $base=[ipaddress]::Parse($Matches[1])
    $bits=[int]$Matches[2]
    $min=if($ip.StartsWith('10.')){8}elseif($ip.StartsWith('172.')){12}else{16}
    if($bits -lt $min -or $bits -gt 30){throw 'Invalid subnet size'}
    $mask=[uint32]::MaxValue -shl (32-$bits)
    $bytes=$addr.GetAddressBytes()
    [Array]::Reverse($bytes)
    $net=[BitConverter]::GetBytes([uint32]([BitConverter]::ToUInt32($bytes,0) -band $mask))
    [Array]::Reverse($net)
    if(([ipaddress]::new($net)).IPAddressToString -ne $base.IPAddressToString){throw 'Subnet mismatch'}
    $localScope=$scope=$base.IPAddressToString+'/'+$bits
  }
  $id='CBM-Community-'+[guid]::NewGuid().ToString('N')
  New-NetFirewallRule -Name $id -Group $group -DisplayName "$group $localScope" -Direction Inbound -Profile Any -Action Allow -Protocol TCP -LocalPort 18463 -LocalAddress $localScope -RemoteAddress $scope -InterfaceAlias $aliasName -Program $program -EdgeTraversalPolicy Block |Out-Null
  $created+=$id
  $r=Get-NetFirewallRule -Name $id -PolicyStore ActiveStore
  $f=$r|Get-NetFirewallAddressFilter
  if(($f.RemoteAddress -join ',') -ne $scope -or ($f.LocalAddress -join ',') -ne $localScope -or ($r|Get-NetFirewallApplicationFilter).Program -ne $program){throw 'Rule mismatch'}
 }
 foreach($r in $old){Remove-NetFirewallRule -Name $r.Name -Confirm:$false}
}catch{
 foreach($id in $created){Remove-NetFirewallRule -Name $id -Confirm:$false -ErrorAction SilentlyContinue}
 exit 5
}
