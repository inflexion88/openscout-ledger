"""Test the actual MCP stdio transport, not just functions."""
import asyncio
import os
from pathlib import Path
import sys
import tempfile
import unittest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

class TestMCP(unittest.TestCase):
    def test_stdio(self):
        async def run(path):
            params=StdioServerParameters(command=sys.executable,args=["-m","openscout.server"],
                                         env={**os.environ,"OPENSCOUT_DB":str(path)})
            async with stdio_client(params) as (read,write):
                async with ClientSession(read,write) as session:
                    await session.initialize()
                    tools=await session.list_tools()
                    self.assertEqual(len(tools.tools),10)
                    result=await session.call_tool("create_watch",{"name":"test","query":"fictional bids"})
                    self.assertFalse(result.isError)
                    result=await session.call_tool("list_watches",{})
                    self.assertFalse(result.isError)
                    self.assertIn("fictional bids",str(result.content))
        with tempfile.TemporaryDirectory() as temp:
            asyncio.run(run(Path(temp)/"mcp.sqlite3"))
