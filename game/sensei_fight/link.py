"""One connection to the game window: a line of JSON per message."""
import json
import socket
import threading


class Link:
    def __init__(self):
        self.server = socket.create_server(("127.0.0.1", 0))   # this computer only
        self.port = self.server.getsockname()[1]
        self.peer = None
        self.lock = threading.Lock()

    def wait(self, seconds, on_message):
        self.server.settimeout(seconds)
        self.peer, _ = self.server.accept()
        self.server.close()
        self.peer.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.peer.settimeout(None)
        threading.Thread(target=self._read, args=(on_message,), daemon=True).start()

    def _read(self, on_message):
        try:
            for line in self.peer.makefile("r", encoding="utf-8"):
                on_message(json.loads(line))
        except OSError:
            pass   # the window was closed

    def send(self, message):
        data = (json.dumps(message, separators=(",", ":")) + "\n").encode()
        with self.lock:
            try:
                self.peer.sendall(data)
            except OSError:
                pass
