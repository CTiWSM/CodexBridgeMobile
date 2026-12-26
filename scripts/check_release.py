"""Preflight the staged public snapshot without echoing matched bytes."""
from pathlib import PurePosixPath
import re, subprocess, sys
def git(*args):
    return subprocess.check_output(['git',*args])
secret=re.compile(rb'-----BEGIN (?:RSA |OPENSSH |EC |ENCRYPTED )?PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{24,}|github_pat_[a-zA-Z0-9_]{34,}|sk-(?:proj-)?[a-zA-Z0-9_-]{36,}|tskey-(?:auth|api)-[a-zA-Z0-9]+')
extensions=set('.crt .cer .pem .der .key .pfx .p12 .apk .msi .exe .db .sqlite .jks .keystore .dpapi .dat .jar .log .env .zip .pyc'.split())
files=git('ls-files','-z').decode('utf8').strip('\0').split('\0')
findings=[]
for name in files:
    if not name:continue
    p=PurePosixPath(name)
    data=git('show',':'+name)
    if p.suffix.lower() in extensions or p.name.startswith('.env') or secret.search(data):
        findings.append(name)
    if re.search(rb'(?i)[a-z]:[\\/]Users[\\/][^\\/\r\n]+[\\/]',data):
        findings.append(name)
if findings:
    print('Review required for',len(set(findings)),'paths')
    for name in sorted(set(findings)):print(name)
    sys.exit(1)
print('Staged tree checked:',len(files),'files')
