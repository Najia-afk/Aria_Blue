# =============================================================================
# Aria Blue - Dashboard Portal
# Flask app with GraphQL, Grid, Search for Aria activities and records
# =============================================================================

from flask import Flask, render_template, make_response, request, Response, send_from_directory, jsonify, redirect, session
from flask_wtf.csrf import CSRFProtect
import json
import os
import re
import time
import logging
import requests as http_requests
import secrets
from urllib.parse import quote as url_quote, urlsplit, urlencode

_logger = logging.getLogger("aria.web")


def google_oauth_enabled() -> bool:
    return os.environ.get("GOOGLE_OAUTH_ENABLED", "false").lower() in {"1", "true", "yes"}


def google_oauth_settings() -> dict:
    allowed = {
        value.strip().lower()
        for value in os.environ.get("GOOGLE_OAUTH_ALLOWED_EMAILS", "").split(",")
        if value.strip()
    }
    return {
        "client_id": os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "").strip(),
        "client_secret": os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET", "").strip(),
        "redirect_uri": os.environ.get("GOOGLE_OAUTH_REDIRECT_URI", "").strip(),
        "allowed_emails": allowed,
    }


def _url_port(url: str, default: str) -> str:
    """Return the browser-visible host port, or a config default."""
    if not url:
        return default
    try:
        port = urlsplit(url).port
        return str(port) if port else default
    except ValueError:
        return default

# =============================================================================
# Navigation - the one registry of links (S-186). base.html draws the header of every page
# from it: a page that must be reachable from everywhere is added here and nowhere else.
# =============================================================================

def _link(label, href, *also, **extra):
    """One page. `also`: other paths that show the same page; it is marked as current on them too."""
    return {'label': label, 'href': href, 'also': also, **extra}


def _family(label, *pages):
    """Pages that belong together (15-M). The header shows a family as one entry, which leads to its
    first page; each of its pages shows the others as a strip of tabs under the header."""
    return {'label': label, 'pages': pages}


def _group(label, *families):
    """A menu of the header. A page given on its own is a family of one: it has no strip."""
    return {'label': label,
            'families': tuple(entry if 'pages' in entry else _family(entry['label'], entry) for entry in families)}


NAVIGATION = (
    _link('🏠 Home', '/'),
    _link('💬 Chat', '/chat/'),
    _group(
        'Memory',
        _link('🔎 Search', '/memory-search'),
        _family(
            '🗂️ Browse',
            _link('🧠 Memories', '/memories'),
            _link('🧬 Semantic', '/memory-explorer'),
            _link('📌 Working', '/working-memory'),
            _link('🗂️ By class', '/memory-browse'),
            _link('📚 Library', '/memory-library'),
            _link('📋 Records', '/records'),
        ),
        _family(
            '📓 Journal',
            _link('⚡ Activities', '/activities'),
            _link('💭 Thoughts', '/thoughts'),
            _link('🕒 Timeline', '/memory-timeline'),
        ),
        _family(
            '🕸️ Graphs',
            _link('🕸️ Knowledge graph', '/knowledge'),
            _link('🔗 Memory graph', '/memory-graph'),
            _link('🌌 Embedding clusters', '/embedding-explorer'),
        ),
        _family(
            '🩺 Health',
            _link('🩺 Memory health', '/memory-health'),
            _link('✅ Review queue', '/memory-review'),
            _link('🧹 Consolidation', '/memory-dashboard'),
            _link('💾 Memory cache', '/memory-cache'),
            _link('📈 Knowledge graph queries', '/knowledge-cache'),
        ),
    ),
    _group(
        'Work',
        _family(
            '🎫 Tickets',
            _link('🎫 Tickets', '/tickets'),
            _link('🎯 Sprint board', '/sprint-board', '/goals'),
            _link('💡 Proposals', '/proposals'),
        ),
        _family(
            '💡 Insights',
            _link('🎓 Lessons', '/lessons'),
            _link('🔍 Patterns', '/patterns'),
            _link('💜 Sentiment', '/sentiment'),
        ),
        _link('🎨 Creative Pulse', '/creative-pulse', '/activity-visualization'),
        _family(
            '📱 Social',
            _link('📱 Social', '/social'),
            _link('📰 Sources', '/sources'),
            _link('🔄 Roundtable', '/roundtable'),
            _link('🎲 RPG', '/rpg'),
        ),
    ),
    _group(
        'Agents',
        _link('🤖 Agents', '/agents', '/agent-manager', '/operations/agents'),
        _link('🗨️ Sessions', '/sessions'),
        _link('🎭 Focus profiles', '/operations/focus/'),
        _family(
            '🧩 Skills',
            _link('🩺 Health', '/skill-health'),
            _link('🔗 Graph', '/skill-graph'),
            _link('📊 Stats', '/skill-stats'),
        ),
    ),
    _group(
        'Operations',
        _link('🗺️ Architecture', '/architecture'),
        _family(
            '⏰ Schedule',
            _link('⏰ Cron jobs', '/operations/cron/'),
            _link('📥 Queue manager', '/task-queue', '/queue-manager'),
            _link('🎟️ Allowance and failed jobs', '/operations/allowance/'),
        ),
        _family(
            '🩺 Health',
            _link('🩺 System health', '/operations/health/'),
            _link('💓 Heartbeat', '/heartbeat'),
            _link('📈 Performance', '/performance'),
        ),
        _link('📖 API docs', '/api/docs', target='_blank'),
    ),
    _group(
        'Settings',
        _link('🧮 Models', '/models'),
        _link('🛡️ Security', '/security'),
        _link('✨ Soul & Identity', '/soul'),
    ),
)


def nav_pages():
    """Every page of the registry with the label of its group and its family ('' and None for a
    link of the bar itself)."""
    for entry in NAVIGATION:
        if 'families' not in entry:
            yield '', None, entry
            continue
        for family in entry['families']:
            for page in family['pages']:
                yield entry['label'], family, page


def nav_links():
    """Every link of the registry with the label of its group ('' for a link of the bar itself)."""
    for group, _, page in nav_pages():
        yield group, page


def nav_current(path):
    """The link the page at `path` belongs to, with its group and its family: the link whose path
    (or another path of the same page) is `path`, or the longest one above it. Empty when no link
    leads there."""
    here = path.rstrip('/') or '/'
    longest, current, group, family = '', '', '', None
    for label, kin, link in nav_pages():
        for base in (link['href'], *link['also']):
            base = base.rstrip('/') or '/'
            under = here == base or (base != '/' and here.startswith(base + '/'))
            if under and len(base) > len(longest):
                longest, current, group, family = base, link['href'], label, kin
    return {'nav_active': current, 'nav_group': group, 'nav_family': family}


# =============================================================================
# Security headers (C-3). The content policy names the dashboard itself, what its pages need of
# their own (inline script and style, the chat's socket) and the hosts of the libraries that are
# still loaded from elsewhere: those are read from static/vendor/versions.json (S-193) and are
# written nowhere else, so the policy narrows when a library becomes a file of the repository.
# =============================================================================

SECURITY_HEADERS = {
    'X-Frame-Options': 'SAMEORIGIN',
    'X-Content-Type-Options': 'nosniff',
    'Referrer-Policy': 'same-origin',
}
_LIBRARIES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'vendor', 'versions.json')
# A host as a header or a setting may give it; anything else is never written into the policy.
_HOST = re.compile(r'(\[[0-9A-Fa-f:.]+\]|[A-Za-z0-9.-]+)(:\d+)?')


def remote_sources():
    """The hosts the pages load a script, a style or a font from, by kind."""
    with open(_LIBRARIES, encoding='utf-8') as handle:
        remote = json.load(handle)['remote']
    return {kind: sorted({host for entry in remote for host in entry.get(kind, ())})
            for kind in ('script', 'style', 'font')}


def origin_of(url):
    """['scheme://host'] of an absolute http(s) URL; [] for a path, as API_BASE_URL is by default."""
    parts = urlsplit(url)
    absolute = parts.scheme in ('http', 'https') and _HOST.fullmatch(parts.netloc)
    return [f'{parts.scheme}://{parts.netloc}'] if absolute else []


def socket_sources(host, ws_base=''):
    """ws and wss on the host name the page was asked on, any port (the chat falls back to the
    API's port), and on WS_BASE_URL. A value that is not a host adds nothing."""
    own = _HOST.fullmatch(host or '')
    names = [own.group(1) + ':*'] if own else []
    if _HOST.fullmatch(ws_base or ''):
        names.append(ws_base)
    return [f'{scheme}://{name}' for name in names for scheme in ('ws', 'wss')]


def content_policy(remote, connect=()):
    """The Content-Security-Policy of a page the dashboard renders: every page passes it as it is."""
    directives = (
        ('default-src', "'self'"),
        ('script-src', "'self'", "'unsafe-inline'", *remote['script']),
        ('style-src', "'self'", "'unsafe-inline'", *remote['style']),
        ('font-src', "'self'", 'data:', *remote['font']),
        # A Markdown image of a chat message may be anywhere: narrowing this is a decision, not made here.
        ('img-src', "'self'", 'data:', 'blob:', 'http:', 'https:'),
        ('connect-src', "'self'", *connect),
        ('worker-src', "'self'", 'blob:'),
        ('object-src', "'none'"),
        ('base-uri', "'self'"),
        ('form-action', "'self'"),
        ('frame-ancestors', "'self'"),
    )
    return '; '.join(' '.join(directive) for directive in directives)


def same_origin(origin, referer, host):
    """Z-28: whether a request was sent by a page of the dashboard itself. The Origin decides when
    there is one (a browser sends it with every write), the Referer when there is none; a request
    with neither was not. Hosts are compared, not schemes: TLS ends before this application."""
    try:
        sender = urlsplit(origin or referer or '').netloc
    except ValueError:
        return False
    return bool(host) and sender.lower() == host.lower()


def create_app():
    app = Flask(__name__,
                template_folder='templates',
                static_folder='static')
    
    app.config['SECRET_KEY'] = os.environ['SECRET_KEY']

    # Disable Jinja2 template caching so bind-mounted changes are picked up instantly
    app.config['TEMPLATES_AUTO_RELOAD'] = True
    app.jinja_env.auto_reload = True

    # S-17: Secure session cookies in production
    _is_production = (
        os.environ.get('ARIA_ENV', os.environ.get('FLASK_ENV', 'development')).lower()
        in {'production', 'prod'}
    )
    app.config['SESSION_COOKIE_SECURE'] = _is_production
    app.config['SESSION_COOKIE_HTTPONLY'] = True
    app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'

    # S-17: CSRF protection
    csrf = CSRFProtect(app)

    @app.before_request
    def google_owner_auth_gate():
        if not google_oauth_enabled():
            return None

        settings = google_oauth_settings()
        path = request.path or "/"
        if path.startswith("/auth/google/") or path.startswith("/auth/logout") or path.startswith("/static/"):
            return None
        if path in {"/favicon.ico", "/api/health"}:
            return None

        if not settings["client_id"] or not settings["client_secret"] or not settings["allowed_emails"]:
            message = "Google OAuth is enabled but its credentials or allowed emails are not configured"
            return (jsonify({"error": message}), 503) if path.startswith("/api/") else (
                message,
                503,
            )

        if session.get("google_owner_authenticated") is True:
            return None

        if path.startswith("/api/"):
            return jsonify({"error": "Google login required"}), 401
        return redirect(f"/auth/google/login?next={url_quote(path, safe='/')}")

    @app.route("/auth/google/login")
    def google_login():
        if not google_oauth_enabled():
            return "Google OAuth is disabled", 404
        settings = google_oauth_settings()
        if not settings["client_id"] or not settings["client_secret"] or not settings["redirect_uri"]:
            return "Google OAuth is enabled but is missing client settings", 503
        state = secrets.token_urlsafe(24)
        session["google_oauth_state"] = state
        next_path = request.args.get("next", "/")
        if not next_path.startswith("/") or next_path.startswith("//"):
            next_path = "/"
        session["google_oauth_next"] = next_path
        query = urlencode({
            "client_id": settings["client_id"],
            "redirect_uri": settings["redirect_uri"],
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "prompt": "select_account",
        })
        return redirect(f"https://accounts.google.com/o/oauth2/v2/auth?{query}")

    @app.route("/auth/google/callback")
    def google_callback():
        if not google_oauth_enabled():
            return "Google OAuth is disabled", 404
        settings = google_oauth_settings()
        if request.args.get("state") != session.pop("google_oauth_state", ""):
            return "Invalid Google OAuth state", 400
        error = request.args.get("error")
        if error:
            session.pop("google_oauth_next", None)
            return f"Google login failed: {error}", 403
        code = request.args.get("code", "")
        if not code:
            return "Google login returned no authorization code", 400
        try:
            token_answer = http_requests.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": settings["client_id"],
                    "client_secret": settings["client_secret"],
                    "redirect_uri": settings["redirect_uri"],
                    "grant_type": "authorization_code",
                },
                timeout=10,
            )
            token_answer.raise_for_status()
            access_token = token_answer.json().get("access_token", "")
            if not access_token:
                return "Google login returned no access token", 502
            identity_answer = http_requests.get(
                "https://openidconnect.googleapis.com/v1/userinfo",
                headers={"Authorization": f"Bearer {access_token}"},
                timeout=10,
            )
            identity_answer.raise_for_status()
            identity = identity_answer.json()
        except Exception as exc:
            _logger.warning("Google OAuth login failed: %s", type(exc).__name__)
            return "Google login could not be completed", 502

        email = str(identity.get("email", "")).strip().lower()
        if not identity.get("email_verified") or email not in settings["allowed_emails"]:
            return "This Google account is not authorized", 403
        session["google_owner_authenticated"] = True
        session["google_owner_email"] = email
        session["google_owner_name"] = identity.get("name") or email
        next_path = session.pop("google_oauth_next", "/")
        if not next_path.startswith("/") or next_path.startswith("//"):
            next_path = "/"
        return redirect(next_path)

    @app.route("/auth/logout")
    def google_logout():
        session.pop("google_owner_authenticated", None)
        session.pop("google_owner_email", None)
        session.pop("google_owner_name", None)
        return redirect("/")

    service_host = os.environ['SERVICE_HOST']
    api_base_url = os.environ['API_BASE_URL']
    # REMOVED: legacy bot proxy config (Operation Independence)

    # Internal API service URL (Docker network or localhost fallback)
    _api_int_port = os.environ.get('API_INTERNAL_PORT', '8000')
    _api_internal_url = os.environ.get('API_INTERNAL_URL', f'http://aria-api:{_api_int_port}')
    _api_key = os.environ.get('ARIA_API_KEY', '')
    _admin_key = os.environ.get('ARIA_ADMIN_KEY', '')
    # WebSocket base URL (browser-accessible) — used for WS chat connections
    _ws_base_url = os.environ.get('WS_BASE_URL', '')
    # Host-exposed API port (for browser-side WS fallback)
    _api_port = os.environ.get('ARIA_API_PORT', '8000')
    # LiteLLM external port (for browser-side model router link)
    _litellm_port = os.environ.get('LITELLM_PORT', '18793')
    _api_internal_port = os.environ.get('API_INTERNAL_PORT', '8000')
    _db_internal_port = os.environ.get('DB_INTERNAL_PORT', '5432')
    _grafana_internal_port = os.environ.get('GRAFANA_INTERNAL_PORT', '3000')
    _prometheus_internal_port = os.environ.get('PROMETHEUS_INTERNAL_PORT', '9090')
    _pgadmin_internal_port = os.environ.get('PGADMIN_INTERNAL_PORT', '80')
    _ollama_url = os.environ.get('OLLAMA_URL')
    _mlx_url = os.environ.get('MLX_URL')
    _ollama_port = _url_port(_ollama_url, '11434')
    _mlx_port = _url_port(_mlx_url, '8080')

    # C-3: read once at startup, like the templates' own script tags
    _remote_sources = remote_sources()
    _api_origin = origin_of(api_base_url)

    # Computed once at startup — used as ?v= cache-buster for static assets
    _build_ts = int(time.time())

    @app.context_processor
    def inject_config():
        return {
            'service_host': service_host,
            'api_base_url': api_base_url,
            'ws_base_url': _ws_base_url,
            'ws_api_key': _api_key,
            'api_port': _api_port,
            'litellm_port': _litellm_port,
            'build_ts': _build_ts,
            'navigation': NAVIGATION,
            **nav_current(request.path),
            # REMOVED: legacy bot proxy config
        }
    
    @app.after_request
    def add_header(response):
        # Disable Chrome's speculative loading that causes prefetch storms
        response.headers['Supports-Loading-Mode'] = 'fenced-frame'

        # Force fresh dashboard HTML to avoid stale templates/scripts after deploys
        if response.content_type and response.content_type.startswith('text/html'):
            response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
            response.headers['Pragma'] = 'no-cache'
            response.headers['Expires'] = '0'
        return response

    @app.after_request
    def add_security_headers(response):
        # C-3. An answer of the API keeps the headers the API gave it (it has a policy of its own
        # for /api/docs); every other answer carries the dashboard's content policy.
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        if request.endpoint != 'api_proxy':
            connect = (*_api_origin, *socket_sources(request.host, _ws_base_url))
            response.headers['Content-Security-Policy'] = content_policy(_remote_sources, connect)
        return response

    @app.route('/favicon.ico')
    def favicon_ico():
        return send_from_directory(app.static_folder, 'favicon.svg', mimetype='image/svg+xml')
    
    # =========================================================================
    # API Reverse Proxy - forwards /api/* to aria-api backend
    # Enables dashboard to work when accessed directly (port 5000)
    # without requiring Traefik (port 80)
    # =========================================================================
    # X-Aria-* headers a browser may send through the proxy: the trace headers of the
    # skill-stats page and the marker of the test suite. Every other X-Aria-* header is dropped.
    _browser_aria_headers = frozenset({
        'x-aria-session-id', 'x-aria-trace-id', 'x-aria-span-id', 'x-aria-parent-span-id',
        'x-aria-trace-origin', 'x-aria-test',
    })

    # 16-R: what the proxy says of every request it forwards. The API describes a row of its request
    # log with it and grants nothing on it (the names: aria_skills/request_origin.py).
    _caller_header = ('X-Aria-Caller', 'dashboard')

    @app.route('/api/', defaults={'path': ''}, methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'])
    @app.route('/api/<path:path>', methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'])
    def api_proxy(path):
        """S-27: API reverse proxy with proper error handling."""
        # Z-28: anything but a read is taken only from a page of the dashboard itself.
        if request.method != 'GET' and not same_origin(
                request.headers.get('Origin'), request.headers.get('Referer'), request.host):
            return jsonify({
                "error": "Request refused: not from the dashboard",
                "detail": "A write through the dashboard must carry the Origin or the Referer of the dashboard itself.",
            }), 403
        # S-287: the keys below are chosen from the path the API will receive. The HTTP client
        # removes "." and ".." segments after they are chosen, so a path that holds one (or an
        # empty segment, or a backslash) is refused, and each segment is sent encoded.
        segments = path.split('/') if path else []
        trailing_slash = bool(segments) and segments[-1] == ''
        if trailing_slash:
            segments.pop()
        if '\\' in path or any(segment in ('', '.', '..') for segment in segments):
            return jsonify({
                "error": "Invalid API path",
                "detail": "The path holds an empty, '.' or '..' segment, or a backslash.",
            }), 400
        first_segment = segments[0] if segments else ''
        url = f"{_api_internal_url}/" + '/'.join(url_quote(segment, safe='') for segment in segments)
        if trailing_slash:
            url += '/'
        try:
            upstream_headers = {
                k: v for k, v in request.headers
                if k.lower() not in ('host', 'transfer-encoding')
            }
            # Goal and proposal changes made from the dashboard are the operator's: the API
            # lets only the operator resume an on-hold goal or review a proposal.
            # Never forward a client-supplied value.
            # The same holds for X-Aria-* headers: the engine names the agent and the session whose
            # turn is running with them. A browser may send only the ones listed above.
            upstream_headers = {
                k: v for k, v in upstream_headers.items()
                if k.lower() != 'x-operator-key'
                and (not k.lower().startswith('x-aria-') or k.lower() in _browser_aria_headers)
            }
            upstream_headers[_caller_header[0]] = _caller_header[1]
            if _admin_key and request.method != 'GET' and first_segment in ('goals', 'proposals'):
                upstream_headers['X-Operator-Key'] = _admin_key
            # The proxy chooses the API key; a key header sent by the browser is never forwarded.
            # Under admin/ the API mounts only service control behind the admin key (admin_router
            # in src/api/main.py). The file browser under admin/files/ is behind the standard key
            # (files_router): sent the admin key, it answered 401 and /soul could not load (S-187).
            upstream_headers = {k: v for k, v in upstream_headers.items() if k.lower() != 'x-api-key'}
            if first_segment == 'admin' and len(segments) > 2 and segments[1] == 'services' and _admin_key:
                upstream_headers['X-API-Key'] = _admin_key
            elif _api_key:
                upstream_headers['X-API-Key'] = _api_key

            resp = http_requests.request(
                method=request.method,
                url=url,
                params=request.args,
                headers=upstream_headers,
                data=request.get_data(),
                timeout=30,
            )
            # Build Flask response from upstream
            excluded_headers = {'content-encoding', 'transfer-encoding', 'connection', 'content-length'}
            headers = {k: v for k, v in resp.headers.items() if k.lower() not in excluded_headers}
            return Response(resp.content, status=resp.status_code, headers=headers)
        except http_requests.exceptions.ConnectionError:
            _logger.error("API proxy connection error: cannot reach %s", url)
            return jsonify({
                "error": "API service unavailable",
                "detail": "Cannot connect to the Aria API backend. Is aria-api running?",
            }), 502
        except http_requests.exceptions.Timeout:
            _logger.error("API proxy timeout: %s", url)
            return jsonify({
                "error": "API request timed out",
                "detail": "The API backend did not respond within 30 seconds.",
            }), 504
        except Exception as e:
            _logger.error("API proxy unexpected error: %s — %s", url, e)
            return jsonify({
                "error": "Proxy error",
                "detail": str(e)[:200],
            }), 500

    # Exempt API reverse proxy from CSRF checks (JSON API pass-through endpoint)
    csrf.exempt(api_proxy)

    # REMOVED: legacy bot proxy route (Operation Independence)
    # Previously: forwarded to legacy bot service with Bearer token injection
    # Replaced by: native /chat/ route (S6-01) connecting to engine WebSocket

    # Legacy redirect: anyone bookmarking /clawdbot/ gets redirected to /chat/
    @app.route('/clawdbot/')
    @app.route('/clawdbot/<path:path>')
    def legacy_bot_redirect(path=''):
        from flask import redirect
        return redirect('/chat/', code=301)

    # =========================================================================
    # Routes - Pages
    # =========================================================================
    
    @app.route('/')
    def index():
        return render_template('index.html')
    
    @app.route('/dashboard')
    def dashboard():
        from flask import redirect
        return redirect('/', code=301)
    
    @app.route('/architecture')
    def architecture():
        """The architecture flow (14-V): drawn from GET /flow; the page sends nothing else."""
        return render_template('architecture.html')

    @app.route('/activities')
    def activities():
        return render_template('activities.html')

    @app.route('/activity-visualization')
    @app.route('/creative-pulse')
    def creative_pulse():
        return render_template('creative_pulse.html')
    
    @app.route('/thoughts')
    def thoughts():
        return render_template('thoughts.html')
    
    @app.route('/memories')
    def memories():
        return render_template('memories.html')

    @app.route('/memory-library')
    def memory_library():
        return render_template('memory_library.html')

    @app.route('/memory-graph')
    def memory_graph():
        return render_template('memory_graph.html')

    @app.route('/memory-search')
    def memory_search():
        return render_template('memory_search.html')

    # S-189: the views of the Memory area. They read; the proxy sends them no key but the standard one.
    @app.route('/memory-browse')
    def memory_browse():
        return render_template('memory_area.html', view='browse')

    @app.route('/memory-review')
    def memory_review():
        return render_template('memory_area.html', view='review')

    @app.route('/memory-health')
    def memory_health():
        return render_template('memory_area.html', view='health')

    @app.route('/memory-timeline')
    def memory_timeline():
        return render_template('memory_timeline.html')

    @app.route('/memory-dashboard')
    def memory_dashboard():
        return render_template('memory_consolidation.html')

    @app.route('/embedding-explorer')
    def embedding_explorer():
        return render_template('embedding_explorer.html')

    @app.route('/lessons')
    def lessons_page():
        return render_template('lessons.html')

    @app.route('/sentiment')
    def sentiment():
        return render_template('sentiment.html')

    @app.route('/patterns')
    def patterns():
        return render_template('patterns.html')

    @app.route('/records')
    def records():
        return render_template('records.html')
    
    @app.route('/search')
    def search():
        # Removed — redirect to memories
        return redirect('/memories', code=301)
    
    # 14-W: the page of services repeated the architecture page and Home: /services leads to the live
    # flow. Its admin block (Service Controls) is served as it was, at /services/controls.
    @app.route('/services')
    def services_folded():
        return redirect('/architecture', code=301)

    @app.route('/services/controls')
    def services():
        dynamic_host = request.host.split(':')[0]
        service_layers = [
            {
                'title': '🌐 External Access',
                'services': [
                    {
                        'id': 'traefik',
                        'name': 'Traefik',
                        'icon': '🔀',
                        'port': ':80/:443',
                        'href': '/traefik/dashboard/',
                        'target': '_blank',
                    },
                    {
                        'id': 'aria-engine',
                        'name': 'Aria Chat',
                        'icon': '💬',
                        'port': 'Native',
                        'href': '/chat/',
                    },
                    {
                        'id': 'litellm',
                        'name': 'LiteLLM',
                        'icon': '⚡',
                        'port': f":{_litellm_port}",
                        'href': '/models',
                        'control': True,
                        'control_note': 'Router',
                    },
                ],
            },
            {
                'title': '🐳 Docker Core Services',
                'services': [
                    {
                        'id': 'aria-web',
                        'name': 'aria-web',
                        'icon': '🌐',
                        'port': f'Flask :{os.environ.get("WEB_INTERNAL_PORT", "5000")}',
                        'href': '/',
                        'control': True,
                        'control_note': 'Flask UI',
                    },
                    {
                        'id': 'aria-api',
                        'name': 'aria-api',
                        'icon': '🚀',
                        'port': f'FastAPI :{_api_internal_port}',
                        'href': '/api/docs',
                        'target': '_blank',
                        'control': True,
                        'control_note': 'FastAPI',
                    },
                ],
            },
            {
                'title': '🧠 LLM Backends',
                'services': [
                    {
                        'id': 'mlx',
                        'name': 'MLX',
                        'icon': '🍎',
                        'port': f':{_mlx_port}',
                        'href': f'http://{dynamic_host}:{_mlx_port}/',
                        'target': '_blank',
                        'control': True,
                        'control_note': 'Apple Silicon',
                    },
                    {
                        'id': 'ollama',
                        'name': 'Ollama',
                        'icon': '🦙',
                        'port': f':{_ollama_port}',
                        'href': '/ollama/',
                        'target': '_blank',
                        'control': True,
                        'control_note': 'Local LLM',
                    },
                    {
                        'id': 'openrouter',
                        'name': 'Cloud models',
                        'icon': '🌐',
                        'port': 'Configured provider',
                        'clickable': False,
                        'status': 'info',
                    },
                ],
            },
            {
                'title': '💾 Storage & Monitoring',
                'services': [
                    {
                        'id': 'postgres',
                        'name': 'PostgreSQL',
                        'icon': '🐘',
                        'port': f':{_db_internal_port}',
                        'clickable': False,
                    },
                    {
                        'id': 'grafana',
                        'name': 'Grafana',
                        'icon': '📈',
                        'port': f':{os.environ.get("GRAFANA_PORT", _grafana_internal_port)}',
                        'href': '/grafana/',
                        'target': '_blank',
                        'control': True,
                        'control_note': 'Dashboards',
                    },
                    {
                        'id': 'prometheus',
                        'name': 'Prometheus',
                        'icon': '📊',
                        'port': f':{os.environ.get("PROMETHEUS_PORT", _prometheus_internal_port)}',
                        'href': '/prometheus/',
                        'target': '_blank',
                        'control': True,
                        'control_note': 'Metrics',
                    },
                    {
                        'id': 'pgadmin',
                        'name': 'PgAdmin',
                        'icon': '🔧',
                        'port': f':{os.environ.get("PGADMIN_PORT", _pgadmin_internal_port)}',
                        'href': '/pgadmin/',
                        'target': '_blank',
                    },
                ],
            },
        ]

        control_services = []
        for layer in service_layers:
            for service in layer['services']:
                if service.get('control'):
                    control_services.append(service)

        return render_template(
            'services.html',
            service_layers=service_layers,
            control_services=control_services,
        )
    
    @app.route('/litellm')
    def litellm():
        # Merged into /models — redirect for bookmarks
        from flask import redirect
        return redirect('/models', code=301)

    @app.route('/models')
    def models():
        return render_template('models.html')

    @app.route('/models/manager')
    @app.route('/model-manager')
    def models_manager():
        # The Manage tab of /models — redirect for bookmarks
        return redirect('/models#manage', code=301)

    @app.route('/agents/manager')
    @app.route('/agent-manager')
    def agent_manager():
        """The Agent Manager is the first tab of the one Agents page."""
        return redirect('/agents', code=301)

    @app.route('/wallets')
    def wallets():
        from flask import redirect
        return redirect('/models', code=301)

    @app.route('/sprint-board')
    @app.route('/goals')
    def sprint_board():
        return render_template('sprint_board.html')

    @app.route('/tickets')
    @app.route('/tickets/')
    def tickets():
        """The tickets as a list and as a board by state. Read-only: the page sends GET and nothing else."""
        return render_template('tickets.html')

    @app.route('/tickets/<ticket_id>')
    def ticket_detail(ticket_id):
        """One ticket: its fields, criteria, links, runs and events. Read-only, like the list."""
        return render_template('ticket_detail.html', ticket_id=ticket_id)

    @app.route('/heartbeat')
    def heartbeat():
        return render_template('heartbeat.html')

    @app.route('/knowledge')
    def knowledge():
        return render_template('knowledge.html')

    @app.route('/knowledge-cache')
    def knowledge_cache():
        return render_template('knowledge_cache.html')

    @app.route('/memory-cache')
    def memory_cache():
        return render_template('memory_cache.html')

    @app.route('/skill-graph')
    def skill_graph():
        return render_template('skill_graph.html')

    @app.route('/social')
    def social():
        return render_template('social.html')

    @app.route('/sources')
    def sources():
        return render_template('sources.html')

    @app.route('/performance')
    def performance():
        return render_template('performance.html')

    @app.route('/task-queue')
    @app.route('/queue-manager')
    def task_queue_manager():
        return render_template('task_queue_manager.html')

    @app.route('/security')
    def security():
        return render_template('security.html')

    # ============================================
    # Aria Operations Routes
    # ============================================
    @app.route('/sessions')
    def sessions():
        return render_template('sessions.html')

    @app.route('/working-memory')
    def working_memory():
        return render_template('working_memory.html')

    @app.route('/skills')
    def skills():
        # Merged into /skill-health
        return redirect('/skill-health', code=301)

    @app.route('/proposals')
    def proposals():
        return render_template('proposals.html')

    @app.route('/skill-stats')
    def skill_stats():
        return render_template('skill_stats.html')

    @app.route('/skill-health')
    def skill_health():
        return render_template('skill_health.html')

    @app.route('/soul')
    def soul():
        return render_template('soul.html')

    @app.route('/model-usage')
    def model_usage():
        # The Usage tab of /models — redirect for bookmarks
        return redirect('/models#usage', code=301)

    @app.route('/cron')
    @app.route('/cron/')
    def cron_page():
        """Cron — redirect to unified operations cron page (S-13)."""
        return redirect('/operations/cron/', code=301)

    @app.route('/agents')
    @app.route('/agents/')
    def agents_page():
        """The one Agents page: the Agent Manager, with what the pool holds and its performance as tabs."""
        tab = request.args.get('tab')
        return render_template('agent_manager.html', tab=tab if tab in ('loaded', 'performance') else 'agents')

    @app.route('/swarm-recap')
    @app.route('/swarm-recap/')
    @app.route('/swarm-recap/<session_id>')
    def swarm_recap(session_id=None):
        """Swarm decision recap page (S-09)."""
        return render_template('engine_swarm_recap.html', session_id=session_id)

    @app.route('/agent-dashboard')
    @app.route('/agent-dashboard/')
    def agent_dashboard_page():
        """The performance block is a tab of the Agents page."""
        return redirect('/agents?tab=performance', code=301)

    @app.route('/rate-limits')
    def rate_limits():
        """Redirect to Model Manager (rate limits consolidated in S-04)."""
        return redirect('/model-manager', code=301)

    @app.route('/api-key-rotations')
    def api_key_rotations():
        # Removed — redirect to security
        return redirect('/security', code=301)

    # ============================================
    # Operations Hub Routes (Sprint 7)
    # ============================================
    # 14-W: the hub is folded into Home (its figures, its links, the live flow). operations.html
    # stays in the tree, unrouted, until the owner has seen Home; the sub-pages below are as they were.
    @app.route('/operations')
    @app.route('/operations/')
    def operations():
        return redirect('/', code=301)

    @app.route('/operations/cron/')
    def operations_cron():
        return render_template('engine_operations.html')

    @app.route('/operations/agents/')
    def operations_agents():
        """What the pool holds is a tab of the Agents page."""
        return redirect('/agents?tab=loaded', code=301)

    @app.route('/operations/agents/<agent_id>/prompt')
    def operations_agent_prompt(agent_id):
        return render_template('engine_prompt_editor.html', agent_id=agent_id)

    @app.route('/operations/health/')
    def operations_health():
        return render_template('engine_health.html')

    @app.route('/operations/allowance')
    @app.route('/operations/allowance/')
    def operations_allowance():
        """Today's allowance, and the jobs that failed or were skipped with their reason (S-183)."""
        return render_template('engine_allowance.html')

    @app.route('/operations/focus/')
    @app.route('/operations/focus')
    def operations_focus():
        """Focus profile management UI (E7-S76)."""
        return render_template('engine_focus.html')

    # ============================================
    # Engine Routes (native chat UI)
    # ============================================
    @app.route('/roundtable')
    @app.route('/roundtable/')
    @app.route('/roundtable/<session_id>')
    def roundtable(session_id=None):
        """Roundtable — multi-agent discussion visualization."""
        return render_template('engine_roundtable.html', session_id=session_id)

    @app.route('/chat/')
    @app.route('/chat/<session_id>')
    def chat(session_id=None):
        user_display_name = os.environ.get('USER_DISPLAY_NAME', 'User')
        return render_template(
            'engine_chat.html',
            session_id=session_id,
            user_display_name=user_display_name,
        )

    @app.route('/rpg')
    @app.route('/rpg/')
    def rpg():
        return render_template('rpg.html')

    @app.route('/memory-explorer')
    @app.route('/memory-explorer/')
    def memory_explorer():
        """Semantic memory explorer — browse pgvector embeddings, search, seed."""
        return render_template('memory_explorer.html')

    # Flask remains UI-only. All data access goes through the FastAPI service.

    return app


if __name__ == '__main__':
    app = create_app()
    app.run(host='0.0.0.0', port=int(os.environ.get('WEB_INTERNAL_PORT', '5000')), debug=True)
