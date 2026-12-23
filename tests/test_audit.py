import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from fr_nir_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        subjects = ('French INSEE number', 'France INSEE number', 'French NIR', 'France NIR', 'fr.nir', 'French social security number', 'numero de securite sociale', 'fr nir')
        for subject in subjects:
            with self.subTest(subject=subject):
                self.assertEqual(claims('We validate ' + subject), (True, False))
                self.assertEqual(claims(subject + ' is verified'), (True, False))
                self.assertEqual(claims('We do not check ' + subject), (False, True))
        for subject in ('NIR', 'social security number'):
            self.assertEqual(claims('We validate ' + subject), (False, False))
        self.assertEqual(claims(prose('```\nvalidate French NIR\n```\n~~~\ncheck fr.nir\n~~~')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.fr.nir\nstdnum.fr.nir.validate(x)', 'import stdnum.fr.nir as c\nc.is_valid(x)', 'from stdnum.fr import nir as c\nc.validate(x)', 'from stdnum.fr.nir import validate as v\nv(x)', 'validate_fr_nir(x)', 'is_valid_french_nir(x)', 'check_france_insee_number(x)', 'verify_fr_nir(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('validate_nir(x)', 'validate_insee_number(x)', 'from stdnum.fr.nir import validate\nvalidate = other\nvalidate(x)', 'from stdnum.fr import nir as c\nc = other\nc.validate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)
        for module in ('stdnum.fr.accise', 'stdnum.fr.nif', 'stdnum.fr.siren', 'stdnum.fr.siret', 'stdnum.fr.tva', 'stdnum.fr.rcs', 'stdnum.pt.nir'):
            for source in (f'import {module}\n{module}.validate(x)', f'import {module} as c\nc.is_valid(x)', f'from {module} import validate as validate_fr_nir\nvalidate_fr_nir(x)'):
                self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate French NIR.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.fr.nir import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'fr_nir_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-fr-nir-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate French NIR.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.fr.nir import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-fr-nir-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'README.md').write_text('We check French NIR.\n')
            self.assertFalse(audit(root)['findings'])
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(subprocess.run(cmd[:-1] + [str(root / 'missing')], env=env, capture_output=True).returncode, 1)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'fr_nir_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))
        for args in (['audit', str(ROOT)], [str(ROOT)]):
            result = subprocess.run([sys.executable, '-m', 'fr_nir_validation_claim_audit'] + args, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        import pkgutil
        import stdnum.fr
        from stdnum.fr import nir
        self.assertTrue({'accise', 'nif', 'nir', 'rcs', 'siren', 'siret', 'tva'}.issubset({m.name for m in pkgutil.iter_modules(stdnum.fr.__path__)}))
        for name in ('compact', 'calc_check_digits', 'validate', 'is_valid', 'format'):
            self.assertTrue(callable(getattr(nir, name)))
        for name in ('calc_check_digit', 'checksum', 'info', 'split', 'mask', 'get_type'):
            self.assertFalse(hasattr(nir, name), name)

    def test_values(self):
        from stdnum.fr import nir
        for value, expected in (('295109912611193', '295109912611193'), ('2 95 10 99 126 111 93', '295109912611193'), ('2.95.10.99.126.111.93', '295109912611193'), (' 295109912611193 ', '295109912611193'), ('295109912611193\n', '295109912611193'), ('２９５１０９９１２６１１１９３', '295109912611193'), ('253072B07300470', '253072B07300470'), ('253072b07300470', '253072B07300470'), ('253072A07300443', '253072A07300443'), ('000000000000097', '000000000000097')):
            with self.subTest(value=value):
                self.assertEqual(nir.compact(value), expected)
                self.assertEqual(nir.validate(value), expected)
                self.assertTrue(nir.is_valid(value))
        for value in ('295-10', '295\t10'):
            self.assertEqual(nir.compact(value), value)
        for value, expected in (('2951099126111', '93'), ('295109912611193', '93'), ('253072B073004', '70'), ('253072A073004', '43'), ('0', '97'), ('29510', '75')):
            self.assertEqual(nir.calc_check_digits(value), expected)
        for value in ('', 'abc'):
            with self.assertRaises(ValueError):
                nir.calc_check_digits(value)
        for value, expected in (('295109912611193', '2 95 10 99 126 111 93'), ('295109912611199', '2 95 10 99 126 111 99'), ('253072B07300470', '2 53 07 2B 073 004 70'), ('', '      '), ('1', '1      '), ('ABC', 'A BC     ')):
            self.assertEqual(nir.format(value), expected)
        self.assertEqual(nir.format('295109912611193', '-'), '2-95-10-99-126-111-93')

    def test_errors(self):
        from stdnum.fr import nir
        from stdnum.exceptions import InvalidFormat, InvalidLength, InvalidChecksum
        cases = ((InvalidFormat, ('', ' ', '1', '1234567', '123452C78', '253072C07300443', '295-109912611193', '295\t109912611193', '29510991261119A', 'A95109912611193')), (InvalidLength, ('12345678', '29510991261119', '2951099126111930')), (InvalidChecksum, ('295109912611199', '100000000000097')))
        for error, values in cases:
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(error):
                        nir.validate(value)
                    self.assertFalse(nir.is_valid(value))
