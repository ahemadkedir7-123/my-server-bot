import os, re, io, json, ssl, socket, logging, threading, time
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse
import requests
import telebot
from telebot import types
from flask import Flask, jsonify

# ===================== CONFIG =====================
BOT_TOKEN = "8788982436:AAEm83B1RhDJ9qti8Fzpler0NPDP0VBJhiM"  # የእርስዎ ቶከን
ADMIN_ID = 6668128978
ADMIN_CONTACT = "https://t.me/Nbreaker_bot"
CHANNELS = ["@freeinternat10", "@Nur_Tunnel_free_ethiopian"]
CHANNEL_LINKS = ["https://t.me/freeinternat10", "https://t.me/Nur_Tunnel_free_ethiopian"]
TELEBIRR_NAME = "ሸምሰዲን ሺፈ (Shemsadin Shifa)"
TELEBIRR_PHONE = "0915922481"
PORT = int(os.getenv("PORT", "10000"))
TIMEOUT = 12
MAX_BULK = 200
DATA_FILE = "netx_data.json"
SECURITY_HEADERS = ["Strict-Transport-Security", "Content-Security-Policy",
                    "X-Content-Type-Options", "Referrer-Policy",
                    "Permissions-Policy", "X-Frame-Options"]

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")
app = Flask(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("NetXToolsPro")
session = requests.Session()
session.headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) NetXToolsPro/25.0"})

user_points, premium_users, user_referrals = {}, {}, {}
referred_users, waiting_for_tx = set(), {}
data_lock = threading.Lock()

# ===================== PERSISTENCE =====================
def save_data():
    with data_lock:
        try:
            with open(DATA_FILE, "w") as f:
                json.dump({
                    "points": user_points,
                    "premium": {str(k): (v.isoformat() if v else None) for k, v in premium_users.items()},
                    "referrals": {str(k): list(v) for k, v in user_referrals.items()},
                    "referred": list(referred_users),
                }, f)
        except Exception:
            log.exception("save_data failed")

def load_data():
    global user_points, premium_users, user_referrals, referred_users
    try:
        with open(DATA_FILE) as f:
            d = json.load(f)
        user_points = {int(k): v for k, v in d.get("points", {}).items()}
        premium_users = {int(k): (datetime.fromisoformat(v) if v else None)
                         for k, v in d.get("premium", {}).items()}
        user_referrals = {int(k): set(v) for k, v in d.get("referrals", {}).items()}
        referred_users = set(d.get("referred", []))
    except FileNotFoundError:
        pass
    except Exception:
        log.exception("load_data failed")

# ===================== HELPERS =====================
def utcnow():
    return datetime.now(timezone.utc)

def menu():
    k = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2,
                                  input_field_placeholder="Choose a NetX tool...")
    k.row(types.KeyboardButton("🌐 DNS Lookup"), types.KeyboardButton("🚀 Subdomain Finder"))
    k.row(types.KeyboardButton("🛠️ Advanced Pentest Tools"), types.KeyboardButton("🔍 Host Scanner"))
    k.row(types.KeyboardButton("📦 Bulk Host Checker"))
    k.row(types.KeyboardButton("💎 Premium Access"), types.KeyboardButton("👤 My Profile"))
    k.row(types.KeyboardButton("👥 Referral Program"), types.KeyboardButton("👨‍💻 Admin Contact"))
    return k

DOMAIN_RE = r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}"

def clean_domain(value):
    value = (value or "").strip()
    if "://" in value:
        value = urlparse(value).hostname or ""
    value = value.split("/")[0].rstrip(".").lower()
    if not value or ":" in value or len(value) > 253:
        return None
    try:
        value = value.encode("idna").decode("ascii")
    except UnicodeError:
        return None
    return value if re.fullmatch(DOMAIN_RE, value) else None

def report_header(title, target=None):
    out = ["╔══════════════════════════════════╗",
           "║        NETX TOOLS PRO            ║",
           "║     NETWORK SECURITY SUITE       ║",
           "╚══════════════════════════════════╝",
           f"REPORT : {title}"]
    if target:
        out.append(f"TARGET : {target}")
    out += [f"UTC : {utcnow():%Y-%m-%d %H:%M:%S}",
            "SCOPE : Non-invasive checks only", "─" * 48, ""]
    return out

def send_txt(chat_id, filename, content, caption):
    f = io.BytesIO(content.encode("utf-8"))
    f.name = filename
    bot.send_document(chat_id, f, caption=caption[:900])

def is_premium(uid):
    with data_lock:
        expiry = premium_users.get(uid)
    if expiry is None:
        return False
    if expiry > utcnow():
        return True
    with data_lock:
        premium_users.pop(uid, None)
    save_data()
    return False

def check_and_deduct_point(uid):
    if is_premium(uid):
        return True
    with data_lock:
        points = user_points.get(uid, 20)
        if points <= 0:
            return False
        user_points[uid] = points - 1
    save_data()
    return True

def check_membership(uid):
    missing = []
    for channel in CHANNELS:
        try:
            member = bot.get_chat_member(channel, uid)
            if member.status in ("creator", "administrator", "member"):
                continue
            if member.status == "restricted" and getattr(member, "is_member", False):
                continue
            missing.append(channel)
        except Exception:
            log.exception("Membership check failed: %s", channel)
            missing.append(channel)
    return missing

def channel_markup():
    m = types.InlineKeyboardMarkup(row_width=1)
    for link in CHANNEL_LINKS:
        m.add(types.InlineKeyboardButton("📢 Join Channel", url=link))
    m.add(types.InlineKeyboardButton("✅ I Joined — Verify", callback_data="check_membership"))
    return m

def membership_required(message):
    if message.from_user.id == ADMIN_ID:
        return True
    if check_membership(message.from_user.id):
        bot.send_message(message.chat.id,
            "🔐 <b>NETX TOOLS PRO — ACCESS REQUIRED</b>\n\nቦቱን ለመጠቀም ሁለቱንም Channels ይቀላቀሉ።",
            reply_markup=channel_markup())
        return False
    return True

def validate(message):
    domain = clean_domain(message.text)
    if not domain:
        bot.reply_to(message, "❌ ትክክለኛ Domain ያስገቡ። ምሳሌ፦ example.com")
    return domain

def ask_domain(message, callback):
    uid = message.from_user.id
    if not membership_required(message):
        return
    if not is_premium(uid) and user_points.get(uid, 20) <= 0:
        bot.send_message(message.chat.id, "⚠️ Points አልቋል። Premium ወይም Referral ይጠቀሙ።")
        return
    p = bot.send_message(message.chat.id,
        "🌐 <b>TARGET DOMAIN</b>\nምሳሌ፦ <code>example.com</code>\nበፈቃድዎ ያለ ድረ-ገጽ ብቻ ያስገቡ።")
    bot.register_next_step_handler(p, callback)

def resolve_ips(domain):
    return sorted({x[4][0] for x in socket.getaddrinfo(domain, None, type=socket.SOCK_STREAM)})

def tls_info(domain, port=443):
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((domain, port), timeout=TIMEOUT) as raw:
            with ctx.wrap_socket(raw, server_hostname=domain) as tls:
                cert = tls.getpeercert() or {}
                subject = dict(x[0] for x in cert.get("subject", []))
                issuer = dict(x[0] for x in cert.get("issuer", []))
                not_after = cert.get("notAfter")
                days_left = None
                if not_after:
                    try:
                        exp = datetime.strptime(not_after, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
                        days_left = (exp - utcnow()).days
                    except Exception:
                        pass
                return [f"TLS version : {tls.version()}",
                        f"Cipher : {tls.cipher()[0] if tls.cipher() else 'Unknown'}",
                        f"Subject CN : {subject.get('commonName', 'Unknown')}",
                        f"Issuer CN : {issuer.get('commonName', 'Unknown')}",
                        f"Valid until : {not_after or 'Unknown'}"
                        + (f" ({days_left} days left)" if days_left is not None else ""),
                        f"SAN entries : {len(cert.get('subjectAltName', []))}"]
    except ssl.SSLCertVerificationError:
        return ["TLS result : Certificate validation failed"]
    except Exception as e:
        return [f"TLS result : {type(e).__name__}"]

# ===================== MEMBERSHIP / START =====================
@bot.callback_query_handler(func=lambda c: c.data == "check_membership")
def membership_callback(call):
    if call.from_user.id == ADMIN_ID or not check_membership(call.from_user.id):
        bot.answer_callback_query(call.id, "✅ Membership verified")
        bot.send_message(call.message.chat.id, "✅ ተረጋግጧል።", reply_markup=menu())
    else:
        bot.answer_callback_query(call.id, "❌ ሁለቱንም Channels ይቀላቀሉ።", show_alert=True)

@bot.message_handler(commands=["start"])
def start(message):
    if not membership_required(message):
        return
    uid = message.from_user.id
    with data_lock:
        user_points.setdefault(uid, 20)
    args = (message.text or "").split()
    if len(args) > 1 and args[1].startswith("REF_"):
        try:
            ref = int(args[1][4:])
            if ref != uid and uid not in referred_users:
                with data_lock:
                    referred_users.add(uid)
                    user_points[ref] = user_points.get(ref, 20) + 20
                    user_referrals.setdefault(ref, set()).add(uid)
                save_data()
                try:
                    bot.send_message(ref, "🎉 አዲስ Referral! +20 Points")
                except Exception:
                    pass
        except ValueError:
            pass
    pts = "Unlimited" if is_premium(uid) else user_points.get(uid, 20)
    bot.send_message(message.chat.id,
        "✨ <b>WELCOME TO NETX TOOLS PRO</b> ✨\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "🛡️ Network &amp; Website Security Toolkit\n\n"
        f"⭐ Your Points: {pts}\n"
        "🌐 DNS • 🔍 Host • 🔐 TLS • 🛡️ Security\n\n"
        "ከታች ካሉት መሳሪያዎች አንዱን ይምረጡ።\n"
        "⚠️ በራስዎ ወይም ፈቃድ ባለዎት ሲስተሞች ላይ ብቻ ይጠቀሙ።",
        reply_markup=menu())

def show_profile(chat_id, uid):
    active = is_premium(uid)
    with data_lock:
        expiry = premium_users.get(uid)
    status = "💎 PREMIUM" if active else "🆓 FREE"
    points = "Unlimited" if active else user_points.get(uid, 20)
    expiry_text = expiry.strftime("%Y-%m-%d") if active and expiry else ("Lifetime" if active else "—")
    bot.send_message(chat_id,
        "╭━━━〔 👤 USER PROFILE 〕━━━╮\n"
        f"│ 🆔 ID: {uid}\n│ 🏷️ Status: {status}\n"
        f"│ ⭐ Points: {points}\n│ 👥 Referrals: {len(user_referrals.get(uid, set()))}\n"
        f"│ 📅 Premium Until: {expiry_text}\n╰━━━━━━━━━━━━━━━━━━━━╯",
        reply_markup=menu())

# ===================== ADMIN =====================
def admin_only(m):
    return m.from_user.id == ADMIN_ID

@bot.message_handler(commands=["approve", "approve_year"], func=admin_only)
def approve(message):
    p = message.text.split()
    if len(p) != 2 or not p[1].isdigit():
        bot.reply_to(message, "Usage: /approve USER_ID or /approve_year USER_ID")
        return
    uid = int(p[1])
    days = 365 if message.text.startswith("/approve_year") else 30
    with data_lock:
        premium_users[uid] = utcnow() + timedelta(days=days)
    waiting_for_tx.pop(uid, None)
    save_data()
    bot.reply_to(message, f"✅ User {uid} approved for {days} days.")
    try:
        bot.send_message(uid, f"🎉 Premium ፈቃድዎ ለ{days} ቀናት ተከፍቷል!")
    except Exception:
        pass

@bot.message_handler(commands=["reject"], func=admin_only)
def reject(message):
    p = message.text.split(maxsplit=2)
    if len(p) < 2 or not p[1].isdigit():
        bot.reply_to(message, "Usage: /reject USER_ID [reason]")
        return
    uid = int(p[1]); reason = p[2] if len(p) > 2 else "የክፍያ ማስረጃው አልተረጋገጠም።"
    waiting_for_tx.pop(uid, None)
    try:
        bot.send_message(uid, f"❌ የክፍያ ጥያቄዎ ውድቅ ተደርጓል።\nምክንያት፦ {reason}")
        bot.reply_to(message, f"✅ User {uid} rejected.")
    except Exception as e:
        bot.reply_to(message, f"⚠️ {type(e).__name__}")

@bot.message_handler(commands=["revoke"], func=admin_only)
def revoke(message):
    p = message.text.split()
    if len(p) != 2 or not p[1].isdigit():
        bot.reply_to(message, "Usage: /revoke USER_ID"); return
    uid = int(p[1])
    with data_lock:
        premium_users.pop(uid, None)
    save_data()
    bot.reply_to(message, f"Premium revoked for {uid}.")
    try:
        bot.send_message(uid, "❌ Premium ፈቃድዎ ተሰርዟል።")
    except Exception:
        pass

@bot.message_handler(commands=["addpoints"], func=admin_only)
def addpoints(message):
    p = message.text.split()
    if len(p) != 3 or not p[1].isdigit() or not p[2].lstrip("-").isdigit():
        bot.reply_to(message, "Usage: /addpoints USER_ID AMOUNT")
        return
    uid, amt = int(p[1]), int(p[2])
    with data_lock:
        user_points[uid] = max(0, user_points.get(uid, 20) + amt)
        pts = user_points[uid]
    save_data()
    bot.reply_to(message, f"✅ User {uid} → {pts} points.")

@bot.message_handler(commands=["stats"], func=admin_only)
def stats(message):
    with data_lock:
        total_users = len(user_points)
        active_premium = sum(1 for v in premium_users.values() if v and v > utcnow())
        lifetime = sum(1 for v in premium_users.values() if v is None)
    bot.reply_to(message, f"📊 Users: {total_users}\n💎 Premium (active): {active_premium}\n"
                          f"♾️ Lifetime: {lifetime}\n⏳ Waiting payment: {len(waiting_for_tx)}")

@bot.message_handler(commands=["broadcast"], func=admin_only)
def broadcast(message):
    p = message.text.split(maxsplit=1)
    if len(p) < 2:
        bot.reply_to(message, "Usage: /broadcast MESSAGE")
        return
    with data_lock:
        targets = list(user_points.keys())
    sent = 0
    for uid in targets:
        try:
            bot.send_message(uid, p[1])
            sent += 1
            time.sleep(0.05)
        except Exception:
            pass
    bot.reply_to(message, f"📢 Sent to {sent}/{len(targets)} users.")

# ===================== DNS =====================
def dns_report(domain):
    out = report_header("DNS LOOKUP", domain)
    try:
        ips = resolve_ips(domain)
        out.append(f"Resolved addresses: {len(ips)}")
        for ip in ips:
            out.append(f" • {'IPv6' if ':' in ip else 'IPv4'}: {ip}")
        out += [""] + tls_info(domain)
    except Exception as e:
        out.append(f"DNS error: {type(e).__name__}")
    return "\n".join(out)

def dns_handler(message):
    if not membership_required(message): return
    d = validate(message)
    if not d: return
    if not check_and_deduct_point(message.from_user.id):
        bot.reply_to(message, "❌ Points አልቋል።"); return
    send_txt(message.chat.id, f"dns_{d}.txt", dns_report(d), f"🌐 DNS Report — {d}")

# ===================== SUBDOMAIN FINDER =====================
def valid_subdomain(sub, domain):
    return bool(re.fullmatch(DOMAIN_RE, sub)) and (sub == domain or sub.endswith("." + domain))

def find_subdomains(domain):
    found, notes = set(), []

    def fetch(name, url, extract):
        try:
            res = session.get(url, timeout=20)
            if res.status_code != 200:
                notes.append(f"⚠️ {name} (HTTP {res.status_code})")
                return
            got = 0
            for sub in extract(res):
                sub = str(sub).strip().lower().rstrip(".").lstrip("*.").strip(".")
                if valid_subdomain(sub, domain):
                    found.add(sub); got += 1
            notes.append(f"✅ {name} ({got} found)")
        except Exception:
            notes.append(f"⚠️ {name} (unreachable)")

    fetch("crt.sh", "https://crt.sh/?q=%." + domain + "&output=json",
          lambda r: [n for rec in r.json() for n in rec.get("name_value", "").splitlines()])
    fetch("AlienVault OTX", f"https://otx.alienvault.com/api/v1/indicators/domain/{domain}/passive_dns",
          lambda r: [h.get("hostname") for h in r.json().get("passive_dns", [])])

    def hackertarget(r):
        if "API count exceeded" in r.text:
            return []
        return [line.split(",")[0] for line in r.text.splitlines() if "," in line]
    fetch("HackerTarget", f"https://api.hackertarget.com/hostsearch/?q={domain}", hackertarget)

    def bufferover(r):
        data = r.json()
        for item in data.get("FD_ALL", []) + data.get("RD_ALL", []):
            parts = item.split(",")
            if len(parts) > 1:
                yield parts[1]
    fetch("BufferOver", f"https://dns.bufferover.run/dns?q=.{domain}", bufferover)

    fetch("Wayback Archive",
          f"http://web.archive.org/cdx/search/cdx?url=*.{domain}/*&output=json&fl=original&collapse=urlkey",
          lambda r: [urlparse(row[0]).hostname for row in r.json()[1:] if row])
    fetch("Anubis DNS", f"https://jldc.me/anubis/subdomains/{domain}", lambda r: r.json())
    fetch("RapidDNS", f"https://rapiddns.io/subdomain/{domain}?full=1",
          lambda r: re.findall(r'([a-zA-Z0-9.-]+\.' + re.escape(domain) + r')</td>', r.text))
    fetch("UrlScan", f"https://urlscan.io/api/v1/search/?q=domain:{domain}",
          lambda r: [x.get("page", {}).get("domain") for x in r.json().get("results", [])])

    # Wordlist brute-force — parallel DNS resolution
    prefixes = ["www", "mail", "ftp", "webmail", "smtp", "pop", "ns1", "ns2", "ns3",
                "cpanel", "whm", "autodiscover", "admin", "test", "staging", "dev",
                "api", "app", "portal", "vpn", "remote", "support", "shop", "store",
                "secure", "blog", "forum", "cloud", "status", "git", "metrics",
                "grafana", "jenkins", "docker", "db", "sql", "gateway", "proxy",
                "auth", "login", "sso", "payment", "billing", "erp", "crm", "hr",
                "cms", "media", "cdn", "assets", "static", "img", "download", "dns", "mx1"]

    def resolve_prefix(prefix):
        sub = f"{prefix}.{domain}"
        try:
            socket.gethostbyname(sub)
            return sub
        except Exception:
            return None

    before = len(found)
    with ThreadPoolExecutor(max_workers=16) as pool:
        for res in pool.map(resolve_prefix, prefixes):
            if res:
                found.add(res)
    notes.append(f"✅ Wordlist Brute-force: {len(found) - before} resolved (of {len(prefixes)})")
    return sorted(found), notes

def subdomain_handler(message):
    if not membership_required(message): return
    d = validate(message)
    if not d: return
    if not check_and_deduct_point(message.from_user.id):
        bot.reply_to(message, "❌ Points አልቋል።"); return
    status = bot.send_message(message.chat.id, f"🚀 Deep Subfinder: <code>{d}</code> በመቃኘት ላይ... ትንሽ ይጠብቁ።")
    found, notes = find_subdomains(d)
    try: bot.delete_message(message.chat.id, status.message_id)
    except Exception: pass
    out = report_header("MASSIVE SUBDOMAIN REPORT", d)
    out += [f"Total Unique Subdomains Found: {len(found)}", ""]
    out += found if found else ["No subdomains found."]
    out += ["", "ENGINE STATUS &amp; SOURCES"] + notes
    send_txt(message.chat.id, f"subdomains_{d}.txt", "\n".join(out), f"🚀 Subdomain Report — {d}")

# ===================== HOST SCANNER =====================
WEB_PORTS = [(80, "http"), (443, "https"), (8080, "http"), (8443, "https")]

def host_report(domain):
    out = report_header("WEB HOST SCANNER", domain)
    try:
        ips = resolve_ips(domain)
        out.append(f"📌 IPs: {', '.join(ips[:3]) or 'Not Resolved'}")
    except Exception:
        out.append("📌 IPs: Resolution Failed")
    out.append("🔌 Ports checked: 80, 443, 8080, 8443\n")

    for port, scheme in WEB_PORTS:
        url = f"{scheme}://{domain}/" if port in (80, 443) else f"{scheme}://{domain}:{port}/"
        out.append(f"🔌 {scheme.upper()}:{port}")
        try:
            with socket.create_connection((domain, port), timeout=4):
                out.append(" • TCP status: 🟢 OPEN")
                try:
                    r = session.get(url, timeout=6, allow_redirects=False)
                    st = f"{r.status_code} {r.reason}"
                    if r.status_code == 200:
                        st += " OK"
                    elif r.status_code in (301, 302, 307, 308):
                        st += f" → {r.headers.get('Location', '')[:60]}"
                    out.append(f" • HTTP Status: {st}")
                    out.append(f" • Server: {r.headers.get('Server', 'Not disclosed')}")
                    opt = session.options(url, timeout=5)
                    out.append(f" • OPTIONS: {opt.status_code} | Allow: {opt.headers.get('Allow', 'not disclosed')}")
                    if scheme == "https":
                        out += [f" • {line}" for line in tls_info(domain, port)]
                except Exception:
                    out.append(" • ⚠️ Port open, but HTTP handshake failed.")
        except OSError:
            out.append(" • 🔴 CLOSED / Timed out")
        out.append("")
    out += ["─" * 48, "Host scanner completed."]
    return "\n".join(out)

def host_handler(message):
    if not membership_required(message): return
    d = validate(message)
    if not d: return
    if not check_and_deduct_point(message.from_user.id):
        bot.reply_to(message, "❌ Points አልቋል።"); return
    status = bot.send_message(message.chat.id, f"🔍 Host check running: {d}")
    try:
        report = host_report(d)
        try: bot.delete_message(message.chat.id, status.message_id)
        except Exception: pass
        send_txt(message.chat.id, f"host_{d}.txt", report, f"🔍 Host Report — {d}")
    except Exception:
        log.exception("Host scanner failed")
        bot.send_message(message.chat.id, "❌ Host Scanner ስህተት አጋጥሞታል።")

# ===================== ADVANCED PENTEST =====================
def advanced_pentest_report(domain):
    out = report_header("ADVANCED PENTEST REPORT", domain)
    url = f"https://{domain}/"
    try:
        t = time.perf_counter()
        r = session.get(url, timeout=TIMEOUT, allow_redirects=True)
        ms = round((time.perf_counter() - t) * 1000)
        out += [f"🟢 Target Status: {r.status_code}",
                f"⏱️ Response Time: {ms} ms",
                f"🌐 Final URL: {r.url[:150]}",
                f"🛡️ Server: {r.headers.get('Server', 'Not Disclosed')}",
                f"⚡ Powered By: {r.headers.get('X-Powered-By', 'Not Disclosed')}", ""]
        out.append("🔒 SECURITY HEADERS ANALYSIS:")
        for h in SECURITY_HEADERS:
            out.append(f" • {h}: {'🟢 Present' if h in r.headers else '🔴 Missing'}")
        out.append("")
        out.append("⚙️ ALLOWED HTTP METHODS:")
        allowed = []
        for m in ("GET", "POST", "PUT", "DELETE", "OPTIONS", "TRACE"):
            try:
                if session.request(m, url, timeout=5).status_code < 500:
                    allowed.append(m)
            except Exception:
                pass
        out.append(f" • Active Methods: {', '.join(allowed) or 'Standard Only'}\n")
        r2 = session.get(url, timeout=TIMEOUT)
        title = re.search(r"<title[^>]*>(.*?)</title>", r2.text, re.I | re.S)
        out.append(f"📄 Page Title: {title.group(1).strip()[:100] if title else 'N/A'}")
        out.append(f"📏 Page Size: {len(r2.content)} bytes")
    except Exception as e:
        out.append(f"🔴 HTTPS Connection Failed: {type(e).__name__}\n")
    out += ["─" * 48, "Advanced Pentest evaluation completed."]
    return "\n".join(out)

def pentest_handler(message):
    if not membership_required(message): return
    d = validate(message)
    if not d: return
    if not check_and_deduct_point(message.from_user.id):
        bot.reply_to(message, "❌ Points አልቋል።"); return
    status = bot.send_message(message.chat.id, f"🛠️ Advanced Pentest: <code>{d}</code>...")
    try:
        report = advanced_pentest_report(d)
        try: bot.delete_message(message.chat.id, status.message_id)
        except Exception: pass
        send_txt(message.chat.id, f"pentest_report_{d}.txt", report, f"🛠️ Advanced Pentest Report — {d}")
    except Exception:
        log.exception("Pentest report failed")
        bot.send_message(message.chat.id, "❌ Advanced Pentest ምርመራ አልተሳካም።")

# ===================== BULK =====================
def bulk_handler(message):
    if not membership_required(message): return
    if message.document:
        try:
            info = bot.get_file(message.document.file_id)
            content = bot.download_file(info.file_path).decode("utf-8", errors="ignore")
        except Exception:
            bot.reply_to(message, "❌ File ማንበብ አልተቻለም።"); return
    else:
        content = message.text or ""
    domains = list(dict.fromkeys(d for d in (clean_domain(x) for x in content.splitlines()) if d))[:MAX_BULK]
    if not domains:
        bot.reply_to(message, "❌ Domains አልተገኙም።"); return
    if not check_and_deduct_point(message.from_user.id):
        bot.reply_to(message, "❌ Points አልቋል።"); return
    status = bot.send_message(message.chat.id, f"📦 Checking {len(domains)} domains...")
    out = report_header("BULK WEB CHECK")
    out.append(f"Domains processed: {len(domains)}")
    for i, d in enumerate(domains, 1):
        out += ["─" * 45, f"{i}. {d}"]
        try:
            r = session.get(f"https://{d}/", timeout=TIMEOUT, allow_redirects=True, stream=True)
            out += [f"HTTPS: {r.status_code} {r.reason}", f"Final URL: {r.url[:180]}",
                    f"Server: {r.headers.get('Server', 'Not disclosed')}"]
            r.close()
        except requests.RequestException as e:
            out.append(f"HTTPS: {type(e).__name__}")
    try: bot.delete_message(message.chat.id, status.message_id)
    except Exception: pass
    send_txt(message.chat.id, "netx_bulk_report.txt", "\n".join(out), "📦 Bulk Host Report")

# ===================== PREMIUM / PAYMENT =====================
@bot.callback_query_handler(func=lambda c: c.data in ("buy_month", "buy_year"))
def premium_callback(call):
    uid = call.from_user.id
    if uid != ADMIN_ID and check_membership(uid):  # ተስተካክሏል — missing ካለ ብቻ ይታገዳል
        bot.answer_callback_query(call.id, "Join both channels first.", show_alert=True)
        bot.send_message(call.message.chat.id, "🔐 Join required channels first.", reply_markup=channel_markup())
        return
    plan = ({"name": "Monthly", "price": "100 ETB"} if call.data == "buy_month"
            else {"name": "Yearly", "price": "400 ETB"})
    waiting_for_tx[uid] = plan
    bot.answer_callback_query(call.id, "Plan selected")
    bot.send_message(call.message.chat.id,
        "╭━━━〔 💎 PREMIUM PAYMENT 〕━━━╮\n"
        f"│ Package: {plan['name']}\n│ Price: {plan['price']}\n"
        "╰━━━━━━━━━━━━━━━━━━━━╯\n\n"
        f"📱 Telebirr: {TELEBIRR_PHONE}\n👤 Account: {TELEBIRR_NAME}\n\n"
        "ክፍያ ከፈጸሙ Screenshot, Document ወይም Transaction ID ይላኩ።\n/cancel ለመሰረዝ።")

@bot.message_handler(content_types=["photo", "document", "text"],
                     func=lambda m: m.from_user.id in waiting_for_tx)
def payment_evidence(message):
    uid = message.from_user.id
    plan = waiting_for_tx.get(uid)
    if not plan: return
    if message.content_type == "text":
        tx = (message.text or "").strip()
        if tx.lower() == "/cancel":
            waiting_for_tx.pop(uid, None); bot.reply_to(message, "❎ Cancelled."); return
        if tx.startswith("/") or len(tx) < 4:
            bot.reply_to(message, "Transaction ID ይላኩ ወይም /cancel ይጻፉ።"); return
        evidence = "Transaction ID: " + tx[:200]
    elif message.content_type == "photo":
        evidence = "Payment screenshot"
    elif message.content_type == "document":
        evidence = "Payment document"
    else:
        return
    caption = (f"🔔 PAYMENT SUBMISSION\nUser ID: {uid}\n"
               f"Username: @{message.from_user.username or 'None'}\n"
               f"Package: {plan['name']} ({plan['price']})\nEvidence: {evidence}\n\n"
               f"/approve {uid}\n/approve_year {uid}\n/reject {uid} reason")
    try:
        if message.content_type == "photo":
            bot.send_photo(ADMIN_ID, message.photo[-1].file_id, caption=caption)
        elif message.content_type == "document":
            bot.send_document(ADMIN_ID, message.document.file_id, caption=caption)
        else:
            bot.send_message(ADMIN_ID, caption)
        waiting_for_tx.pop(uid, None)
        bot.reply_to(message, "✅ ማስረጃው ለAdmin ተልኳል።")
    except Exception:
        log.exception("Payment forwarding failed")
        bot.reply_to(message, "❌ ማስረጃውን መላክ አልተቻለም።")

# ===================== MENU ROUTER =====================
@bot.message_handler(content_types=["text"], func=lambda m: True)
def route(message):
    if not membership_required(message): return
    text = (message.text or "").strip()
    uid = message.from_user.id
    with data_lock:
        user_points.setdefault(uid, 20)
    if text == "🌐 DNS Lookup": ask_domain(message, dns_handler)
    elif text == "🚀 Subdomain Finder": ask_domain(message, subdomain_handler)
    elif text == "🛠️ Advanced Pentest Tools": ask_domain(message, pentest_handler)
    elif text == "🔍 Host Scanner": ask_domain(message, host_handler)
    elif text == "📦 Bulk Host Checker":
        p = bot.send_message(message.chat.id, f"📄 TXT File ወይም domains በአዲስ መስመር ይላኩ (እስከ {MAX_BULK})።")
        bot.register_next_step_handler(p, bulk_handler)
    elif text == "👤 My Profile": show_profile(message.chat.id, uid)
    elif text == "👥 Referral Program":
        link = f"https://t.me/{bot.get_me().username}?start=REF_{uid}"
        bot.send_message(message.chat.id,
            "╭━━━〔 👥 REFERRAL PROGRAM 〕━━━╮\n"
            f"│ Referrals: {len(user_referrals.get(uid, set()))}\n"
            "╰━━━━━━━━━━━━━━━━━━━━╯\n\n"
            f"🔗 Your link:\n{link}\n\nአዲስ ተጠቃሚ +20 Points ያስገኛል።")
    elif text == "💎 Premium Access":
        m = types.InlineKeyboardMarkup(row_width=1)
        m.add(types.InlineKeyboardButton("📅 Monthly — 100 ETB", callback_data="buy_month"),
              types.InlineKeyboardButton("📆 Yearly — 400 ETB", callback_data="buy_year"))
        bot.send_message(message.chat.id, "💎 PREMIUM ACCESS\nUnlimited tool usage.\nፓኬጅ ይምረጡ።", reply_markup=m)
    elif text == "👨‍💻 Admin Contact":
        m = types.InlineKeyboardMarkup()
        m.add(types.InlineKeyboardButton("💬 Contact Admin", url=ADMIN_CONTACT))
        bot.send_message(message.chat.id, "NETX TOOLS PRO SUPPORT", reply_markup=m)
    else:
        bot.send_message(message.chat.id, "ከMenu አንዱን ይምረጡ።", reply_markup=menu())

# ===================== FLASK / START =====================
@app.route("/")
def home():
    return jsonify({"service": "NetXToolsPro", "status": "running", "version": "25.0"})

@app.route("/health")
def health():
    return jsonify({"status": "ok"}), 200

def run_flask():
    app.run(host="0.0.0.0", port=PORT, use_reloader=False)

if __name__ == "__main__":
    load_data()
    threading.Thread(target=run_flask, daemon=True).start()
    log.info("NetXToolsPro v25.0 started")
    bot.infinity_polling(skip_pending=True, timeout=30, long_polling_timeout=60)
