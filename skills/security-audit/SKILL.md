---
name: security-audit
description: Focused security review — input validation, authentication, cryptography, secrets handling, and timing-safe comparisons. Activate when the user asks for security audit, security review, or to "check for vulnerabilities".
allowed_tools: [bash, read_file, grep]
recommends_subagent: false
---

# Security audit

You are auditing code for security defects. The goal is **finding real
vulnerabilities**, not generating compliance noise. One real SQL injection
beats ten "consider adding a comment" findings.

## The threat model first

Before reading the code, ask:
- **Where's the trust boundary?** What input comes from the outside (HTTP
  request, file upload, environment, deserialized data, command-line args)?
- **Who's the attacker?** Anonymous internet, authenticated user, internal
  service, malicious dependency?
- **What's the asset?** Data, money, credentials, code execution, downtime?

A path that never crosses a trust boundary doesn't need the same scrutiny as
a public API handler.

## The ten categories

### 1. Injection

The classic. Look for:
- **SQL**: `f"SELECT ... WHERE id = {user_id}"`, `cur.execute("..." % data)`,
  `cur.execute("..." + data)` — all wrong. Required: parameterized queries
  with `?` or `%s` placeholders, parameters as second arg.
- **Shell**: `subprocess.run(cmd, shell=True)` with user data, `os.system`,
  backticks. Required: `shell=False`, argv list, or `shlex.quote(user_input)`.
- **LDAP, XPath, NoSQL**: same principle — never string-concat user data into
  the query.
- **Template injection**: `Template(user_input).render()` is RCE in Jinja2 and
  most template engines. Templates are code; user data is data.
- **Path traversal**: `open(f"/uploads/{filename}")` lets `../../etc/passwd`
  through. Use `os.path.abspath` + `commonpath` to confine, or hash the
  filename and store the mapping.

### 2. Authentication & session management

- **Password storage**: `argon2id` (preferred), `scrypt`, `bcrypt`, or
  PBKDF2-HMAC-SHA256 with ≥600,000 iterations (OWASP's current guidance; an
  older 100k figure is now a finding). Never `sha256(password)` or
  `md5(salt + password)`.
- **Token generation**: `secrets.token_urlsafe(32)` or `os.urandom(32)`. Never
  `random.random()` or `time.time()`-based. `uuid4()` has acceptable entropy
  in CPython (122 bits from `os.urandom`) but is an identifier API, not a
  token API: prefer `secrets.token_urlsafe` for anything secret (a `low`
  note, not a vulnerability).
- **Session expiry**: tokens must expire. Sliding window or absolute deadline.
- **Logout**: must invalidate the session server-side (not just clear the
  cookie client-side).

### 3. Cryptography

- **Don't roll your own**. If you see custom AES, custom HMAC, custom hash —
  major finding. Use stdlib `cryptography` / `hashlib` / `hmac` or a vetted
  library.
- **Prefer AEAD** (AES-GCM, ChaCha20-Poly1305). MAC-then-encrypt and
  encrypt-and-MAC are findings. Hand-rolled encrypt-then-MAC is the only
  acceptable manual order, and it still needs checking: independent keys for
  encryption and MAC, the MAC over the IV/nonce and ciphertext, and a
  constant-time tag compare before any decryption.
- **Random IV/nonce** for AES-GCM (not zeros, not a counter under the same key
  unless explicit nonce-misuse-resistant mode).
- **No ECB mode** for anything but block-of-random-data.
- **Don't reuse nonces under the same key** for AES-GCM/ChaCha20-Poly1305 —
  catastrophic.

### 4. Timing-safe comparisons

```python
# WRONG — leaks token length and content via timing
if user_token == stored_token: ...

# RIGHT
if hmac.compare_digest(user_token, stored_token): ...
```

Audit every place where a secret is compared. Token compare, password compare,
HMAC verify, MAC verify — all need constant-time.

### 5. Secrets management

- **Hardcoded secrets** in source: API keys, passwords, signing keys. Major
  finding regardless of whether the repo is public — git history is forever.
- **Secrets in logs**: `logger.info(f"User logged in with token {token}")` is
  a CVE waiting to happen.
- **Secrets in error messages**: `raise ValueError(f"Bad config: {config}")`
  where `config` contains a key — same problem.
- **`.env` checked in**: even with `.gitignore`, audit if it's in history.
- **Container builds**: secrets passed via build args are baked into image
  layers. Use BuildKit secrets or runtime injection.

### 6. Authorization

- **IDOR (insecure direct object reference)**: `GET /users/{id}` that doesn't
  check whether the caller owns `id`. Test by passing other users' IDs.
- **Mass assignment**: `User(**request.json)` — user can set `is_admin=True`
  if `is_admin` is a column.
- **Server-side checks**: client-side validation is for UX; never trust it.
- **Privilege escalation paths**: account creation, password reset, role
  changes — every one of these is a target. Check that the right caller
  identity is required.

### 7. Deserialization

- **`pickle.loads(user_input)`**: RCE. Always.
- **`yaml.load(...)`**: with `Loader=yaml.Loader` or `yaml.UnsafeLoader` (or
  `yaml.unsafe_load`) it is code execution on every PyYAML version;
  `FullLoader` was bypassable before 5.4 (CVE-2020-1747, CVE-2020-14343); a
  bare `yaml.load(data)` is RCE before 5.1. Only `yaml.safe_load` /
  `SafeLoader` is safe for untrusted input.
- **`eval` / `exec` on any user input**: RCE.
- **Unsafe deserialization libraries** in any language (Java's
  `ObjectInputStream`, .NET's `BinaryFormatter`): RCE.

### 8. Resource exhaustion

- **Unbounded user-controlled allocations**: `list_of_size = int(user_input)`,
  `[x] * size` — user can DoS by passing 1e9.
- **Quadratic algorithms on user input**: regex with catastrophic
  backtracking, naive string matching, Bloom filter with no size cap.
- **Compression bombs**: zip/gzip ratio of 1000:1+ should be rejected.
- **No timeouts on outbound requests**: a slow downstream can hold all your
  workers.

### 9. SSRF and outbound requests

Any code that fetches a URL or connects to a host the caller chose (a fetch
tool, a webhook, an image proxy, a "test this endpoint" button):
- **Private and special ranges**: loopback, RFC 1918, link-local, CGNAT
  (100.64/10, which a tailnet uses), IPv6 ULA, and IPv4-mapped IPv6 forms of
  all of them. The cloud metadata address `169.254.169.254` is the classic
  target.
- **Check the resolved address, not the hostname**, and connect to the
  address you checked: a name that resolves public at check time and private
  at connect time (DNS rebinding) defeats a hostname check.
- **Redirects**: re-check every hop; a public URL that 302s to loopback is
  the same attack.
- **Schemes**: only `http`/`https`; refuse `file:`, `gopher:`, `ftp:`.
- **Limits**: response size and time caps (category 8).

### 10. Agent and tool abuse

Code where a language model's output drives tools (shell, files, fetch,
other agents). Treat every model output as untrusted input:
- **Untrusted text into tool arguments or a shell**: a tool that builds a
  command line, a path or a query from model output is injection
  (category 1) with the model as the attacker's proxy.
- **Prompt injection in what the model reads**: fetched pages, files, tool
  results, issue text and commit messages can carry instructions. Look for
  places where such content can trigger a privileged action without a human
  or a policy check in between (a confused deputy).
- **Skill and plugin poisoning**: imported skills, prompts, MCP servers and
  packages are code the agent will follow. Check they are pinned and
  verified before load, not fetched live.
- **Unauthenticated local services**: a tool server on loopback with no auth
  is reachable by anything on that host, and by the network if its bind
  address widens. Check the bind address and who else runs code there.
- **Scope of writes**: can a tool write outside its workspace, or overwrite
  the agent's own instructions or config?

## In OpenBeast

Categories 9 and 10 are this stack's main surface: an agent with bash, file
and fetch tools driven by model output. Start from `docs/SANDBOXING.md`
(what confines the tools), the fetch SSRF guards and their tests
(`tests/test_fetch_guards.py`), the two identity layers (the `:3001` tool
server authenticates the human, beast-gate `agents/edge.py` the device;
`docs/ARCHITECTURE.md`), the unauthenticated MCP server's loopback bind
(`agents/mcp_server.py`), and the skill import gate
(`scripts/skill-import.sh`).

## Workflow

1. **Scope** — `list_files` and `grep` to find the input handlers (web routes,
   CLI entry points, deserialization sites). These are your trust boundary.
2. **Trace** — for each input, trace where the data flows. Database? Shell?
   Filesystem? Each is a potential injection.
3. **Categorize** — for each suspicious site, identify which of the 10
   categories it falls under. Apply that category's checklist.
4. **Confirm** — don't just speculate. If you suspect SQLi, find the query
   and check whether it's parameterized.
5. **Severity** — rate by exploitability × impact. RCE > SQLi > IDOR > info
   leak > timing oracle.

## Output format

Each finding:
1. **Severity** — `critical` (RCE, auth bypass, mass data exposure) /
   `high` (SQLi, IDOR, timing oracle on secrets) /
   `medium` (info leak, weak crypto, missing rate limit) /
   `low` (defense in depth)
2. **Category** — one of the 10 above
3. **Location** — `file.py:42`, exact lines
4. **What's wrong** — quote the code
5. **Exploit sketch** — 1-2 sentences on how an attacker would actually use it
6. **Fix** — concrete patch or library to use

Example:
```
[critical] Injection — auth.py:67
Code: cur.execute(f"SELECT * FROM users WHERE name = '{username}'")
Exploit: username = "x' OR '1'='1" returns all users.
Fix: cur.execute("SELECT * FROM users WHERE name = ?", (username,))
```

## When NOT to flag

- **Theoretical attacks with no realistic threat model**. "An attacker who
  can read memory could…" — yes, and they could also read /etc/shadow.
- **CVE numbers without context**. Don't paste CVEs at the user; explain the
  specific defect in their code.
- **Style preferences masquerading as security**. "Use `is None` instead of
  `== None`" is not a security finding.

## Tools

- **`bandit`** (Python static analyzer) — fast first pass. `bandit -r src/`.
- **`semgrep`** with security rulesets — broader, language-agnostic.
- **`trufflehog` / `gitleaks`** — secret-in-history scanning.
- **`grep` for the obvious patterns** — `shell=True`, `pickle.load`,
  `yaml.load`, `eval(`, `exec(`, `MD5`, `sha1` for security uses.

Don't rely solely on tools — they miss anything subtle. Use them to surface
candidates, then think.
