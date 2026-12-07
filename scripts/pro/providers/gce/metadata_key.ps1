# metadata_key.ps1 -- GCE prelude to images/windows-gpu/bootstrap.ps1: build_image.sh and gce_run.py join the two into the VM's
# windows-startup-script-ps1 (runs as SYSTEM at every boot). The ssh public key comes from the instance metadata attribute
# "avbp-ssh-pubkey" (yours; nothing is baked into the image).
function Meta($k) {
  try { (Invoke-RestMethod -Headers @{ 'Metadata-Flavor' = 'Google' } -TimeoutSec 5 -Uri "http://metadata.google.internal/computeMetadata/v1/instance/attributes/$k").ToString() } catch { '' }
}
$PubKey = Meta 'avbp-ssh-pubkey'
