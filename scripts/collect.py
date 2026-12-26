"""Make That Money: daily job collector.

Visits a short list of trusted UK sites, picks out performing jobs
(dance, acting, theatre, music video, modelling), checks them for
warning signs and adds any new ones to data/jobs.json.

The list never resets: old jobs stay until their closing date passes.
Only facts and a link are kept, never the full advert, so she always
reads and applies on the original site.
"""
import json
import os
import re
import sys
import time
import hashlib
import datetime as dt
from urllib import robotparser
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from dateutil import parser as dparser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data', 'jobs.json')
UA = 'MakeThatMoneyBot/1.0 (personal job list; +https://github.com/Janryusaryu/make-that-money)'
PAUSE = 2.0          # seconds between requests, to be polite
MAX_NEW_PER_SOURCE = 40
KEEP_DAYS_NO_DATE = 14  # jobs with no closing date drop off after this

# Trusted sources only. Each one: list pages to read, and the pattern
# that a single advert's link follows.
SOURCES = [
    {
        'name': 'Casting Callback',
        'lists': ['https://castingcallback.com/uk/jobs-actors'],
        'item': r'^https://(www\.)?castingcallback\.com/job/\d+/[^/]+/?$',
        'performing_board': True,
    },
    {
        'name': 'The Stage Jobs',
        # performer categories only; addresses that don't exist are skipped
        'lists': [f'https://jobs.thestage.co.uk/{c}{suffix}'
                  for c in ['auditions', 'performers-opportunities', 'dancing-choreography', 'dancing-and-choreography',
                            'models', 'singers-vocalists', 'singers-and-vocalists', 'entertainers', 'performing-arts',
                            'light-entertainment-comedy', 'theme-parks', 'uk-holiday-centres']
                  for suffix in ['', '?rss=true']],
        'item': r'^https://jobs\.thestage\.co\.uk/career/\d+/',
        'performing_board': True,   # these categories are all performing jobs
        'expects_company': True,    # every advert here names its company
    },
    {
        'name': 'The Place',
        'lists': ['https://theplace.org.uk/work-with-us/jobs-and-opportunities/artists-opportunities'],
        'item': r'^https://(www\.)?theplace\.org\.uk/opportunities/[\w-]+/?$',
        'performing_board': False,
    },
    {
        'name': 'Dancing Opportunities',
        'lists': [],
        'rss': ['https://dancingopportunities.com/category/auditions/feed/'],
        'item': r'^https://dancingopportunities\.com/[\w-]+/?$',
        'performing_board': True,
        'international': True,
    },
    {
        'name': 'Au-di-tions (UK Dance)',
        'lists': [],
        'rss': [
            'https://au-di-tions.com/feed/',
            'https://au-di-tions.com/tag/uk/feed/',
            'https://au-di-tions.com/tag/london/feed/',
        ],
        'item': r'^https://au-di-tions\.com/[\w-]+/?$',
        'performing_board': True,
        'international': True,
    },
    {
        'name': 'East London Dance',
        'lists': ['https://www.eastlondondance.org/opportunities/'],
        'item': r'^https://(www\.)?eastlondondance\.org/opportunities/[\w-]+/?$',
        'performing_board': False,
    },
    {
        'name': 'One Dance UK',
        'lists': ['https://onedanceuk.org/jobs'],
        'item': r'^https://(www\.)?onedanceuk\.org/jobs/[\w-]+/?$',
        'performing_board': False,
    },
    {
        'name': 'Arts Jobs (Arts Council England)',
        'lists': ['https://www.artsjobs.org.uk/jobs'],
        'item': r'^https://www\.artsjobs\.org\.uk/jobs/\d+/?$',
        'performing_board': False,
    },
]

# ---------- word lists ----------
TYPES = {
    'Dance': r'\bdanc(e|er|ers|ing)\b|choreograph|ballet|contemporary|commercial dance|street dance|hip ?hop|tap\b',
    'Acting': r'\bact(or|ors|ress|ing)\b|\bdrama\b|screen test|short film|feature film|tv series|self[- ]tape',
    'Theatre': r'\btheatre\b|\btheater\b|musical|ensemble|pantomime|\bpanto\b|west end|\btour\b|stage show',
    'Music video': r'music video',
    'Modelling': r'\bmodel(s|ling|ing)?\b|fashion show|catwalk|runway|photoshoot|photo shoot|campaign shoot',
    'Singing': r'\bsing(er|ers|ing)\b|vocalist',
    'Extras': r'\bextras?\b|background (artist|actor|performer)s?|supporting artist|crowd scene|walk[- ]on',
}
PERFORMER = r'audition|casting|open call|call ?out|seeking .{0,30}(dancer|performer|actor|actress|model)|performer|dancer|actor|actress|\bmodels?\b|singer|vocalist|\bextras?\b|supporting artist|background artist'
STRONG = (r'audition|casting|open call for (dancers|performers|actors|models)|call ?out for (dancers|performers)|'
          r'(dancers?|performers?|actors?|actress(es)?|models?|singers?|extras|supporting artists?|background artists?) (wanted|needed|required)|'
          r'(seeking|looking for|recruiting) .{0,40}(dancers?|performers?|actors?|actress(es)?|models?)|'
          r'\b(paid|professional) (role|job|contract|engagement)|music video|showreel|self[- ]tape')
NOT_A_JOB = (r'\b(class(es)?|jam|jams|funding|funder|grant|bursary|residenc(y|ies)|studio (space|sessions?)|'
             r'subscription|symposium|conference|webinar|networking|exhibition|'
             r'commission|volunteers?|internship|mentoring|talk|q&a)\b')
EDITORIAL = (r'\b(how to survive|how not to|survive between|personal account|dealing with|'
             r'the importance of|tips for|advice|opinion|podcast|interview|'
             r'what it\'?s like to|lessons (i )?learned|my journey|a guide to|guide to)\b')
EDITORIAL_URL = r'/(blog|advice|editorial|opinion|podcast|articles?|interviews?)/'
TRAINING = (r'\b((pro|summer|winter|spring|dance|ballet|contemporary|theatre|acting)\s+intensive|intensive|'
            r'masterclass(es)?|workshops?|retreats?|summer schools?|training program(me)?s?|courses?)\b')
HIRING_FOR_TRAINING = (
    r'\b(hiring|recruiting)\s+(?:\w+\s+){0,4}(performers?|dancers?|actors?|actress(es)?|artists?|teachers?|tutors?|facilitators?|instructors?)\b|'
    r'\b(casting|seeking|looking for)\s+(?:\w+\s+){0,4}(paid\s+(performers?|dancers?|actors?|actress(es)?|artists?)|teachers?|tutors?|facilitators?|instructors?)\b|'
    r'\bpaid\s+(performer|dancer|actor|artist|role|contract|engagement|workshop|r&d)\b'
)
CHARGING_PARTICIPANTS = (
    r'\b(tuition|course fee|workshop fee|intensive fee|participation fee|early bird|'
    r'book your (place|spot|ticket)|buy tickets?|tickets?\s*[:\-]?\s*£|cost\s*[:\-]?\s*£|price\s*[:\-]?\s*£|'
    r'£\s?\d+(?:,\d{3})*(?:\.\d{1,2})?\s*(?:per person|for the (?:week|weekend|course|workshop|intensive|retreat)|to attend|per participant))\b'
)
STAFF = (r'\b(manager|officer|co-?ordinator|administrator|assistant producer|producer|technician|marketing|finance|'
         r'fundrais|trustee|director of|head of|box office|front of house|usher|bar staff|teacher|tutor|lecturer|'
         r'facilitator|stage manager|lighting|sound engineer|wardrobe|costume maker|receptionist|crew|accountant|'
         r'course leader|armoury|construction|scenic|carpenter|electrician|rigger|wigs|hair|make-?up|dresser|'
         r'chaperone|driver|cleaner|chef|cook|host|sales|recruiter|engineer|director|trustee|specialist|practitioner)\b')

LONDON = (r'\blondon\b|camden|hackney|islington|westminster|lambeth|southwark|greenwich|lewisham|croydon|ealing|'
          r'brent|haringey|newham|tower hamlets|wandsworth|hammersmith|kensington|chelsea|barnet|bromley|bexley|'
          r'havering|romford|redbridge|ilford|barking|dagenham|waltham forest|walthamstow|stratford|enfield|harrow|'
          r'hillingdon|hounslow|kingston upon thames|merton|richmond|sutton|wembley|shoreditch|soho|covent garden|'
          r'west end|elstree|borehamwood|wimbledon')
ESSEX = (r'\bessex\b|chelmsford|colchester|southend|basildon|harlow|brentwood|grays|thurrock|billericay|braintree|'
         r'epping|loughton|rayleigh|wickford|clacton|witham|saffron walden|canvey|maldon|benfleet|leigh-on-sea|tilbury')
UK = (r'\b(uk|united kingdom|england|scotland|wales|northern ireland|birmingham|manchester|liverpool|leeds|bristol|'
      r'sheffield|newcastle|nottingham|leicester|cardiff|glasgow|edinburgh|belfast|brighton|oxford|cambridge|'
      r'norwich|plymouth|southampton|portsmouth|reading|milton keynes|luton|kent|surrey|sussex|hertfordshire|'
      r'yorkshire|devon|cornwall|cheshire|chessington|blackpool|bournemouth|coventry|derby|york|hull|bath|exeter|'
      r'various|nationwide|uk tour|national tour)\b')
ABROAD = (r'cruise|cruise ship|overseas|abroad|international tour|europe tour|\b(spain|france|germany|italy|greece|'
          r'cyprus|dubai|uae|usa|united states|canada|china|japan|singapore|australia|portugal|turkey|egypt|malta|'
          r'netherlands|belgium|switzerland|austria|qatar|saudi|hong kong|macau|korea|mexico|caribbean|tenerife|'
          r'ibiza|mallorca|majorca|disneyland paris|lithuania|latvia|estonia|poland|czech|hungary|romania|bulgaria|croatia|serbia|'
          r'slovenia|slovakia|sweden|norway|denmark|finland|iceland|india|thailand|brazil|south africa|nigeria|israel|morocco|'
          r'vilnius|riga|berlin|paris|madrid|barcelona|milan|rome|amsterdam|lisbon|prague|vienna|warsaw|budapest|dublin|'
          r'new york|los angeles|las vegas|san francisco|chicago|boston|miami|seattle|atlanta|houston|dallas|philadelphia|' +
          r'virginia|california|texas|florida|illinois|massachusetts|washington|oregon|colorado|ohio|pennsylvania|michigan|' +
          r'toronto|sydney|tokyo)\b')

MALE_ONLY = (
    r'\b(male only|male (dancers?|performers?|actors?|models?) only|seeking (a )?male|'
    r'for (a )?.{0,25}\bmale (dancer|performer|actor|model|singer|vocalist)\b|'
    r'men only|boys only|playing age .{0,20}\bmale\b(?! and female)|'
    r'(role of|play(ing)?|cast(ing)?|seeking|looking for|hiring|recruiting)\s+(a\s+)?(santa(\s+claus)?|father christmas)\b)'
)
MALE_ONLY_TITLE = r'\b(santa(?!\s+(?:monica|barbara|cruz|fe|clara|ana|rosa|maria))|father christmas)\b'
NEVER_SHOW = r'\bnud(e|ity)\b|topless|lingerie|underwear|swimwear|adult content|\bxxx\b|\bglamour\b|onlyfans'

WARNINGS = [
    (r'(registration|joining|admin|portfolio|audition|application|booking) fee|pay (a |an )?(fee|deposit)|deposit (of|is) £|£\s?\d+ (to|for) (apply|register|join)|upfront (fee|payment)',
     'Asks for money up front'),
    (r'whatsapp|telegram|text me|dm me|snapchat', 'Contact only by chat app'),
    (r'(my|our) (house|home|flat|apartment)|private (address|residence|home)|hotel room', 'Private address'),
    (r'\bcash in hand\b|send (your )?bank details|gift card', 'Unusual payment'),
]


def low(s):
    return (s or '').lower()


def find(pattern, text):
    return re.search(pattern, text, re.I) is not None


# ---------- fetching ----------
session = requests.Session()
session.headers['User-Agent'] = UA
_robots = {}


def allowed(url):
    host = '{0.scheme}://{0.netloc}'.format(urlparse(url))
    if host not in _robots:
        rp = robotparser.RobotFileParser()
        try:
            r = session.get(host + '/robots.txt', timeout=20)
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
        except requests.RequestException:
            rp.parse([])
        _robots[host] = rp
    return _robots[host].can_fetch(UA, url)


def get_any(url):
    """Fetch a page or feed; returns (soup, raw text)."""
    if not allowed(url):
        print(f'  skip (robots.txt): {url}')
        return None, ''
    time.sleep(PAUSE)
    try:
        r = session.get(url, timeout=30)
    except requests.RequestException as e:
        print(f'  error: {url}: {e}')
        return None, ''
    if r.status_code != 200:
        print(f'  {r.status_code}: {url}')
        return None, ''
    return BeautifulSoup(r.text, 'html.parser'), r.text


def get(url):
    if not allowed(url):
        print(f'  skip (robots.txt): {url}')
        return None
    time.sleep(PAUSE)
    try:
        r = session.get(url, timeout=30)
    except requests.RequestException as e:
        print(f'  error: {url}: {e}')
        return None
    if r.status_code != 200 or 'html' not in r.headers.get('content-type', ''):
        print(f'  {r.status_code}: {url}')
        return None
    return BeautifulSoup(r.text, 'html.parser')


# ---------- reading one advert ----------
def meta(soup, *names):
    for n in names:
        tag = soup.find('meta', attrs={'property': n}) or soup.find('meta', attrs={'name': n})
        if tag and tag.get('content'):
            return tag['content'].strip()
    return ''


def jsonld_job(soup):
    """Extract JobPosting structured data (closing date, company, location) before scripts are stripped."""
    out = {'closing': None, 'company': '', 'where': ''}
    for sc in soup.find_all('script', attrs={'type': re.compile(r'ld\+json', re.I)}):
        raw = sc.string or sc.get_text() or ''
        if not raw.strip():
            continue
        try:
            payload = json.loads(raw)
        except (ValueError, TypeError):
            continue
        nodes = payload if isinstance(payload, list) else [payload]
        expanded = []
        for n in nodes:
            if isinstance(n, dict) and isinstance(n.get('@graph'), list):
                expanded.extend(n['@graph'])
            elif isinstance(n, dict):
                expanded.append(n)
        for node in expanded:
            if not isinstance(node, dict):
                continue
            t = node.get('@type')
            if t == 'JobPosting' or (isinstance(t, list) and 'JobPosting' in t):
                vt = node.get('validThrough')
                if isinstance(vt, str) and vt.strip():
                    try:
                        out['closing'] = dparser.parse(vt).date()
                    except (ValueError, OverflowError):
                        pass
                org = node.get('hiringOrganization')
                if isinstance(org, dict) and isinstance(org.get('name'), str):
                    name = org['name'].strip()
                    if low(name) not in ('casting callback', 'the place', 'the stage'):
                        out['company'] = name
                loc = node.get('jobLocation')
                if isinstance(loc, list) and loc:
                    loc = loc[0]
                if isinstance(loc, dict):
                    addr = loc.get('address')
                    if isinstance(addr, dict):
                        parts = [addr.get('addressLocality'), addr.get('addressRegion'), addr.get('addressCountry')]
                        where = ', '.join(str(p).strip() for p in parts if isinstance(p, str) and p.strip())
                        if where:
                            out['where'] = where
                    elif isinstance(addr, str) and addr.strip():
                        out['where'] = addr.strip()
                return out
    return out


def labelled(text, labels):
    """Find 'Label: value' on the page, e.g. 'Location: London'.
    Only short, name-like values count, so sentences are ignored."""
    for lab in labels:
        for m in re.finditer(rf'(^|\n)\s*{lab}\s*:?\s*\n?\s*([^\n]{{2,70}})', text, re.I):
            v = m.group(2).strip(' :-,.')
            if 2 <= len(v) <= 60 and len(v.split()) <= 8 and v[0].isalnum() and not re.search(r'[?!]|\b(we|you|will|please|our)\b', v, re.I):
                return v
    return ''


def parse_date(s, today):
    s = re.sub(r'(\d)(st|nd|rd|th)\b', r'\1', s)
    has_year = re.search(r'\b20\d\d\b', s) is not None
    try:
        d = dparser.parse(s, dayfirst=True, fuzzy=True, default=dt.datetime(today.year, 1, 1)).date()
    except (ValueError, OverflowError):
        return None
    if not has_year and d < today - dt.timedelta(days=200):   # a date with no year that has wrapped
        d = d.replace(year=d.year + 1)
    return d


DATE_PAT = (r'(\d{4}-\d{2}-\d{2}|'
            r'\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*(?:[,\s]+\d{4})?|'
            r'(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2}(?:st|nd|rd|th)?(?:[,\s]+\d{4})?|'
            r'\d{1,2}[./]\d{1,2}[./]\d{2,4})')


def closing_date(text, today):
    m = re.search(
        r'(closing date|closes|deadline(?: for applications)?|apply by|applications close|submissions close|expiry date|expires)'
        r'[\s:,-]{0,20}(?:(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*[,\s]+)?' + DATE_PAT,
        text, re.I,
    )
    if m:
        d = parse_date(m.group(2), today)
        if d:
            return d
    # Fallback: if an explicit audition date is listed and already passed, treat that as closed
    m = re.search(
        r'(audition date|auditions? (?:will be |take place |are )?on|casting date)'
        r'[\s:,-]{0,20}(?:(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*[,\s]+)?' + DATE_PAT,
        text, re.I,
    )
    if m:
        d = parse_date(m.group(2), today)
        if d and d < today:
            return d
    return None


def age_badge(text):
    if find(r'\b(1[0-5]|under ?16)\s*(-|to)\s*1[0-7]\b|\bunder 16s? only\b|aged (8|9|1[0-5]) ?(-|to) ?1[0-5]\b', text):
        return 'too young'
    if find(r'\b(18|19|2\d)\s?\+|\b(must be|aged?|over|at least|minimum age( of)?|playing age)\s*(18|19|2\d)\b|18 (and|or) (over|above|older)|over the age of 18|adults? only', text):
        return '18+'
    if find(r'\b16\s?\+|\b(16|17)\s*(and|or)\s*(over|above|older)|\baged? 16\b|\bover 16\b|16 ?(-|to) ?\d\d', text):
        return '16+'
    return 'Check age'


def pay_label(text):
    if find(r'\bunpaid\b|expenses only|profit share|voluntary|no fee|for credit|tfp|time for print', text):
        return 'Unpaid'
    m = re.search(
        r'£\s?\d+(?:,\d{3})*(?:\.\d{1,2})?'
        r'(?:\s?(?:[-–]|to)\s?£?\s?\d+(?:,\d{3})*(?:\.\d{1,2})?)?'
        r'(?:(?:\s+(?:(?:per|a|an)\s+|/\s*)?|\s*/\s*)'
        r'(?:hour|hr|day|week|wk|show|month|year|session|shoot|buyout|role|performance|rehearsal|flat(?:\s+fee)?|fee|gig|project|episode|shift)\b)?',
        text, re.I,
    )
    if m:
        return re.sub(r'\s+', ' ', m.group(0)).strip(' ,.;:/-')
    if find(r'\bpaid\b|equity|\bfee\b|competitive|salary|\bwage', text):
        return 'Paid'
    return ''


def region_of(where, text, international=False):
    hay = f'{where}\n{text}'
    if international and find(ABROAD, hay):
        return 'abroad'
    if find(LONDON, where) or find(ESSEX, where):
        return 'london-essex'
    if where and not find(r'various|nationwide|tbc|multiple|several|remote|online|united kingdom|\buk\b', where):
        if find(ABROAD, where):
            return 'abroad'
        if international and not find(UK, where):
            return 'abroad'
        return 'uk'   # a named place that isn't London or Essex
    if find(ABROAD, where):
        return 'abroad'
    if find(ABROAD, text) and not find(LONDON + '|' + ESSEX + '|' + UK, text):
        return 'abroad'
    if find(LONDON, hay) or find(ESSEX, hay):
        return 'london-essex'
    if international and not find(UK, hay):
        return 'abroad'
    return 'uk'


def read_advert(url, source, today):
    soup = get(url)
    if not soup:
        return None
    ld = jsonld_job(soup)
    for t in soup(['script', 'style', 'noscript', 'nav', 'footer', 'header', 'form']):
        t.decompose()
    h1 = soup.h1.get_text(' ', strip=True) if soup.h1 else ''
    title = meta(soup, 'og:title')
    site = meta(soup, 'og:site_name')
    if not title or (site and title.strip().lower() == site.strip().lower()) or len(title) < 6:
        title = h1 or title
    title = re.sub(r'\s*[|\-–]\s*(The Stage|The Place|One Dance UK|Arts Jobs|Casting Callback|Dancing Opportunities|au-di-tions\.com|East London Dance|Job)\b.*$', '', title, flags=re.I).strip()
    company_hint = ld['company']
    place_hint = ld['where']
    if 'thestage.co.uk' in url and ' - ' in title:
        parts = [p.strip() for p in title.split(' - ')]
        title = parts[0]
        if len(parts) >= 2: company_hint = parts[1]
        if len(parts) >= 3: place_hint = parts[-1]
    main = soup.find('main') or soup.find('article') or soup.body or soup
    text = main.get_text('\n', strip=True)
    t = low(f'{title}\n{text}')

    company = company_hint or labelled(text, ['Recruiter', 'Employer', 'Company', 'Organisation', 'Organization', 'Advertiser', 'Posted by'])
    where = place_hint or labelled(text, ['Location', 'Where', 'Venue', 'Region', 'Based in'])
    return {
        'title': title[:140],
        'company': company[:80],
        'where': where[:80],
        'text': t,
        'url': url,
        'ld_closing': ld['closing'],
    }


# ---------- deciding ----------
def assess(ad, source, today):
    t = ad['text']
    title_l = low(ad['title'])
    url_l = low(ad['url'])
    url_slug = re.sub(r'[-_]+', ' ', url_l)
    if find(NEVER_SHOW, t):
        return None, 'not suitable'
    if find(EDITORIAL, title_l) or find(EDITORIAL, url_slug) or find(EDITORIAL_URL, url_l):
        return None, 'editorial or advice article'
    if source['performing_board']:
        # performer categories: the advert itself must still be about performers
        if not find(PERFORMER, low(ad['title']) + '\n' + t[:1500]):
            return None, 'not a performing job'
    elif not (find(STRONG, t) and find(PERFORMER, t)):
        return None, 'not a performing job'
    if find(TRAINING, title_l) and not (find(HIRING_FOR_TRAINING, t) and not find(CHARGING_PARTICIPANTS, t)):
        return None, 'workshop, course or intensive'
    if find(CHARGING_PARTICIPANTS, t) and find(TRAINING, t[:1500]) and not find(r'\b(audition|casting)\b', title_l):
        return None, 'paid workshop or training'
    if find(NOT_A_JOB, title_l) and not find(r'open audition|auditions? for|casting (for|call)', title_l):
        return None, 'not a job (class, funding or event)'
    if find(STAFF, title_l) and not find(r'audition|casting|dancer|performer|actor|actress|model', title_l):
        return None, 'staff role'
    if find(MALE_ONLY_TITLE, title_l) and not find(r'\b(mrs\.?\s+claus|elf|elves|female|women|all genders|any gender)\b', title_l):
        return None, 'male only'
    if find(MALE_ONLY, t) and not find(r'\bfemale|women|all genders|any gender', t):
        return None, 'male only'
    age = age_badge(t)
    if age == 'too young':
        return None, 'for under 16s'
    if find(ABROAD, title_l):
        return None, 'abroad'
    region = region_of(low(ad['where']), t, international=source.get('international', False))
    if region == 'abroad':
        return None, 'abroad'
    types = [k for k, p in TYPES.items() if find(p, t)] or ['Performing']
    close = ad.get('ld_closing') or closing_date(ad['text'], today)
    if close and close < today:
        return None, f'already closed ({close.isoformat()})'
    flags = [msg for p, msg in WARNINGS if find(p, t)]
    if not ad['company'] and source.get('expects_company'):
        flags.append('No company name')
    job = {
        'id': hashlib.sha1(re.sub(r'[?#].*$', '', ad['url']).encode()).hexdigest()[:12],
        'title': ad['title'] or 'Untitled',
        'company': ad['company'],
        'place': ad['where'],
        'region': region,
        'types': types,
        'age': age,
        'pay': '' if 'Asks for money up front' in flags else pay_label(t),
        'closing': close.isoformat() if close else '',
        'source': source['name'],
        'url': ad['url'],
        'found': today.isoformat(),
        'flags': flags,
    }
    return job, ''


def dedupe_key(job):
    return re.sub(r'[^a-z0-9]', '', low(job['title']))[:40] + '|' + re.sub(r'[^a-z0-9]', '', low(job['company']))[:20]


def sweep_existing(job, today):
    """Re-validate an already saved job in memory (zero network cost) so filter updates clean old entries too."""
    if job.get('closing'):
        if dt.date.fromisoformat(job['closing']) < today:
            return None
    elif (today - dt.date.fromisoformat(job['found'])).days > KEEP_DAYS_NO_DATE:
        return None
    title_l = low(job.get('title', ''))
    url_l = low(job.get('url', ''))
    url_slug = re.sub(r'[-_]+', ' ', url_l)
    if find(NEVER_SHOW, title_l):
        return None
    if find(EDITORIAL, title_l) or find(EDITORIAL, url_slug) or find(EDITORIAL_URL, url_l):
        return None
    if find(TRAINING, title_l) and not find(r'\b(audition|casting|paid|hiring|recruiting)\b', title_l):
        return None
    if find(MALE_ONLY_TITLE, title_l) and not find(r'\b(mrs\.?\s+claus|elf|elves|female|women|all genders|any gender)\b', title_l):
        return None
    if find(ABROAD, title_l):
        return None
    if job.get('pay'):
        job = dict(job)
        job['pay'] = pay_label(job['pay'])
    return job


# ---------- main ----------
def main():
    today = dt.date.today()
    try:
        data = json.load(open(DATA, encoding='utf-8'))
    except (FileNotFoundError, json.JSONDecodeError):
        data = {'updated': '', 'jobs': [], 'seen': []}
    jobs = {j['id']: j for j in data.get('jobs', [])}
    seen = set(data.get('seen', []))      # links already looked at, kept or not
    keys = {dedupe_key(j) for j in jobs.values()}
    new_ids = []

    for src in SOURCES:
        print(f'== {src["name"]}')
        links = []
        for page in src['lists']:
            soup, raw = get_any(page)
            if not soup:
                continue
            for href in re.findall(r'https?://[^\s<>"\]]+', raw):   # links inside RSS feeds
                href = href.split('?')[0].split('#')[0]
                if re.match(src['item'], href) and href not in links:
                    links.append(href)
            anchors = soup.find_all('a', href=True)
            print(f'  list page: {page} title={soup.title.string.strip()[:60] if soup.title and soup.title.string else "?"} links={len(anchors)}')
            if src['name'] == 'The Stage Jobs' and os.environ.get('DEBUG_STAGE'):
                hrefs = sorted({urljoin(page, a['href']) for a in anchors})
                print('  ALL LINKS:', hrefs)
                body = soup.get_text(' ', strip=True)
                i = body.find('Butlins')
                print('  TEXT AROUND LISTINGS:', body[max(0, i-600):i+400] if i >= 0 else body[:1500])
                print('  SCRIPTS:', [sc.get('src') for sc in soup.find_all('script') if sc.get('src')][:15])
            for a in anchors:
                href = urljoin(page, a['href']).split('#')[0]
                if re.match(src['item'], href) and href not in links:
                    links.append(href)
        for feed in src.get('rss', []):
            if not allowed(feed):
                print(f'  skip feed (robots.txt): {feed}')
                continue
            time.sleep(PAUSE)
            try:
                r = session.get(feed, timeout=30)
            except requests.RequestException as e:
                print(f'  feed error: {feed}: {e}')
                continue
            items = re.findall(r'<link>\s*(?:<!\[CDATA\[)?\s*(https?://[^<\]\s]+)', r.text)
            print(f'  feed {r.status_code} {r.headers.get("content-type", "")[:30]} items={len(items)}: {feed}')
            for href in items:
                href = href.split('?')[0]
                if re.match(src['item'], href) and href not in links:
                    links.append(href)
        print(f'  {len(links)} adverts listed')
        fresh = [u for u in links if u not in seen][:MAX_NEW_PER_SOURCE]
        for url in fresh:
            seen.add(url)
            ad = read_advert(url, src, today)
            if not ad:
                continue
            job, why = assess(ad, src, today)
            if not job:
                print(f'  - {ad["title"][:60]} ({why})')
                continue
            k = dedupe_key(job)
            if job['id'] in jobs or k in keys:
                continue
            jobs[job['id']] = job
            keys.add(k)
            new_ids.append(job['id'])
            print(f'  + {job["title"][:60]} [{job["region"]}, {job["age"]}, closes {job["closing"] or "n/a"}]')

    # drop closed jobs, old undated ones, and any stored entries that fail current filters
    keep = {}
    for j in jobs.values():
        cleaned = sweep_existing(j, today)
        if not cleaned:
            continue
        keep[cleaned['id']] = cleaned

    out = {
        'updated': dt.datetime.now(dt.timezone.utc).isoformat(timespec='minutes'),
        'jobs': sorted(keep.values(), key=lambda j: (j['found'], j['title']), reverse=True),
        'seen': sorted(seen)[-3000:],
    }
    json.dump(out, open(DATA, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
    new_local = [i for i in new_ids if i in keep and keep[i]['region'] == 'london-essex']
    json.dump({'new': new_ids, 'new_london_essex': new_local}, open(os.path.join(ROOT, 'data', 'new.json'), 'w', encoding='utf-8'))
    print(f'Done: {len(new_ids)} new, {len(new_local)} in London + Essex, {len(keep)} on the list')


if __name__ == '__main__':
    sys.exit(main())
