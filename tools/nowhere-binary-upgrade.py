"""Atomically replace one plugin-owned Nowhere binary and restore it on failure."""
import hashlib
import json
import os
import platform
import re
import shlex
import urllib.parse
import shutil
import tarfile
import time
import urllib.error
import urllib.request


def download_release(version, destination):
    machine = platform.machine().lower()
    arch = 'x86_64' if machine in ('x86_64', 'amd64') else 'aarch64' if machine in ('aarch64', 'arm64') else ''
    if not arch:
        raise RuntimeError('unsupported-architecture')
    libc = 'musl' if os.path.exists('/etc/alpine-release') else 'gnu'
    asset = 'nowhere-' + arch + '-unknown-linux-' + libc + '.tar.gz'
    request = urllib.request.Request(
        'https://api.github.com/repos/NodePassProject/Nowhere/releases/tags/' + version,
        headers={'Accept': 'application/vnd.github+json', 'User-Agent': 'Wherever-Station'},
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            release = json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise RuntimeError('release-not-found') from exc
        raise
    metadata = next((item for item in release.get('assets', []) if item.get('name') == asset), None)
    if not metadata:
        raise RuntimeError('release-asset-not-found')
    expected = str(metadata.get('digest') or '')
    if not expected.startswith('sha256:'):
        raise RuntimeError('release-checksum-missing')
    archive = destination + '.archive'
    with urllib.request.urlopen(metadata['browser_download_url'], timeout=45) as response, open(archive, 'xb') as target:
        shutil.copyfileobj(response, target)
    digest = hashlib.sha256()
    with open(archive, 'rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    if digest.hexdigest() != expected.split(':', 1)[1].lower():
        raise RuntimeError('release-checksum-mismatch')
    with tarfile.open(archive, 'r:gz') as bundle:
        member = next((item for item in bundle.getmembers() if item.isfile() and os.path.basename(item.name) == 'nowhere' and not item.name.startswith('/') and '..' not in item.name.split('/')), None)
        if not member:
            raise RuntimeError('binary-not-found')
        source = bundle.extractfile(member)
        with open(destination, 'xb') as target:
            shutil.copyfileobj(source, target)
    os.chmod(destination, 0o755)


previous = P['binaryPath'] + '.rollback'
candidate = P['binaryPath'] + '.next'
was_running = False
replaced = False
environment_previous = None
environment_replaced = False
environment_candidate = P['environmentPath'] + '.version-next'
try:
    if P.get('migration') or not re.fullmatch(r'v?3\.\d+\.\d+(?:-[A-Za-z0-9.-]+)?', P.get('targetVersion', '')) or not re.fullmatch(r'v?3\.\d+\.\d+(?:-[A-Za-z0-9.-]+)?', P.get('version', '')):
        stop('unsupported-version')
    if os.geteuid() != 0:
        stop('root-required')
    if not os.path.isfile(P['binaryPath']) or not os.path.isfile(P['unitPath']):
        stop('managed-instance-missing')
    state = active(P['unitName'])
    if state not in ('active', 'inactive', 'failed'):
        stop('service-busy', state=state)
    was_running = state == 'active'
    for filename in (candidate, candidate + '.archive', previous):
        try:
            os.unlink(filename)
        except OSError:
            pass
    download_release(P['targetVersion'], candidate)
    checked = run([candidate, '--version'], 8)
    version_text = ((checked.stdout or '') + '\n' + (checked.stderr or '')).strip()[:240]
    if checked.returncode != 0 or P['targetVersion'].lstrip('v') not in version_text:
        raise RuntimeError('binary-version-mismatch')
    with open(P['environmentPath'], 'rb') as handle:
        environment_previous = handle.read()
    environment_text = environment_previous.decode('utf-8')
    target_parts = tuple(int(part) for part in P['targetVersion'].lstrip('v').split('.')[:3])
    if target_parts >= (3, 0, 0):
        values = {}
        for line in environment_text.splitlines():
            name, separator, raw = line.partition('=')
            if separator:
                parsed = shlex.split(raw, comments=False)
                if len(parsed) == 1: values[name] = parsed[0]
        if values.get('NOWHERE_VERSION_VALUE', P['version']).lstrip('v') != P['version'].lstrip('v'):
            raise RuntimeError('configuration-changed')
        portal = urllib.parse.urlsplit(values.get('NOWHERE_PORTAL', ''))
        key_pattern = r'[0-9a-f]{32}'
        if not re.fullmatch(key_pattern, urllib.parse.unquote(portal.username or '')):
            raise RuntimeError('shared-key-upgrade-required')
        query_pairs = urllib.parse.parse_qsl(portal.query, keep_blank_values=True)
        query = dict(query_pairs)
        current_parts = tuple(int(part) for part in re.findall(r'\d+', P['version'])[:3])
        current_udp_extension = current_parts >= (3, 6, 0)
        target_udp_extension = target_parts >= (3, 6, 0)
        udp_boundary = current_udp_extension != target_udp_extension
        if udp_boundary and not P.get('udpPeersReady'):
            raise RuntimeError('udp-peers-required')
        morph = query.get('morph', '1')
        grade = query.get('grade', 'core' if current_udp_extension else 'full')
        cipher = query.get('cipher', 'aes' if current_udp_extension else 'chacha')
        if morph == '1' and target_parts < (3, 5, 0) and grade == 'core':
            raise RuntimeError('core-version-required')
        if morph == '1' and target_parts < (3, 4, 0) and cipher == 'aes':
            raise RuntimeError('unsupported-version')
        if target_parts >= (3, 2, 0):
            tcp_enabled = bool(portal.port) or any(segment.startswith('tcp') for segment in portal.path.split('/'))
            if current_parts < (3, 2, 0) and portal.scheme == 'portal' and tcp_enabled and morph == '1' and not P.get('preludeClientsReady'):
                raise RuntimeError('prelude-clients-required')
        next_hop = query.get('next', '')
        if next_hop and next_hop != 'none' and not re.fullmatch(key_pattern, urllib.parse.unquote(next_hop.split('@', 1)[0])):
            raise RuntimeError('next-key-upgrade-required')
        if udp_boundary and morph == '1':
            # Preserve omitted settings under the source binary's defaults.
            preserved = [(name, value) for name, value in query_pairs if name not in ('grade', 'cipher')]
            if target_parts >= (3, 5, 0):
                preserved.append(('grade', grade))
            if target_parts >= (3, 4, 0):
                preserved.append(('cipher', cipher))
            preserved_url = urllib.parse.urlunsplit(portal._replace(query=urllib.parse.urlencode(preserved)))
            environment_text = re.sub(r'^NOWHERE_PORTAL=.*$', lambda _: 'NOWHERE_PORTAL=' + json.dumps(preserved_url),
                                      environment_text, flags=re.MULTILINE)
    if target_parts >= (3, 2, 0):
        environment_text = re.sub(r'^NOW_UDP_DATA_BUF_SIZE=.*\n?', '', environment_text, flags=re.MULTILINE)
    replacement = 'NOWHERE_VERSION_VALUE="' + P['targetVersion'] + '"'
    if re.search(r'^NOWHERE_VERSION_VALUE=.*$', environment_text, re.MULTILINE):
        environment_text = re.sub(r'^NOWHERE_VERSION_VALUE=.*$', replacement, environment_text, flags=re.MULTILINE)
    else:
        environment_text = environment_text.rstrip('\n') + '\n' + replacement + '\n'
    target_parts = tuple(int(part) for part in P['targetVersion'].lstrip('v').split('.')[:3])
    log_migrated = False
    report_interval_removed = False
    if target_parts >= (2, 1, 1):
        environment_text, portal_changes = re.subn(r'([?&]log=)event(?=&|"|\s|$)', r'\1info', environment_text)
        environment_text, metadata_changes = re.subn(r'^NOWHERE_LOG_VALUE="?event"?$', 'NOWHERE_LOG_VALUE="info"', environment_text, flags=re.MULTILINE)
        log_migrated = bool(portal_changes or metadata_changes)
        environment_text, report_interval_changes = re.subn(r'^NOW_REPORT_INTERVAL=.*\n?', '', environment_text, flags=re.MULTILINE)
        report_interval_removed = bool(report_interval_changes)
    with open(environment_candidate, 'x', encoding='utf-8') as handle:
        os.fchmod(handle.fileno(), 0o600)
        handle.write(environment_text)
        handle.flush()
        os.fsync(handle.fileno())
    if was_running:
        stopped = run(['systemctl', 'stop', P['unitName']], 25)
        if stopped.returncode != 0 or active(P['unitName']) == 'active':
            raise RuntimeError('stop-failed')
    os.replace(P['binaryPath'], previous)
    replaced = True
    os.replace(candidate, P['binaryPath'])
    os.replace(environment_candidate, P['environmentPath'])
    environment_replaced = True
    if was_running:
        started = run(['systemctl', 'start', P['unitName']], 25)
        time.sleep(1)
        if started.returncode != 0 or active(P['unitName']) != 'active':
            raise RuntimeError('start-failed')
        if not was_running:
            stopped = run(['systemctl', 'stop', P['unitName']], 25)
            if stopped.returncode != 0 or active(P['unitName']) == 'active': raise RuntimeError('stop-failed')
    os.unlink(previous)
    try:
        os.unlink(candidate + '.archive')
    except OSError:
        pass
    emit({'ok': True, 'state': active(P['unitName']), 'version': P['targetVersion'],
          'binaryVersion': version_text, 'rolledBack': False,
          'logMigrated': log_migrated, 'reportIntervalRemoved': report_interval_removed,
          'morphSettings': {'morph': int(morph), 'grade': grade, 'cipher': cipher} if udp_boundary and morph == '1' else None})
except Exception as exc:
    restored = not replaced
    try:
        if environment_replaced and environment_previous is not None:
            with open(environment_candidate, 'wb') as handle:
                os.fchmod(handle.fileno(), 0o600)
                handle.write(environment_previous)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(environment_candidate, P['environmentPath'])
        if replaced and os.path.isfile(previous):
            run(['systemctl', 'stop', P['unitName']], 25)
            try:
                os.unlink(P['binaryPath'])
            except OSError:
                pass
            os.replace(previous, P['binaryPath'])
            if was_running:
                result = run(['systemctl', 'start', P['unitName']], 25)
                time.sleep(1)
                restored = result.returncode == 0 and active(P['unitName']) == 'active'
            else:
                restored = active(P['unitName']) != 'active'
    except Exception:
        restored = False
    for filename in (candidate, candidate + '.archive', environment_candidate):
        try:
            os.unlink(filename)
        except OSError:
            pass
    known = {
        'unsupported-architecture', 'release-not-found', 'release-asset-not-found', 'release-checksum-missing',
        'release-checksum-mismatch', 'binary-not-found', 'binary-version-mismatch',
        'core-version-required', 'prelude-clients-required', 'udp-peers-required', 'configuration-changed', 'stop-failed', 'start-failed', 'shared-key-upgrade-required', 'next-key-upgrade-required',
    }
    error = str(exc) if str(exc) in known else 'upgrade-failed'
    stop(error, rolledBack=restored, state=active(P['unitName']))
