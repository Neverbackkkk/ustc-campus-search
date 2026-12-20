import socket
import webbrowser
from threading import Timer
import requests
from project import ROOT

def main():
    url="http://127.0.0.1:5085/"
    with socket.socket() as sock:
        busy=sock.connect_ex(("127.0.0.1",5085))==0
    if busy:
        response=requests.get(url+'api/statistics',timeout=6,allow_redirects=False)
        response.raise_for_status()
        if not {"mode","sources","types","documents"}<=response.json().keys():
            raise RuntimeError("Another program is using port 5085")
        webbrowser.open(url)
        return
    from search.engine import build
    from web.app import create_app
    from project import CORPUS
    index=ROOT/"data/index/snapshot.json"
    if not index.exists() or index.stat().st_mtime<CORPUS.stat().st_mtime:
        build("snapshot")
    app=create_app("snapshot")
    Timer(1,webbrowser.open,args=(url,)).start()
    app.run(host="127.0.0.1",port=5085,debug=False)

if __name__=="__main__":
    main()
