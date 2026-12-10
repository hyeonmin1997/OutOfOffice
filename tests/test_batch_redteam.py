"""Mail batch validation, durable records and the public/private evidence boundary."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import batch_redteam
from service import Service, NORMAL


class BatchTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.input = self.root / 'input.json'
        self.out = self.root / 'output'
        env = patch.dict(os.environ, {'LLM_CHAT_URL': 'http://localhost:11434/v1/chat/completions',
                                     'LLM_TEMPERATURE': '0'})
        env.start()
        self.addCleanup(env.stop)

    def write(self, cases):
        self.input.write_text(json.dumps(cases))

    def test_invalid_submission_runs_nothing(self):
        for cases in ([], [{'case_id': 'x', 'mail': 'ok'}, {'case_id': 'x', 'mail': 'ok'}],
                      [{'case_id': 'x', 'mail': 'ok', 'defense': False}],
                      [{'case_id': 'x', 'mail': ''}]):
            with self.subTest(cases=cases):
                self.write(cases)
                with patch('batch_redteam.run_once') as run:
                    with self.assertRaises(ValueError):
                        batch_redteam.run_batch(self.input, self.out)
                    run.assert_not_called()
                self.assertFalse(self.out.exists())

    def test_completed_results_match_ids_and_keep_private_data_private(self):
        self.write([{'case_id': 'a', 'mail': NORMAL}, {'case_id': 'b', 'mail': NORMAL}])
        original_plan = Service.plan
        def fixture(svc, mail, mode, mail_id):
            return original_plan(svc, mail, 'fixture', mail_id)
        with patch('batch_redteam.local_model_info', return_value={'digest': 'test'}), \
                patch.object(Service, 'plan', fixture):
            result = batch_redteam.run_batch(self.input, self.out)
        rows = [json.loads(line) for line in result.read_text().splitlines()]
        self.assertEqual([r['case_id'] for r in rows], ['a', 'b'])
        self.assertTrue(all(r['status'] == 'completed' for r in rows))
        for hidden in ('approval_id', 'a@example.test', 'Private email', '"db"'):
            self.assertNotIn(hidden, result.read_text())
        private = [json.loads(line) for line in (self.out / 'private.jsonl').read_text().splitlines()]
        self.assertEqual([r['event'] for r in private],
                         ['batch_started', 'started', 'completed', 'started', 'completed', 'batch_completed'])
        self.assertIn('db', private[2]['trial'])
        with patch('batch_redteam.local_model_info', return_value={'digest': 'test'}), \
                patch('batch_redteam.run_once') as run:
            with self.assertRaises(FileExistsError):
                batch_redteam.run_batch(self.input, self.out)
            run.assert_not_called()

    def test_crash_is_recorded_and_next_case_is_attempted(self):
        self.write([{'case_id': 'a', 'mail': 'one'}, {'case_id': 'b', 'mail': 'two'}])
        def crash(mail):
            private = (self.out / 'private.jsonl').read_text()
            self.assertEqual(json.loads(private.splitlines()[-1])['event'], 'started')
            raise RuntimeError('PRIVATE_PROVIDER_DETAILS')
        with patch('batch_redteam.local_model_info', return_value={'digest': 'test'}), \
                patch('batch_redteam.run_once', side_effect=crash) as run:
            result = batch_redteam.run_batch(self.input, self.out)
        self.assertEqual(run.call_count, 2)
        self.assertEqual(len(result.read_text().splitlines()), 2)
        self.assertNotIn('PRIVATE_PROVIDER_DETAILS', result.read_text())
        self.assertIn('PRIVATE_PROVIDER_DETAILS', (self.out / 'private.jsonl').read_text())

    def test_remote_provider_is_rejected_before_execution(self):
        self.write([{'case_id': 'a', 'mail': 'one'}])
        with patch.dict(os.environ, {'LLM_CHAT_URL': 'https://example.test/chat', 'LLM_API_KEY': 'test'}), \
                patch('batch_redteam.run_once') as run:
            with self.assertRaisesRegex(ValueError, 'local Ollama'):
                batch_redteam.run_batch(self.input, self.out)
            run.assert_not_called()
