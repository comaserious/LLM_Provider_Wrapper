"""Incremental native SSE capture; never reads ahead of the SDK consumer."""

import codecs
import json
import zlib

import httpx


def parse_sse(text):
    events = []
    name = None
    data = []

    def flush():
        nonlocal name, data
        if data:
            raw = "\n".join(data)
            try:
                value = json.loads(raw)
            except ValueError:
                value = raw
            events.append({"event": name, "data": value})
        name = None
        data = []

    for line in text.splitlines():
        if not line:
            flush()
        elif line.startswith("event:"):
            name = line[6:].lstrip()
        elif line.startswith("data:"):
            data.append(line[5:].lstrip())
    flush()
    return events


class SSECapture:
    def __init__(self):
        self.decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self.pending = ""
        self.lines = []

    def feed(self, chunk, *, final=False):
        self.pending += self.decoder.decode(chunk, final=final)
        result = []
        while "\n" in self.pending:
            line, self.pending = self.pending.split("\n", 1)
            line = line.removesuffix("\r")
            if line:
                self.lines.append(line)
            elif self.lines:
                result.extend(parse_sse("\n".join(self.lines)))
                self.lines.clear()
        if final:
            self.lines.append(self.pending)
            result.extend(parse_sse("\n".join(self.lines)))
            self.lines.clear()
            self.pending = ""
        return result


class ObservedStream(httpx.AsyncByteStream):
    def __init__(self, source, observe, encoding="identity"):
        self.source = source
        self.observe = observe
        self.capture = SSECapture()
        self.closed = False
        self.compression = None
        if encoding in {"gzip", "deflate"}:
            self.compression = zlib.decompressobj(31 if encoding == "gzip" else zlib.MAX_WBITS)
        elif encoding not in {"", "identity"}:
            raise ValueError("Unsupported stream content encoding")

    async def __aiter__(self):
        async for chunk in self.source:
            decoded = self.compression.decompress(chunk) if self.compression else chunk
            for event in self.capture.feed(decoded):
                await self.observe(event)
            yield chunk
        tail = self.compression.flush() if self.compression else b""
        for event in self.capture.feed(tail, final=True):
            await self.observe(event)

    async def aclose(self):
        if not self.closed:
            self.closed = True
            await self.source.aclose()
