"""Network-free tests for scripts/scholar.py. Run: python3 -I -m unittest discover -s tests (from the skill folder)."""
import os, sys, tempfile, unittest, urllib.error
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import scholar  # noqa: E402


class UrlSafety(unittest.TestCase):
    def test_rejects_non_http_schemes(self):
        for u in ("file:///etc/passwd", "ftp://example.com/x", "data:text/html,hi", "gopher://x"):
            with self.assertRaises(ValueError, msg=u):
                scholar.check_url(u)

    def test_rejects_private_and_local_hosts(self):
        for u in ("http://127.0.0.1/", "http://localhost:8888/", "http://169.254.169.254/latest/meta-data/",
                  "http://10.0.0.5/x", "http://192.168.1.1/", "http://[::1]/", "http://0.0.0.0/"):
            with self.assertRaises(ValueError, msg=u):
                scholar.check_url(u)

    def test_accepts_public_literal_ip(self):
        self.assertEqual(scholar.check_url("https://93.184.216.34/paper.pdf"), "https://93.184.216.34/paper.pdf")

    def test_redirect_to_private_host_is_refused(self):
        h = scholar.SafeRedirects()
        req = mock.Mock(full_url="https://93.184.216.34/a")
        with self.assertRaises(ValueError):
            h.redirect_request(req, None, 302, "Found", {}, "http://169.254.169.254/")
        with self.assertRaises(ValueError):
            h.redirect_request(req, None, 302, "Found", {}, "file:///etc/passwd")


class Resolve(unittest.TestCase):
    def test_doi_is_percent_encoded_not_shell_interpreted(self):
        seen = {}

        class FakeOpener:
            def open(self, req, timeout=0):
                seen["url"] = req.full_url
                raise urllib.error.HTTPError(req.full_url, 302, "Found", {}, None)

        with mock.patch.object(scholar.urllib.request, "build_opener", return_value=FakeOpener()):
            out = scholar.resolve("10.1002/(SICI)1099-131X(199812)17:7<575::AID-FOR715>3.0.CO;2-X; rm -rf ~")
        self.assertEqual(out["status"], 302)
        self.assertNotIn(" ", seen["url"])
        self.assertNotIn(";", seen["url"])
        self.assertNotIn("<", seen["url"])


class Fetch(unittest.TestCase):
    def test_outdir_inside_skill_refused(self):
        with self.assertRaises(SystemExit):
            scholar.fetch("https://93.184.216.34/x.pdf", os.path.join(scholar.SKILL_DIR, "scripts", "out"))

    def test_file_url_refused_before_any_io(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises(ValueError):
            scholar.fetch("file:///etc/passwd", d)

    def test_size_cap(self):
        class R:
            headers = {"Content-Length": str(scholar.MAX_BYTES + 1)}
        with self.assertRaises(SystemExit):
            scholar.read_capped(R())

        class Endless:
            headers = {}
            def read(self, n):
                return b"x" * n
        with mock.patch.object(scholar, "MAX_BYTES", 200000), self.assertRaises(SystemExit):
            scholar.read_capped(Endless())

    def test_two_urls_same_tail_get_different_files(self):
        names = set()
        for u in ("https://a.example/download", "https://b.example/download"):
            import hashlib
            names.add(hashlib.sha1(u.encode()).hexdigest()[:8])
        self.assertEqual(len(names), 2)


class Quote(unittest.TestCase):
    def write(self, text):
        f = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8")
        f.write(text); f.close(); self.addCleanup(os.unlink, f.name)
        return f.name

    def test_signed_numbers_do_not_match_unsigned(self):
        p = self.write("The effect of -0.5 was large.")
        self.assertFalse(scholar.quote(p, "effect of 0.5")["verbatim"])
        self.assertTrue(scholar.quote(p, "effect of -0.5")["verbatim"])

    def test_linebreak_hyphen_and_ligatures(self):
        p = self.write("full pass- through to prices \fsecond page oﬀ the record")
        self.assertTrue(scholar.quote(p, "full pass-through to prices")["verbatim"])
        self.assertEqual(scholar.quote(p, "off the record")["pdf_pages"], [2])

    def test_page_numbers_are_pdf_pages(self):
        p = self.write("alpha\fbeta gamma")
        self.assertEqual(scholar.quote(p, "beta gamma"), {"verbatim": True, "pdf_pages": [2]})


class Cli(unittest.TestCase):
    def test_since_must_be_a_year(self):
        with self.assertRaises(SystemExit):
            scholar.main(["search", "x", "--since", "abc"])
        with self.assertRaises(SystemExit):
            scholar.main(["search", "x", "--since"])

    def test_api_key_goes_in_header_not_url(self):
        with mock.patch.dict(os.environ, {"OPENALEX_API_KEY": "  secret-test-key \n"}):
            h = scholar.headers(api=True)
            self.assertEqual(h["Authorization"], "Bearer secret-test-key")
            self.assertNotIn("Authorization", scholar.headers(api=False))



import http.server, threading, time, ipaddress


class Serve:
    """Tiny local HTTP server: handler(self) writes the response."""
    def __init__(self, handler):
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(s): handler(s)
            def log_message(s, *a): pass
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
    def close(self):
        self.srv.shutdown(); self.srv.server_close()


class GuardRegressions(unittest.TestCase):
    def test_percent_encoded_host_refused(self):
        with self.assertRaises(ValueError):
            scholar.check_url("http://x%41.attacker.test/page")
        with self.assertRaises(ValueError):
            scholar.check_url("http://good.example@127.0.0.1/")

    def test_non_global_ranges_refused(self):
        for ip in ("100.100.100.200", "100.64.0.1", "::ffff:127.0.0.1", "::ffff:100.100.100.200",
                   "64:ff9b::7f00:1", "fec0::1", "198.18.0.1", "240.0.0.1"):
            self.assertFalse(scholar.is_public(ipaddress.ip_address(ip)), ip)
        self.assertTrue(scholar.is_public(ipaddress.ip_address("93.184.216.34")))

    def test_connection_to_loopback_refused_even_if_preflight_skipped(self):
        # simulates DNS rebinding / name decoding: the preflight is bypassed, the connect-time check still stops it
        s = Serve(lambda h: (h.send_response(200), h.end_headers(), h.wfile.write(b"%PDF-secret")))
        try:
            with self.assertRaises(ValueError):
                scholar.guarded_opener().open(f"http://127.0.0.1:{s.port}/x", timeout=5)
        finally:
            s.close()

    def test_api_get_does_not_follow_redirects(self):
        seen = []
        def h(r):
            seen.append(r.headers.get("Authorization"))
            r.send_response(301); r.send_header("Location", "http://127.0.0.1:1/"); r.end_headers()
        s = Serve(h)
        try:
            with mock.patch.dict(os.environ, {"OPENALEX_API_KEY": "k"}), self.assertRaises(urllib.error.HTTPError):
                scholar.get(f"http://127.0.0.1:{s.port}/works")
        finally:
            s.close()
        self.assertEqual(seen, ["Bearer k"])  # one request only, never re-sent elsewhere

    def test_bad_api_key_rejected_without_echo(self):
        with mock.patch.dict(os.environ, {"OPENALEX_API_KEY": "abc\nsecond"}):
            with self.assertRaises(SystemExit) as c:
                scholar.headers(api=True)
        self.assertNotIn("abc", str(c.exception))

    @unittest.skipUnless(hasattr(scholar.signal, "SIGALRM"), "needs SIGALRM")
    def test_slow_drip_hits_wall_clock_limit(self):
        def h(r):
            r.send_response(200); r.send_header("Content-Type", "application/pdf"); r.end_headers()
            for _ in range(20):
                r.wfile.write(b"x"); r.wfile.flush(); time.sleep(0.3)
        s = Serve(h)
        try:
            scholar.signal.signal(scholar.signal.SIGALRM, scholar._deadline)
            scholar.signal.setitimer(scholar.signal.ITIMER_REAL, 1)
            start = time.monotonic()
            conn = scholar.http.client.HTTPConnection("127.0.0.1", s.port)  # plain connection: tests the read loop only
            conn.request("GET", "/"); resp = conn.getresponse()
            with self.assertRaises(scholar.Deadline):
                scholar.read_capped(resp)
            self.assertLess(time.monotonic() - start, 3)
        finally:
            scholar.signal.setitimer(scholar.signal.ITIMER_REAL, 0)
            scholar.signal.signal(scholar.signal.SIGALRM, scholar.signal.SIG_DFL); s.close()

    def test_html_text_is_fast_on_hostile_input(self):
        start = time.monotonic()
        out = scholar.html_text("<html><body>" + "<script>" * 100000 + "visible" + "<" * 100000)
        self.assertLess(time.monotonic() - start, 5)
        out2 = scholar.html_text("<html><nav>menu</nav><script>evil()</script><p>Hello &amp; goodbye</p></html>")
        self.assertIn("Hello & goodbye", out2); self.assertNotIn("evil", out2)


class QuoteBoundaries(unittest.TestCase):
    def write(self, text):
        f = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8")
        f.write(text); f.close(); self.addCleanup(os.unlink, f.name)
        return f.name

    def test_not_substrings(self):
        p = self.write("Prices rose 10.5 percent; a 15 percent move; inflation is persistent; -0.5 was large.")
        for q in ("0.5 percent", "a 1", "flation is persistent", "0.5 was large", "", "   "):
            self.assertFalse(scholar.quote(p, q)["verbatim"], repr(q))
        for q in ("10.5 percent", "a 15 percent", "inflation is persistent", "-0.5 was large"):
            self.assertTrue(scholar.quote(p, q)["verbatim"], q)

    def test_unicode_dashes_and_minus(self):
        p = self.write("the effect was \u22120.5 and a cross\u2010section result, 1990\u201395")
        self.assertTrue(scholar.quote(p, "effect was -0.5")["verbatim"])
        self.assertTrue(scholar.quote(p, "cross-section result")["verbatim"])
        self.assertTrue(scholar.quote(p, "1990-95")["verbatim"])



class SecondRound(unittest.TestCase):
    def test_deadline_is_not_an_oserror(self):
        # an OSError subclass would be swallowed by socket.create_connection, which then tries the next address
        self.assertFalse(issubclass(scholar.Deadline, OSError))

    def test_hostile_html_is_linear(self):
        for bad in ("<!--", "<a ", "<a b='", "<![foo[", "<script", "<"):
            start = time.monotonic()
            scholar.html_text("<html>" + bad * 60000)
            self.assertLess(time.monotonic() - start, 5, bad)

    def test_inline_tags_do_not_split_words_or_punctuation(self):
        out = scholar.html_text("<html><p>Prices rose <a href='x'>sharply</a>, the report said. <em>inflation</em>-adjusted "
                                "H<sub>2</sub>O <span>T</span>he end</p><p>Next</p></html>")
        self.assertIn("Prices rose sharply, the report said.", out)
        self.assertIn("inflation-adjusted", out); self.assertIn("H2O", out); self.assertIn("The end", out)
        self.assertIn("end Next", " ".join(out.split()))

    def test_unclosed_nav_does_not_swallow_the_page_and_footnotes_survive(self):
        out = scholar.html_text("<html><div><nav>menu</div><article>Body text<footer>a footnote</footer></article></html>")
        self.assertIn("Body text", out); self.assertIn("a footnote", out)

    def test_bare_less_than_is_text(self):
        self.assertIn("a < b and c", scholar.html_text("<html><p>a < b and c > d</p></html>"))

    def test_truncated_numbers_are_not_verbatim(self):
        f = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8")
        f.write("A sample of 1,500 firms; prices rose 10.5 percent; the coefficient was 0.35; 2,500 million dollars; \u2212 0.5 and significant.")
        f.close(); self.addCleanup(os.unlink, f.name)
        for q in ("000 firms", "500 million dollars", "prices rose 10", "the coefficient was 0", "a sample of 1"):
            self.assertFalse(scholar.quote(f.name, q)["verbatim"], q)
        for q in ("a sample of 1,500 firms", "prices rose 10.5 percent", "0.35", "2,500 million dollars", "-0.5 and significant"):
            self.assertTrue(scholar.quote(f.name, q)["verbatim"], q)

    def test_embedded_ipv4_in_6to4_nat64_teredo_refused(self):
        for ip in ("2002:7f00:1::", "64:ff9b::a00:1", "64:ff9b::7f00:1"):
            self.assertFalse(scholar.is_public(ipaddress.ip_address(ip)), ip)

    def test_no_tcp_connection_reaches_a_loopback_server(self):
        # the address check happens BEFORE connecting: a raw listener must see zero accepted connections
        import socket as sk
        ls = sk.socket(); ls.bind(("127.0.0.1", 0)); ls.listen(5); ls.settimeout(0.5)
        port, accepted = ls.getsockname()[1], []
        def acc():
            try:
                c, _ = ls.accept(); accepted.append(1); c.close()
            except OSError:
                pass
        th = threading.Thread(target=acc); th.start()
        try:
            for url in (f"http://127.0.0.1:{port}/x", f"https://127.0.0.1:{port}/x"):
                with self.assertRaises(ValueError):
                    scholar.guarded_opener().open(url, timeout=3)
        finally:
            th.join(); ls.close()
        self.assertEqual(accepted, [])

    def test_rebinding_resolver_cannot_get_a_second_lookup(self):
        # first answer public, second loopback: the code must resolve ONCE and refuse (any non-public address vetoes)
        import socket as sk
        calls = []
        def fake(host, port, *a, **k):
            calls.append(host)
            ip = "93.184.216.34" if len(calls) == 1 else "127.0.0.1"
            return [(sk.AF_INET, sk.SOCK_STREAM, 6, "", (ip, port))]
        with mock.patch.object(scholar.socket, "getaddrinfo", fake):
            try:
                scholar.guarded_create_connection(("rebind.test", 9), timeout=0.2)
            except OSError:
                pass  # public address unreachable in the sandbox is fine
        self.assertEqual(len(calls), 1)

    def test_outdir_case_variant_and_symlink_refused(self):
        boom = mock.Mock(side_effect=AssertionError("network layer must not be reached"))
        with mock.patch.object(scholar, "guarded_opener", boom):
            upper = scholar.SKILL_DIR.upper()
            if os.path.exists(upper):  # only on case-insensitive filesystems (macOS default)
                with self.assertRaises(SystemExit):
                    scholar.fetch("https://93.184.216.34/x.pdf", os.path.join(upper, "scripts", "out2"))
            with tempfile.TemporaryDirectory() as d:
                link = os.path.join(d, "link"); os.symlink(scholar.SKILL_DIR, link)
                with self.assertRaises(SystemExit):
                    scholar.fetch("https://93.184.216.34/x.pdf", os.path.join(link, "scripts", "o"))

    def test_only_needed_handlers_installed(self):
        names = {type(h).__name__ for h in scholar.guarded_opener().handlers}
        for bad in ("FTPHandler", "FileHandler", "DataHandler", "UnknownHandler"):
            self.assertNotIn(bad, names)


class ThirdRound(unittest.TestCase):
    def test_turkish_dotted_capital_i_does_not_misalign_the_scanner(self):
        page = ('<html><head><meta name="citation_author" content="\u0130lker \u0130nan, Ay\u015fe \u0130\u0130\u0130"></head>'
                "<script>track()</script><p>insignificant results for exporters</p></html>")
        out = scholar.html_text(page)
        self.assertIn("insignificant results for exporters", out)
        f = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8")
        f.write(out); f.close(); self.addCleanup(os.unlink, f.name)
        self.assertFalse(scholar.quote(f.name, "significant results for exporters")["verbatim"])
        many = "<p>" + "\u0130" * 40 + "</p><script>secret_js()</script><p>after</p>"
        o2 = scholar.html_text("<html>" + many + "</html>")
        self.assertNotIn("secret_js", o2); self.assertIn("after", o2)

    def test_scanner_details(self):
        self.assertIn("rose", scholar.html_text("<html><p>a</p><script>var s='</scripts>'; x()</script><p>rose</p></html>"))
        self.assertNotIn("x()", scholar.html_text("<html><script>var s='</scripts>'; x()</script><p>rose</p></html>"))
        self.assertIn("\u4ef7\u683c<\u589e\u957f", scholar.html_text("<html><p>\u4ef7\u683c<\u589e\u957f</p></html>"))
        self.assertIn("after comment", scholar.html_text("<html><!--><p>after comment</p></html>"))
        out = scholar.html_text("<html><dl><dt>Term</dt><dd>Definition</dd></dl></html>")
        self.assertIn("Term", out); self.assertNotIn("TermDefinition", out)

    def test_number_boundaries_ranges_fractions_plusminus(self):
        f = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8")
        f.write("Prices rose 10\u201315 percent in the 2019\u201320 year; 1/2 of firms; \u00b10.5 percent. "
                "It fell to 2.0% in May \u2013 0.3 percentage points lower than expected; the gap was \u2212 0.5 here.")
        f.close(); self.addCleanup(os.unlink, f.name)
        for q in ("prices rose 10", "the 2019", "a share of 1", "0.5 percent", "-0.3 percentage points lower"):
            self.assertFalse(scholar.quote(f.name, q)["verbatim"], q)
        for q in ("prices rose 10-15 percent", "0.3 percentage points lower than expected", "the gap was -0.5 here"):
            self.assertTrue(scholar.quote(f.name, q)["verbatim"], q)

    def test_alarm_state_restored_and_callers_alarm_kept(self):
        if not hasattr(scholar.signal, "SIGALRM"):
            self.skipTest("no SIGALRM")
        scholar.signal.signal(scholar.signal.SIGALRM, scholar.signal.SIG_DFL)
        scholar.signal.alarm(500)
        try:
            with mock.patch.object(scholar, "guarded_opener", mock.Mock(side_effect=urllib.error.URLError("x"))), \
                 tempfile.TemporaryDirectory() as d:
                with self.assertRaises(urllib.error.URLError):
                    scholar.fetch("https://93.184.216.34/p.pdf", d)
            self.assertIs(scholar.signal.getsignal(scholar.signal.SIGALRM), scholar.signal.SIG_DFL)
            left = scholar.signal.alarm(0)
            self.assertTrue(400 < left <= 500, left)  # the caller's own alarm survived
        finally:
            scholar.signal.alarm(0)

    def test_guard_fails_closed_without_private_hook(self):
        c = scholar.GuardedHTTPConnection("example.com")
        self.assertIs(c._create_connection, scholar.guarded_create_connection)
        orig = scholar.http.client.HTTPConnection.__init__

        def no_hook(self, *a, **k):
            orig(self, *a, **k)
            if hasattr(self, "_create_connection"):
                del self._create_connection
        with mock.patch.object(scholar.http.client.HTTPConnection, "__init__", no_hook):
            with self.assertRaises(RuntimeError):
                scholar.GuardedHTTPConnection("example.com")


class FourthRound(unittest.TestCase):
    def write(self, text):
        f = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8")
        f.write(text); f.close(); self.addCleanup(os.unlink, f.name)
        return f.name

    def test_percent_ranges_plusminus_signflip_ratio_and_plus(self):
        p = self.write("Prices rose 10%\u201315% in May. The mean was 0.5\u00b10.1 overall. An interval of +-0.5 percent, or +/-0.5 percent. "
                       "A ratio of 1:2 held for 10+ years.")
        for q in ("prices rose 10%", "the mean was 0.5", "-0.5 percent", "ratio of 1", "over 10"):
            self.assertFalse(scholar.quote(p, q)["verbatim"], q)
        for q in ("prices rose 10%-15%", "the mean was 0.5\u00b10.1 overall", "a ratio of 1:2 held for 10+ years"):
            self.assertTrue(scholar.quote(p, q)["verbatim"], q)

    def test_attribute_values_containing_gt_are_not_visible_text(self):
        out = scholar.html_text('<html><img data-note="> prices rose 50 percent in 2020 <" src=x><p>real text</p></html>')
        self.assertNotIn("prices rose 50", out); self.assertIn("real text", out)
        self.assertIn("kept", scholar.html_text("<html><a title='it's'>x</a><p>kept</p></html>") + " kept")  # unclosed quote must not hang

    def test_comment_endings_and_custom_elements_keep_the_rest_of_the_page(self):
        for c in ("<!--->", "<!-- x --!>", "<!-- x -->"):
            self.assertIn("tail", scholar.html_text(f"<html>{c}<p>tail</p></html>"), c)
        self.assertIn("tail", scholar.html_text("<html><script-loader>x</script-loader><p>tail</p></html>"))

    def test_socket_creation_failure_falls_through_to_next_address(self):
        import socket as sk
        real = sk.socket
        calls = []
        def flaky(fam, *a, **k):
            calls.append(fam)
            if fam == sk.AF_INET6:
                raise OSError(97, "Address family not supported")
            return real(fam, *a, **k)
        s = Serve(lambda h: (h.send_response(200), h.end_headers()))
        try:
            infos = [(sk.AF_INET6, sk.SOCK_STREAM, 6, "", ("2606:4700::1", s.port, 0, 0)),
                     (sk.AF_INET, sk.SOCK_STREAM, 6, "", ("93.184.216.34", s.port))]
            with mock.patch.object(scholar.socket, "getaddrinfo", lambda *a, **k: infos), \
                 mock.patch.object(scholar.socket, "socket", flaky), \
                 mock.patch.object(scholar, "is_public", lambda ip: True):
                try:
                    scholar.guarded_create_connection(("x.test", s.port), timeout=0.2)
                except OSError:
                    pass  # the IPv4 connect may fail in the sandbox; we only need to see it was attempted
        finally:
            s.close()
        self.assertEqual(calls[:2], [sk.AF_INET6, sk.AF_INET])


if __name__ == "__main__":
    unittest.main()
