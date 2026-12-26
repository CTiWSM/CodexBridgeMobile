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
  $nic=Get-NetIPAddress -AddressFamily IPv4 -IPAddress $ip
  if(@($nic).Count -ne 1){throw 'Address is not current'}
  if ($nic.InterfaceAlias -eq 'Tailscale'){
    $peer=[ipaddress]::Parse($pair.peer)
    $bytes=$peer.GetAddressBytes()
    if($bytes.Length -ne 4 -or $bytes[0] -ne 100 -or $bytes[1] -lt 64 -or $bytes[1] -gt 127){throw 'Invalid Tailscale peer'}
    $scope=$peer.IPAddressToString
  }else{
    if(!(Get-NetAdapter -InterfaceIndex $nic.InterfaceIndex).HardwareInterface){throw 'Unexpected virtual adapter'}
    if($ip -notmatch '^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[0-1])\.)'){throw 'LAN only'}
    $scope='LocalSubnet4'
  }
  $id='CBM-Community-'+[guid]::NewGuid().ToString('N')
  New-NetFirewallRule -Name $id -Group $group -DisplayName "$group $ip" -Direction Inbound -Profile Any -Action Allow -Protocol TCP -LocalPort 18463 -LocalAddress $ip -RemoteAddress $scope -InterfaceAlias $nic.InterfaceAlias -Program $program -EdgeTraversalPolicy Block |Out-Null
  $created+=$id
  $r=Get-NetFirewallRule -Name $id -PolicyStore ActiveStore
  $f=$r|Get-NetFirewallAddressFilter
  if(($f.RemoteAddress -join ',') -ne $scope -or ($f.LocalAddress -join ',') -ne $ip -or ($r|Get-NetFirewallApplicationFilter).Program -ne $program){throw 'Rule mismatch'}
 }
 foreach($r in $old){Remove-NetFirewallRule -Name $r.Name -Confirm:$false}
}catch{
 foreach($id in $created){Remove-NetFirewallRule -Name $id -Confirm:$false -ErrorAction SilentlyContinue}
 exit 5
}
