import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch

from agent.langchain_framework import LangChainRAG
from tests.agent_fixtures import FakeToolModel, responses

EVALUATION_DIR = Path(__file__).resolve().parents[1] / 'evaluation'
with patch.object(sys, 'path', [str(EVALUATION_DIR), *sys.path]):
    import run_answers_gen


class AnswerGenerationTests(unittest.TestCase):
    @patch.dict(os.environ, {'DASHSCOPE_MODEL': 'test-model', 'LANGSMITH_TRACING': 'false'})
    def test_concurrent_questions_have_independent_records(self):
        rows = [{'id': label, 'question': f'问题{label}'} for label in 'ABCD']
        documents = {row['id']: {'知识点内容': row['question']} for row in rows}
        assistants = []
        searches = Barrier(2, timeout=10)

        def create_assistant():
            assistant = LangChainRAG()
            assistants.append(assistant)
            return assistant

        def search(query, course):
            searches.wait()
            return [{'知识点id': 'k1', '主题': query}]

        with (
            TemporaryDirectory() as directory,
            patch('agent.langchain_framework.init_chat_model',
                  side_effect=lambda **kwargs: FakeToolModel(messages=iter(responses()))),
            patch('agent.langchain_tools.get_index') as get_index,
            patch.object(run_answers_gen, 'LangChainRAG', side_effect=create_assistant),
            patch.object(run_answers_gen, 'tqdm'),
        ):
            get_index.return_value.search.side_effect = search
            output = Path(directory) / 'answers.csv'
            errors = Path(directory) / 'errors.csv'
            run_answers_gen.run_generation(rows, documents, output, errors, max_workers=2)
            saved = run_answers_gen.read_csv(output, run_answers_gen.FIELDS)
            self.assertEqual([row['id'] for row in saved], list('ABCD'))

        self.assertEqual(len(assistants), len(rows))
        self.assertEqual(len({actor.session_id for actor in assistants}), len(rows))
        questions = []
        for actor in assistants:
            self.assertIsNotNone(actor.session_id)
            self.assertEqual(len(actor.call_record), 2)
            self.assertEqual(len(actor.tool_record), 1)
            for record in actor.call_record + actor.tool_record:
                self.assertEqual(record.session_id, actor.session_id)
            self.assertEqual(actor.call_record[0].question, actor.call_record[1].question)
            questions.append(actor.call_record[0].question)
        self.assertCountEqual(questions, [row['question'] for row in rows])
