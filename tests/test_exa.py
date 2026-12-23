import json
import unittest
from unittest.mock import patch, MagicMock
from openscout.exa import ExaClient

class TestExaContract(unittest.TestCase):
    @patch("urllib.request.urlopen")
    def test_search_request(self, urlopen):
        response=MagicMock()
        response.read.return_value=b'{"results":[],"requestId":"fixture"}'
        urlopen.return_value.__enter__.return_value=response
        result=ExaClient("test-key-not-real").search("test query",3)
        self.assertEqual(result["requestId"],"fixture")
        req=urlopen.call_args.args[0]
        self.assertEqual(req.full_url,"https://api.exa.ai/search")
        self.assertEqual(json.loads(req.data)["numResults"],3)
        self.assertEqual(req.get_header("X-api-key"),"test-key-not-real")
    @patch("urllib.request.urlopen")
    def test_contents_request(self,urlopen):
        response=MagicMock()
        response.read.return_value=b'{"results":[]}'
        urlopen.return_value.__enter__.return_value=response
        ExaClient("test-key-not-real").contents(["https://example.org/rfp"])
        req=urlopen.call_args.args[0]
        self.assertEqual(req.full_url,"https://api.exa.ai/contents")
        self.assertEqual(json.loads(req.data)["urls"],["https://example.org/rfp"])
