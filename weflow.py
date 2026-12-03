"""Independent client for the historical WeFlow HTTP API. Never accesses WeChat DB."""
import json, time, threading
from urllib.parse import urlsplit
import httpx

def loopback(url):
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or p.hostname not in ("127.0.0.1", "localhost", "::1") or p.username or p.password or p.query or p.fragment:
        raise ValueError("仅允许本机 HTTP(S) 服务")
    return url.rstrip("/")

class WeFlow:
    def __init__(self, base, token, transport=None):
        self.base = loopback(base)
        self.client = httpx.Client(base_url=self.base, headers={"Authorization": "Bearer " + token},
                                   timeout=15, follow_redirects=False, trust_env=False, transport=transport)
    def close(self):
        self.client.close()
    def get(self, route, **params):
        r = self.client.get(route, params=params)
        r.raise_for_status()
        d = r.json()
        if not isinstance(d, dict) or d.get("success") is False:
            raise RuntimeError("WeFlow 返回失败")
        return d
    def probe(self):
        if self.get("/health").get("status") != "ok":
            raise RuntimeError("健康检查失败")
        data = self.get("/api/v1/sessions", limit=1)
        if not isinstance(data.get("sessions"), list):
            raise RuntimeError("接口结构不兼容")
    def sessions(self, keyword=""):
        return self.get("/api/v1/sessions", keyword=keyword, limit=200).get("sessions", [])
    def history(self, session, start, end):
        offset = 0
        all_rows = []
        while True:
            d = self.get("/api/v1/messages", talker=session, start=str(start), end=str(end), limit=200, offset=offset)
            rows = d.get("messages")
            if not isinstance(rows, list) or any(not isinstance(x, dict) for x in rows):
                raise RuntimeError("消息接口结构不兼容")
            all_rows.extend(rows)
            if not d.get("hasMore"):
                return sorted(all_rows, key=lambda x: int(x.get("createTime") or 0))
            if not rows or offset > 20000:
                raise RuntimeError("分页异常，未推进同步水位")
            offset += len(rows)
    def listen(self, stop, wake, watch, status):
        """SSE wakeup only; sender identity and dedup come from history API."""
        delay = 1
        while not stop.is_set():
            try:
                with self.client.stream("GET", "/api/v1/push/messages", timeout=httpx.Timeout(35, connect=5)) as r:
                    r.raise_for_status()
                    if "text/event-stream" not in r.headers.get("content-type", ""):
                        raise RuntimeError("SSE 接口不可用")
                    status("SSE 已连接")
                    delay = 1
                    wake.set()
                    data = []
                    for line in r.iter_lines():
                        if stop.is_set():
                            return
                        if line.startswith("data:"):
                            data.append(line[5:].lstrip())
                        elif not line and data:
                            try:
                                e = json.loads("\n".join(data))
                                if e.get("sessionId") in watch() and e.get("event") in ("message.new", "message.revoke"):
                                    wake.set()
                            except (ValueError, AttributeError):
                                pass
                            data.clear()
                raise RuntimeError("SSE 已结束")
            except Exception:
                status("SSE 未连接；历史轮询补偿")
                wake.set()
                stop.wait(delay)
                delay = min(delay * 2, 60)
