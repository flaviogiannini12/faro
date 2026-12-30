"""Local equivalent of preview; never serves the private DB."""
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import argparse
import sys
from urllib.parse import urlsplit
p=argparse.ArgumentParser();p.add_argument("stage");p.add_argument("--port",type=int,default=8091);args=p.parse_args()
stage=Path(args.stage).resolve()
sys.path.insert(0,str(stage/"api"))
from recommend import handler
class Preview(handler,SimpleHTTPRequestHandler):
    def __init__(self,*a,**kw):
        super().__init__(*a,directory=str(stage/"public"),**kw)
    def do_GET(self):
        if urlsplit(self.path).path.rstrip("/") == "/api/recommend":
            return handler.do_GET(self)
        return SimpleHTTPRequestHandler.do_GET(self)
    def do_POST(self):
        if urlsplit(self.path).path.rstrip("/") == "/api/recommend":
            return handler.do_POST(self)
        self.reply(404,{"error":"Not found"})
ThreadingHTTPServer(("127.0.0.1",args.port),Preview).serve_forever()
