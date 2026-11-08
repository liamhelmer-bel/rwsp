import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from rwsp.identification import verify_selection
from rwsp.identification_prepare import prompt_metadata


class IdentificationPreparationTests(unittest.TestCase):
    def test_each_prompt_and_editor_contract_is_checked(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root/'prompt').write_bytes(b'RAW WEIGHTS\r\n')
            item = dict(path='prompt', prompt_sha256=hashlib.sha256(b'RAW WEIGHTS\r\n').hexdigest(),
                        prompt_tokens=100)
            items = [dict(item, id=str(i)) for i in range(4)]
            identity = dict(context_tokens=1000, model_alias='test', model_ids=['test'])
            protocol = dict(context_tokens=1000, model='test', max_new_tokens=32)
            with patch('rwsp.identification.ROOT', root):
                verify_selection(protocol, items, identity)
                for changed in [dict(identity, context_tokens=999), dict(identity, model_alias='other'),
                                dict(identity, model_ids=['other'])]:
                    with self.assertRaisesRegex(ValueError, 'model/context'):
                        verify_selection(protocol, items, changed)
                for index in range(4):
                    broken = [dict(i) for i in items]; broken[index]['prompt_sha256'] = 'changed'
                    with self.subTest(index=index), self.assertRaisesRegex(ValueError, 'prompt bytes'):
                        verify_selection(protocol, broken, identity)

    def test_template_and_tokenizer_payloads_and_mismatch_stop(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); (root/'prompt').write_bytes(b'RAW\r\nWEIGHTS')
            item = dict(id='a', path='prompt', prompt_sha256='source', prompt_tokens=2,
                        rendered_template_sha256=hashlib.sha256(b'RENDERED').hexdigest())
            with patch('rwsp.identification_prepare.ROOT', root), patch('rwsp.identification_prepare.request_json') as request:
                request.side_effect = [{'prompt': 'RENDERED'}, {'tokens': [1, 2]}]
                self.assertEqual(prompt_metadata('http://127.0.0.1:8000', item)['prompt_tokens'], 2)
                calls = request.call_args_list
                self.assertEqual(calls[0].args[2], {'messages': [
                    {'role': 'system', 'content': "Answer the user's request."},
                    {'role': 'user', 'content': 'RAW\r\nWEIGHTS'}],
                    'add_generation_prompt': True, 'chat_template_kwargs': {'enable_thinking': True}})
                self.assertEqual(calls[1].args[2], {'content': 'RENDERED', 'add_special': False,
                                                  'parse_special': True, 'with_pieces': False})
                self.assertTrue(all('/chat/' not in c.args[0] for c in calls))
                request.reset_mock(); request.side_effect = [{'prompt': 'CHANGED'}]
                with self.assertRaisesRegex(ValueError, 'template changed'):
                    prompt_metadata('http://127.0.0.1:8000', item)
                self.assertEqual(request.call_count, 1)
                request.side_effect = [{'prompt': 'RENDERED'}, {'tokens': [1]}]
                with self.assertRaisesRegex(ValueError, 'token count changed'):
                    prompt_metadata('http://127.0.0.1:8000', item)

                for invalid in [[True, 2], [-1, 2], ['1', 2]]:
                    request.side_effect = [{'prompt': 'RENDERED'}, {'tokens': invalid}]
                    with self.subTest(tokens=invalid), self.assertRaisesRegex(ValueError, 'token count changed'):
                        prompt_metadata('http://127.0.0.1:8000', item)
