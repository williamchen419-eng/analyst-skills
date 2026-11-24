#!/usr/bin/env python3
"""Scholarly lookups for the finding-credible-sources skill. Python 3 standard library only.

  scholar.py search "query" [n] [--since YEAR] [--cites]   OpenAlex title+abstract search (relevance; --cites = most-cited first)
  scholar.py meta DOI                            venue, type, citations, retraction, OA PDF
  scholar.py cites DOI [n] [--recent | --newest] works citing DOI, most-cited (--recent: most-cited among roughly the last 3 calendar years; --newest: newest first)
  scholar.py resolve DOI                         does doi.org know this DOI? (prints the HTTP status; 302 = it resolves, 404 = it does not)
  scholar.py fetch URL OUTDIR                    download ONE public http(s) PDF (page-marked text) or HTML page (text)
  scholar.py quote TEXTFILE "quote"              is the quote verbatim in the text? which PDF page?

Network: search/meta/cites contact only api.openalex.org; resolve contacts only doi.org; fetch contacts the URL you give it
(public http/https hosts only; private, loopback and link-local addresses are refused, including on redirects).
Your search terms are sent to OpenAlex. Fetch one document at a time; never bulk-download.
OpenAlex without a key has a small shared daily budget (HTTP 429 when it runs out). Set OPENALEX_API_KEY (free OpenAlex account)
to send a key; it goes in an Authorization header, never in the URL.
Downloaded PDFs and pages are untrusted data: OUTDIR must be a fresh folder outside this skill.
PDF text needs `swift` (macOS, Xcode Command Line Tools) or `pdftotext` (poppler) on PATH.
"""
import time, datetime, hashlib, html, http.client, ipaddress, json, os, re, shutil, signal, socket, ssl, subprocess, sys
import unicodedata, urllib.error, urllib.parse, urllib.request

OA = "https://api.openalex.org"
UA = "finding-credible-sources/1.0 (single-document research reading-list tool)"
HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.realpath(os.path.dirname(HERE))
FIELDS = ("id,doi,display_name,publication_year,cited_by_count,is_retracted,type,"
          "primary_location,best_oa_location,authorships,biblio")
MAX_BYTES = 50 * 1024 * 1024   # download cap
MAX_SECONDS = 120              # hard wall-clock limit for one fetch (open + read), enforced with SIGALRM where available
MAX_HTML_CHARS = 5_000_000     # text-conversion cap


def headers(api=False):
    h = {"User-Agent": UA}
    key = os.environ.get("OPENALEX_API_KEY", "").strip()
    if api and key:
        if not re.fullmatch(r"[A-Za-z0-9._~+/=-]+", key):
            sys.exit("OPENALEX_API_KEY has unexpected characters; not sending it")
        h["Authorization"] = f"Bearer {key}"
    return h


def get(url):
    opener = urllib.request.build_opener(NoRedirects)  # the key must never follow a redirect to another host
    with opener.open(urllib.request.Request(url, headers=headers(api=True)), timeout=30) as r:
        return json.load(r)


# ---- URL safety for fetch ------------------------------------------------

# ranges some Python versions still call "global" but that are not the public internet
EXTRA_BLOCKED = [ipaddress.ip_network(n) for n in (
    "100.64.0.0/10",   # carrier-grade NAT (Tailscale, some cloud metadata addresses)
    "198.18.0.0/15",   # benchmarking
    "192.0.0.0/24", "192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24",
    "fec0::/10",       # deprecated site-local
)]


def is_public(ip):
    """True only for globally routable addresses (also checks the IPv4 inside an IPv4-mapped IPv6 address)."""
    mapped = getattr(ip, "ipv4_mapped", None)
    if mapped is not None and not is_public(mapped):
        return False
    if any(ip in n for n in EXTRA_BLOCKED if n.version == ip.version):
        return False
    if ip.version == 6:
        if ip in ipaddress.ip_network("64:ff9b::/96") and not is_public(ipaddress.ip_address(int(ip) & 0xFFFFFFFF)):
            return False  # NAT64 wrapping a private IPv4 address
        if ip.sixtofour is not None and not is_public(ip.sixtofour):
            return False
        if ip.teredo is not None and not all(is_public(x) for x in ip.teredo):
            return False
    return bool(ip.is_global) and not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
                                       or ip.is_multicast or ip.is_unspecified)


def check_url(url):
    """Early, friendly checks: public http(s) hosts only. The connection itself is re-checked on the address it
    actually reaches (see GuardedHTTPConnection), which is what stops DNS rebinding and name-decoding tricks."""
    p = urllib.parse.urlparse(url)
    if p.scheme not in ("http", "https"):
        raise ValueError(f"only http/https URLs are allowed (got {p.scheme or 'none'}:)")
    if not p.hostname:
        raise ValueError("URL has no host")
    if "%" in p.netloc or "@" in p.netloc:
        raise ValueError("percent-encoding or credentials in the host part of the URL are not allowed")
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except socket.gaierror as e:
        raise ValueError(f"cannot resolve host {p.hostname}: {e}")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if not is_public(ip):
            raise ValueError(f"refusing non-public address {ip} for host {p.hostname}")
    return url


def guarded_create_connection(address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None, *a, **k):
    """Resolve ONCE, refuse if ANY address is non-public, then connect only to those vetted addresses (no TCP/TLS
    bytes ever reach an internal host, and the error text does not reveal which internal ports are open)."""
    host, port = address
    infos = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)
    for _fam, _typ, _proto, _, sa in infos:
        if not is_public(ipaddress.ip_address(sa[0].split("%")[0])):
            raise ValueError(f"refusing non-public address for host {host}")
    err = None
    for fam, typ, proto, _, sa in infos:
        sock = None
        try:
            sock = socket.socket(fam, typ, proto)
            if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
                sock.settimeout(timeout)
            if source_address:
                sock.bind(source_address)
            sock.connect(sa)
            return sock
        except OSError as e:
            if sock is not None:
                sock.close()
            err = e
        except BaseException:
            if sock is not None:
                sock.close()  # e.g. the wall-clock Deadline fired mid-connect
            raise
    raise err or OSError(f"cannot connect to {host}")


def check_peer(sock):
    ip = ipaddress.ip_address(sock.getpeername()[0].split("%")[0])
    if not is_public(ip):
        sock.close()
        raise ValueError(f"refusing to connect to non-public address {ip}")


class GuardedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        if not hasattr(self, "_create_connection"):  # private http.client hook; fail closed if a future Python drops it
            raise RuntimeError("http.client no longer has _create_connection; refusing to fetch without the address check")
        self._create_connection = guarded_create_connection

    def connect(self):
        super().connect()
        check_peer(self.sock)


class GuardedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        if not hasattr(self, "_create_connection"):  # private http.client hook; fail closed if a future Python drops it
            raise RuntimeError("http.client no longer has _create_connection; refusing to fetch without the address check")
        self._create_connection = guarded_create_connection

    def connect(self):
        super().connect()
        check_peer(self.sock)


class GuardedHTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(GuardedHTTPConnection, req)


class GuardedHTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(self):
        super().__init__(context=ssl.create_default_context())

    def https_open(self, req):
        return self.do_open(GuardedHTTPSConnection, req, context=self._context)


class SafeRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers_, newurl):
        check_url(urllib.parse.urljoin(req.full_url, newurl))
        return super().redirect_request(req, fp, code, msg, headers_, newurl)


class NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def guarded_opener():
    """No proxies (the peer must be the real server), no unchecked redirects, peer address checked on every connect."""
    d = urllib.request.OpenerDirector()  # only the handlers we need: no FTP, file: or data: handlers exist at all
    for h in (urllib.request.ProxyHandler({}), GuardedHTTPHandler(), GuardedHTTPSHandler(), SafeRedirects(),
              urllib.request.HTTPDefaultErrorHandler(), urllib.request.HTTPErrorProcessor()):
        d.add_handler(h)
    return d


def read_capped(r):
    """Read in chunks, enforcing a size cap (the wall-clock limit is enforced by fetch via SIGALRM)."""
    length = r.headers.get("Content-Length")
    if length and length.isdigit() and int(length) > MAX_BYTES:
        sys.exit(f"refusing to download {int(length)} bytes (cap {MAX_BYTES})")
    chunks, total = [], 0
    reader = getattr(r, "read1", r.read)
    while True:
        chunk = reader(65536)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_BYTES:
            sys.exit(f"download exceeded {MAX_BYTES} bytes; stopped")
        chunks.append(chunk)
    return b"".join(chunks)


class Deadline(Exception):
    """Not an OSError on purpose: socket.create_connection swallows OSError and tries the next address."""


def _deadline(_signum, _frame):
    raise Deadline(f"fetch took longer than {MAX_SECONDS}s; stopped")


# ---- OpenAlex lookups ----------------------------------------------------

def row(w):
    src = ((w.get("primary_location") or {}).get("source") or {})
    oa = (w.get("best_oa_location") or {})
    b = (w.get("biblio") or {})
    authors = ", ".join(a["author"]["display_name"] for a in (w.get("authorships") or [])[:4])
    return {
        "title": w.get("display_name"), "year": w.get("publication_year"), "authors": authors,
        "doi": (w.get("doi") or "").replace("https://doi.org/", ""),
        "venue": src.get("display_name"), "venue_type": src.get("type"), "work_type": w.get("type"),
        "volume": b.get("volume"), "issue": b.get("issue"),
        "pages": "-".join(x for x in (b.get("first_page"), b.get("last_page")) if x) or None,
        "venue_lists": src.get("listed_in") or [], "cited_by": w.get("cited_by_count"),
        "retracted": w.get("is_retracted"),
        "oa_pdf": oa.get("pdf_url") or oa.get("landing_page_url"),
    }


def search(q, n=10, since=None, by_cites=False):
    # title+abstract only: full-text search matches any paper that says "survey" somewhere
    f = f"title_and_abstract.search:{urllib.parse.quote(q)}"
    f += f",from_publication_date:{int(since)}-01-01" if since else ""
    sort = "cited_by_count:desc" if by_cites else "relevance_score:desc"
    url = f"{OA}/works?filter={f}&sort={sort}&per_page={n}&select={FIELDS}"
    return [row(w) for w in get(url)["results"]]


def meta(doi):
    return row(get(f"{OA}/works/doi:{urllib.parse.quote(doi)}?select={FIELDS}"))


def cites(doi, n=10, recent=False, newest=False):
    wid = get(f"{OA}/works/doi:{urllib.parse.quote(doi)}?select=id")["id"].rsplit("/", 1)[-1]
    f = f"cites:{wid}"
    sort = "cited_by_count:desc"
    if recent or newest:  # from Jan 1 two calendar years ago: roughly the last 3 years
        f += f",from_publication_date:{datetime.date.today().year - 2}-01-01"
    if newest:
        sort = "publication_date:desc"
    url = f"{OA}/works?filter={f}&sort={sort}&per_page={n}&select={FIELDS}"
    return [row(w) for w in get(url)["results"]]


def resolve(doi):
    """HTTP status of https://doi.org/<DOI> without following the redirect (302 = resolves, 404 = unknown)."""
    url = "https://doi.org/" + urllib.parse.quote(doi, safe="/")
    opener = urllib.request.build_opener(NoRedirects)
    try:
        with opener.open(urllib.request.Request(url, headers=headers()), timeout=30) as r:
            status = r.status
    except urllib.error.HTTPError as e:
        status = e.code
    return {"doi": doi, "status": status,
            "note": "302 means the DOI exists; also compare `meta` title with the cited title"}


# ---- fetch and quote -----------------------------------------------------

def pdf_to_text(pdf, txt):
    """swift/PDFKit on macOS, else (or if swift fails) pdftotext from poppler."""
    swift, poppler = shutil.which("swift"), shutil.which("pdftotext")
    if swift:
        try:
            subprocess.run([swift, os.path.join(HERE, "pdftext.swift"), pdf, txt], check=True, timeout=MAX_SECONDS)
            return
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
            if not poppler:
                raise
    if poppler:
        subprocess.run([poppler, pdf, txt], check=True, timeout=MAX_SECONDS)  # pages are separated by form feeds
    else:
        sys.exit("PDF saved but no text extractor found: install swift (macOS Xcode CLT) or pdftotext (poppler)")


BLOCK_TAGS = {"dt", "dd", "dl", "main", "aside", "caption", "title", "p", "div", "br", "li", "ul", "ol", "tr", "td", "th", "table", "blockquote", "section", "article",
              "header", "footer", "nav", "h1", "h2", "h3", "h4", "h5", "h6", "hr", "pre", "figure", "figcaption"}
_ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")
_TAG = re.compile(r"/?\s*([a-z][^\s/>]*)")
_CEND = re.compile(r"--!?>")
_TAGEND = re.compile(r"[>\"']")


def html_text(page):
    """Visible text of an HTML page. A single forward scan (str.find only), so hostile input cannot make it
    super-linear. Drops script/style bodies and comments; adds a space only at block-level tags, so inline tags
    never split words or detach punctuation. Stops at the first unclosed construct."""
    s = page[:MAX_HTML_CHARS]
    low = s.translate(_ASCII_LOWER)  # str.lower() can change the length (e.g. U+0130), which would misalign positions
    out, i, n = [], 0, len(s)
    while i < n:
        j = s.find("<", i)
        if j < 0:
            out.append(s[i:])
            break
        out.append(s[i:j])
        nxt = s[j + 1:j + 2]
        if not ((nxt.isascii() and nxt.isalpha()) or nxt in ("/", "!", "?")):
            out.append("<")  # a bare "<" in text, not a tag
            i = j + 1
            continue
        if s.startswith("<!-->", j):
            i = j + 5
            continue
        if s.startswith("<!--->", j):
            i = j + 6
            continue
        if s.startswith("<!--", j):
            m = _CEND.search(s, j + 4)
            if not m:
                break
            i = m.end()
            continue
        # end of tag: the first ">" that is not inside a quoted attribute value (stops at an unclosed quote)
        pos, k = j + 1, -1
        while True:
            m = _TAGEND.search(s, pos)
            if not m:
                break
            if m.group() == ">":
                k = m.start()
                break
            q = s.find(m.group(), m.end())
            if q < 0:
                break
            pos = q + 1
        if k < 0:
            break
        m = _TAG.match(s[j + 1:j + 60].lower())
        name = m.group(1) if m else ""
        closing = s[j + 1:j + 2] == "/"
        if name in ("script", "style") and not closing:
            c = low.find("</" + name, k)
            while c >= 0 and low[c + 2 + len(name):c + 3 + len(name)] not in (">", "/", " ", "\t", "\n", "\r", "\f"):
                c = low.find("</" + name, c + 2)  # "</scripts" inside JavaScript does not end the script
            if c < 0:
                break
            k2 = low.find(">", c)
            i = (k2 + 1) if k2 >= 0 else n
            continue
        if name in BLOCK_TAGS:
            out.append(" ")
        i = k + 1
    return html.unescape("".join(out)).replace("\f", " ")


def inside_skill(outdir):
    """True if outdir is the skill folder or inside it, however spelled (symlinks, case variants on APFS)."""
    p = outdir
    while True:
        if os.path.exists(p) and os.path.samestat(os.stat(p), os.stat(SKILL_DIR)):
            return True
        parent = os.path.dirname(p)
        if parent == p:
            return False
        p = parent


def fetch(url, outdir):
    check_url(url)
    outdir = os.path.realpath(outdir)
    if inside_skill(outdir):
        sys.exit("OUTDIR must be outside the skill folder")
    os.makedirs(outdir, exist_ok=True)
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", url.rsplit("/", 1)[-1])[:60] or "doc"
    stem = stem[:-4] if stem.endswith(".pdf") else stem
    stem += "-" + hashlib.sha1(url.encode()).hexdigest()[:8]   # different URLs never share a file
    pdf = os.path.join(outdir, stem + ".pdf")
    txt = os.path.join(outdir, stem + ".txt")
    armed, old, pending, t0 = False, None, 0, time.monotonic()
    if hasattr(signal, "SIGALRM"):
        try:
            old = signal.signal(signal.SIGALRM, _deadline)
            pending = signal.alarm(MAX_SECONDS)  # seconds left on a caller's own alarm, if any
            armed = True
        except ValueError:  # not the main thread: no wall-clock alarm available
            armed = False
    try:
        with guarded_opener().open(urllib.request.Request(url, headers=headers()), timeout=20) as r:
            data = read_capped(r)
    finally:
        if armed:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, old if old is not None else signal.SIG_DFL)
            if pending:
                signal.alarm(max(1, pending - int(time.monotonic() - t0)))
    if not data.startswith(b"%PDF"):  # an HTML page (blog, letter, abstract page): keep its text as one "page"
        page = data[:MAX_HTML_CHARS].decode("utf-8", "replace")
        if "<html" not in page[:2000].lower():
            sys.exit(f"neither PDF nor HTML ({len(data)} bytes); try another copy, or WebFetch for the abstract")
        text = html_text(page)
        with open(txt, "w", encoding="utf-8") as f:
            f.write(text)
        return {"html": url, "text": txt, "pages": 1}
    with open(pdf, "wb") as f:
        f.write(data)
    pdf_to_text(pdf, txt)
    with open(txt, encoding="utf-8", errors="replace") as f:
        body = f.read()
    out = {"pdf": pdf, "text": txt, "pages": body.rstrip("\f\n ").count("\f") + 1}
    if not body.strip():
        out["warning"] = "no text extracted (scanned, encrypted or locked PDF?); do not quote from it"
    return out


def norm(s):
    s = unicodedata.normalize("NFKC", s).lower()  # ligatures: "oﬀ" -> "off"
    s = re.sub("\u2212\\s+(?=\\d)", "\u2212", s)  # a real minus sign followed by a space: "− 0.5" is -0.5 (a spaced en dash is NOT a minus)
    s = s.replace("\u00ad", "")  # soft hyphen
    s = re.sub("[\u2010\u2011\u2013\u2212]", "-", s)  # hyphen, non-breaking hyphen, en dash, minus sign
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = re.sub("[\u200b\u200c\u200d\ufeff]", "", s)  # zero-width characters
    s = s.replace("\u2012", "-").replace("\u02bc", "'")
    s = re.sub(r"(?<=[a-z])-\s*(?=[a-z])", "", s)  # "pass- through" (line break) = "pass-through"; "-0.5" keeps its sign
    return re.sub(r"\s+", " ", s).strip()


def quote(textfile, q):
    """Case, whitespace and letter-hyphen differences are ignored; the quote must start and end on a word boundary
    and a signed or decimal number must match whole. Pages are PDF page numbers, not printed ones."""
    with open(textfile, encoding="utf-8", errors="replace") as f:
        pages = f.read().split("\f")
    nq = norm(q)
    if not nq:
        return {"verbatim": False, "error": "empty quote"}
    starts_num = nq[0].isdigit() or (nq[0] in "-+." and nq[1:2].isdigit())
    ends_num = nq[-1].isdigit() or (nq[-1] == "%" and nq[-2:-1].isdigit())
    head = r"(?<![\w.,:\-+\u00b1/])" if starts_num else r"(?<![\w\-])"
    tail = r"(?!\w|[.,/:\-+\u00b1%]\d|[+\u00b1])" if ends_num else r"(?!\w)"
    pat = re.compile(head + re.escape(nq) + tail)
    hits = [i + 1 for i, p in enumerate(pages) if pat.search(norm(p))]
    if not hits and pat.search(norm(" ".join(pages))):
        return {"verbatim": True, "pdf_pages": [], "note": "spans a page break"}
    return {"verbatim": bool(hits), "pdf_pages": hits}


def main(a):
    if not a:
        sys.exit(__doc__)
    cmd = a[0]
    by_cites, recent, newest = "--cites" in a, "--recent" in a, "--newest" in a
    a = [x for x in a if x not in ("--cites", "--recent", "--newest")]
    since = None
    if "--since" in a:
        i = a.index("--since")
        if i + 1 >= len(a) or not a[i + 1].isdigit():
            sys.exit("--since needs a year, e.g. --since 2021")
        since = a[i + 1]
        a = a[:i] + a[i + 2:]
    try:
        if cmd == "search" and len(a) >= 2:
            out = search(a[1], int(a[2]) if len(a) > 2 else 10, since, by_cites)
        elif cmd == "meta" and len(a) >= 2:
            out = meta(a[1])
        elif cmd == "cites" and len(a) >= 2:
            out = cites(a[1], int(a[2]) if len(a) > 2 else 10, recent, newest)
        elif cmd == "resolve" and len(a) >= 2:
            out = resolve(a[1])
        elif cmd == "fetch" and len(a) >= 3:
            out = fetch(a[1], a[2])
        elif cmd == "quote" and len(a) >= 3:
            out = quote(a[1], a[2])
        else:
            sys.exit(__doc__)
    except urllib.error.HTTPError as e:
        hint = " (daily budget used up: set OPENALEX_API_KEY, or finish with WebSearch)" if e.code == 429 else ""
        sys.exit(f"HTTP {e.code} {e.reason} from {e.url}{hint}")
    except urllib.error.URLError as e:
        sys.exit(f"network error: {e.reason}")
    except ValueError as e:
        sys.exit(f"error: {e}")
    except subprocess.CalledProcessError:
        sys.exit("PDF text extraction failed (corrupt or unsupported PDF?)")
    except subprocess.TimeoutExpired:
        sys.exit("PDF text extraction took too long; stopped")
    except (Deadline, TimeoutError, http.client.HTTPException, OSError) as e:
        sys.exit(f"error: {e}")
    print(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
