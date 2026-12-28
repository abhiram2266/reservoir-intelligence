"""List / extract chosen members of a remote zip using HTTP byte ranges (only the needed bytes are downloaded).
usage: remote_zip.py URL list | remote_zip.py URL get OUTDIR NAME_SUBSTRING..."""
import sys, io, zipfile, urllib.request, zlib, struct, os, time
UA = "reservoir-intelligence/0.1 (research tool)"
class HF(io.RawIOBase):
    def __init__(s, url):
        # signed storage links expire in seconds, so every read goes through the stable URL (redirect followed each time)
        r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA, "Range": "bytes=0-0"}), timeout=120)
        s.url, s.size, s.pos = url, int(r.headers["Content-Range"].split("/")[1]), 0
    def seekable(s): return True
    def readable(s): return True
    def tell(s): return s.pos
    def seek(s, o, w=0): s.pos = o if w == 0 else (s.pos + o if w == 1 else s.size + o); return s.pos
    def read(s, n=-1):
        if n < 0: n = s.size - s.pos
        if n == 0: return b""
        for k in range(8):
            try:
                req = urllib.request.Request(s.url, headers={"User-Agent": UA, "Range": f"bytes={s.pos}-{s.pos+n-1}"})
                b = urllib.request.urlopen(req, timeout=300).read(); s.pos += len(b); return b
            except Exception as e: print("retry", e, flush=True); time.sleep(10*(k+1))
        raise IOError("range read failed")
url, cmd = sys.argv[1], sys.argv[2]
z = zipfile.ZipFile(HF(url))
if cmd == "list":
    for i in z.infolist(): print(f"{i.compress_size:>12} {i.file_size:>12} {i.filename}")
else:
    out = sys.argv[3]
    for i in z.infolist():
        if any(k in i.filename for k in sys.argv[4:]):
            dst = os.path.join(out, os.path.basename(i.filename))
            if os.path.exists(dst) and os.path.getsize(dst) == i.file_size: print("HAVE", dst); continue
            # read the compressed member in 32 MB chunks
            h = z.fp; h.seek(i.header_offset); hd = h.read(30); nl, el = struct.unpack("<HH", hd[26:30])
            h.seek(i.header_offset + 30 + nl + el); d = zlib.decompressobj(-15) if i.compress_type == 8 else None
            left = i.compress_size
            with open(dst + ".tmp", "wb") as f:
                while left:
                    c = h.read(min(left, 32 << 20)); left -= len(c); f.write(d.decompress(c) if d else c)
                    print(f"{i.filename}: {i.compress_size-left}/{i.compress_size}", flush=True)
                if d: f.write(d.flush())
            os.replace(dst + ".tmp", dst); print("GOT", dst, os.path.getsize(dst), "want", i.file_size, flush=True)
