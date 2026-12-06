import ast
import hashlib
import os
import pathlib
import tempfile
import unittest
from unittest.mock import patch
import types

SOURCE=pathlib.Path(__file__).resolve().parents[1]/'tools/nowhere-binary-upgrade.py'

class NW3UpgradeTransactionTest(unittest.TestCase):
    def execute(self,running=False,fail_start=False,stale=False,prelude=False,ready=False,nw34=False,nw35=False,core_downgrade=False,udp_upgrade=False,udp_ready=False):
        with tempfile.TemporaryDirectory(prefix='nw3-upgrade-') as tmp:
            binary=pathlib.Path(tmp)/'nowhere';env=pathlib.Path(tmp)/'nowhere.env';unit=pathlib.Path(tmp)/'unit.service'
            binary.write_text('old binary');unit.touch();old='NOWHERE_PORTAL="portal://'+'a'*32+'@localhost:2077?morph=0&out=direct"\nNOWHERE_VERSION_VALUE="v3.0.0"\n';env.write_text(old)
            new='NOWHERE_PORTAL="portal://'+'b'*32+'@localhost:2077?tls=1&morph=0&out=direct"\nNOWHERE_VERSION_VALUE="v3.0.0"\n'
            payload={'binaryPath':str(binary),'environmentPath':str(env),'unitPath':str(unit),'unitName':'fixture.service','version':'v3.0.0','targetVersion':'v3.1.0'}
            if stale: payload['migration']=True
            if prelude:
                payload['targetVersion']='v3.2.0';old=old.replace('morph=0','morph=1');env.write_text(old);payload['preludeClientsReady']=ready
            if nw34:
                payload.update(version='v3.2.0',targetVersion='v3.4.0')
                old=old.replace('v3.0.0','v3.2.0').replace('morph=0','morph=1')+'NOW_MORPH_TCP_PRELUDE="low7"\n'
                env.write_text(old)
            if nw35:
                payload.update(version='v3.4.0',targetVersion='v3.5.0')
                old=old.replace('v3.0.0','v3.4.0').replace('morph=0','morph=1&cipher=aes')
                env.write_text(old)
            if core_downgrade:
                payload.update(version='v3.5.0',targetVersion='v3.4.0')
                old=old.replace('v3.0.0','v3.5.0').replace('morph=0','morph=1&grade=core')
                env.write_text(old)
            if udp_upgrade:
                payload.update(version='v3.5.0', targetVersion='v3.6.1', udpPeersReady=udp_ready)
                old=old.replace('v3.0.0','v3.5.0').replace('morph=0','morph=1')
                env.write_text(old)
            states=['active' if running else 'inactive'];calls=[];outputs=[];starts=[0]
            def run(args,timeout):
                calls.append(args)
                if args[1]=='--version':return types.SimpleNamespace(returncode=0,stdout='nowhere-'+payload['targetVersion'],stderr='')
                if args[:2]==['systemctl','stop']:states[0]='inactive'
                if args[:2]==['systemctl','start']:
                    starts[0]+=1
                    if fail_start and starts[0]==1:return types.SimpleNamespace(returncode=1,stdout='',stderr='')
                    states[0]='active'
                return types.SimpleNamespace(returncode=0,stdout='',stderr='')
            def stop(error,**extra):outputs.append({'ok':False,'error':error,**extra});raise SystemExit()
            tree=ast.parse(SOURCE.read_text());tree.body=[node for node in tree.body if not isinstance(node,ast.FunctionDef) or node.name!='download_release']
            globals={'P':payload,'run':run,'active':lambda unit:states[0],'stop':stop,'emit':outputs.append,'download_release':lambda version,destination:pathlib.Path(destination).write_text('new binary')}
            with patch('os.geteuid',return_value=0),patch('time.sleep'):
                try:exec(compile(tree,str(SOURCE),'exec'),globals)
                except SystemExit:pass
            if stale or core_downgrade or (fail_start and running) or (prelude and not ready) or (udp_upgrade and not udp_ready):
                self.assertEqual(env.read_text(),old);self.assertEqual(binary.read_text(),'old binary')
            else:
                self.assertIn('out=direct',env.read_text());self.assertEqual(binary.read_text(),'new binary')
                if nw34:self.assertEqual(env.read_text(),old.replace('v3.2.0','v3.4.0'))
                if nw35:self.assertEqual(env.read_text(),old.replace('v3.4.0','v3.5.0'))
                if udp_upgrade:self.assertIn('morph=1&out=direct&grade=full&cipher=chacha',env.read_text())

            self.assertEqual(states[0],'active' if running else 'inactive')
            if stale or (prelude and not ready):self.assertFalse(any(cmd[0]=='systemctl' for cmd in calls))
            return outputs[-1],calls
    def test_running_success(self):self.assertTrue(self.execute(running=True)[0]['ok'])
    def test_stopped_success_validates_then_stops(self):
        result,calls=self.execute();self.assertTrue(result['ok']);self.assertFalse(any(c[:2]==['systemctl','start'] for c in calls))
    def test_running_failure_restores_both(self):self.assertTrue(self.execute(running=True,fail_start=True)[0]['rolledBack'])
    def test_stopped_failure_restores_both(self):self.assertTrue(self.execute(fail_start=True)[0]['ok'])
    def test_removed_migration_rejected_before_stop(self):self.assertEqual(self.execute(stale=True)[0]['error'],'unsupported-version')

    def test_prelude_confirmation_before_stop(self):self.assertEqual(self.execute(running=True,prelude=True)[0]['error'],'prelude-clients-required')
    def test_prelude_confirmation_allows_upgrade(self):self.assertTrue(self.execute(running=True,prelude=True,ready=True)[0]['ok'])


    def test_34_preserves_morph_configuration(self):
        self.assertTrue(self.execute(running=True,nw34=True)[0]['ok'])

    def test_34_restores_binary_and_config_on_failure(self):
        self.assertTrue(self.execute(running=True,nw34=True,fail_start=True)[0]['rolledBack'])


    def test_35_preserves_full_aes_on_upgrade(self):
        self.assertTrue(self.execute(running=True,nw35=True)[0]['ok'])
        self.assertTrue(self.execute(running=True,nw35=True,fail_start=True)[0]['rolledBack'])

    def test_core_downgrade_is_rejected_before_stopping(self):
        result,calls=self.execute(running=True,core_downgrade=True)
        self.assertEqual(result['error'],'core-version-required')
        self.assertFalse(any(cmd[0]=='systemctl' for cmd in calls))

    def test_udp_wire_boundary_requires_confirmation_before_stop(self):
        result,calls=self.execute(running=True,udp_upgrade=True)
        self.assertEqual(result['error'],'udp-peers-required')
        self.assertFalse(any(cmd[0]=='systemctl' for cmd in calls))

    def test_udp_wire_upgrade_preserves_implicit_morph_defaults_and_rolls_back(self):
        result,_=self.execute(running=True,udp_upgrade=True,udp_ready=True)
        self.assertEqual(result['morphSettings'],{'morph':1,'grade':'full','cipher':'chacha'})
        self.assertTrue(self.execute(running=True,udp_upgrade=True,udp_ready=True,fail_start=True)[0]['rolledBack'])
