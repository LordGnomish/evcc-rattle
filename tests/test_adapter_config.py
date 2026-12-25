import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"simulator"))
from energy_mcp import load_config

class ConfigTest(unittest.TestCase):
    def test_config_loaded_over_actual_stdio_entry(self):
        path=ROOT/"examples/energy-config.json"
        snapshots=load_config(path)
        self.assertEqual(list(snapshots),["example-config"])
        msgs=[
            {"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"test","version":"1"}}},
            {"jsonrpc":"2.0","method":"notifications/initialized"},
            {"jsonrpc":"2.0","id":2,"method":"tools/list"},
            {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"get_energy_state","arguments":{"snapshot_id":"example-config"}}},
            {"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"get_energy_state","arguments":{"snapshot_id":"winter-grid"}}}
        ]
        p=subprocess.run([sys.executable,"-I",str(ROOT/"simulator/energy_mcp.py"),"--config",str(path)],input="\n".join(map(json.dumps,msgs))+"\n",text=True,capture_output=True,check=True)
        replies=list(map(json.loads,p.stdout.splitlines()))
        self.assertEqual(replies[1]["result"]["tools"][0]["inputSchema"]["properties"]["snapshot_id"]["enum"],["example-config"])
        self.assertEqual(replies[2]["result"]["structuredContent"]["state"]["headroom_w"],4000)
        self.assertTrue(replies[3]["result"]["isError"])

    def test_reject_live_and_malformed_config(self):
        base=json.loads((ROOT/"examples/energy-config.json").read_text())
        for change in ({"synthetic":False},{"schema_version":True},{"unknown_endpoint":"127.0.0.1"},
                       {"snapshots":[{**base["snapshots"][0],"headroom_w":True}]},
                       {"snapshots":[{**base["snapshots"][0],"headroom_w":-1}]},
                       {"snapshots":[base["snapshots"][0],base["snapshots"][0]]}):
            with tempfile.TemporaryDirectory() as td:
                p=Path(td)/"config.json";p.write_text(json.dumps({**base,**change}))
                with self.assertRaises(ValueError):
                    load_config(p)

if __name__=="__main__":
    unittest.main()
