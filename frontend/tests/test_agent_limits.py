"""An agent that never voluntarily stops must still terminate within its budgets."""

import unittest
from unittest.mock import patch

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage
from langchain_core.tools import StructuredTool

from research.agents import build_reader_agent, build_search_agent


class LoopingToolModel(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


class AgentLimitTests(unittest.TestCase):
    def exercise_loop(self, tool_name, factory, tool_factory, budget, recursion_limit):
        executions = []

        def execute(value: str) -> str:
            executions.append(value)
            return '{"status":"read","content":"Actual source evidence with enough content."}'

        tool = StructuredTool.from_function(execute, name=tool_name, description='A bounded test tool')
        replies = [AIMessage(content='', tool_calls=[{'name': tool_name, 'args': {'value': 'same request'}, 'id': f'call-{index}'}])
                   for index in range(20)]
        with patch('research.agents.get_llm', return_value=LoopingToolModel(responses=replies)), \
             patch(tool_factory, return_value=tool):
            agent = factory()
            result = agent.invoke({'messages': [('user', 'Keep calling the tool')]},
                                  config={'recursion_limit': recursion_limit},
                                  output_keys=['messages', 'run_model_call_count'])
        self.assertEqual(len(executions), budget)
        self.assertLessEqual(result['run_model_call_count'], budget + 1)
        self.assertIn('limit', result['messages'][-1].content.lower())
        self.assertTrue(any(getattr(message, 'name', '') == tool_name for message in result['messages']))

    def test_reader_repeated_cached_read_loop_terminates(self):
        self.exercise_loop('scrape_url', lambda: build_reader_agent(['https://docs.python.org/']),
                           'research.agents.build_bounded_scrape_tool', 8, 96)

    def test_search_repeated_query_loop_terminates(self):
        self.exercise_loop('web_search', lambda: build_search_agent(['docs.python.org']),
                           'research.agents.build_bounded_search_tool', 2, 64)


if __name__ == '__main__':
    unittest.main()
