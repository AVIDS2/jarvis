"""Read-only user-configured connectors. Do not accept feed hosts from agent tools."""
import email.policy
import email.parser
import hashlib
import imaplib
import ipaddress
import json
import os
import re
import socket
import ssl
import urllib.parse as url
import urllib.request as http
from xml.etree import ElementTree
from life import clean

class FixedHost(http.HTTPRedirectHandler):
    def redirect_request(self,*args):return None

# Only explicit, built-in public origins may use local proxy benchmark aliases.
# A user-supplied RSS endpoint must still resolve to public addresses.
FIXED={'api.github.com','github.com','api.open-meteo.com','export.arxiv.org','www.nature.com','rss.arxiv.org','www.python.org','hnrss.org','feeds.bbci.co.uk','feeds.feedburner.com','www.science.org'}
ALIASES=(ipaddress.ip_network('198.18.0.0/15'),ipaddress.ip_network('2001:2::/48'))
def public_host(name):
    if not name:raise ValueError()
    for i in socket.getaddrinfo(name,443):
        address=ipaddress.ip_address(i[4][0])
        if address.is_global:continue
        if name in FIXED and any(address in net for net in ALIASES):continue
        raise ValueError()

def download(address):
    u=url.urlsplit(address)
    if u.scheme!='https' or u.port not in (None,443) or u.username or u.password:raise ValueError()
    public_host(u.hostname)
    req=http.Request(address,headers={'User-Agent':'JarvisPersonal/0.8 (+https://github.com/AVIDS2/jarvis)'})
    with http.build_opener(FixedHost()).open(req,timeout=8) as r:
        data=r.read(1500001)
        if len(data)>1500000:raise ValueError()
        return data

def titles(raw):
    if b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():raise ValueError()
    root=ElementTree.fromstring(raw)
    for item in root.iter():
        if item.tag.split('}')[-1] in ('entry','item'):
            title=next((n.text for n in item if n.tag.split('}')[-1]=='title'),None)
            link=next((n.get('href') or n.text for n in item if n.tag.split('}')[-1]=='link'),None)
            if title:yield title+(' '+link if link and link.startswith('https://') else '')

def read(source,value):
    if source=='mail':
        host=os.environ['JARVIS_IMAP_HOST']
        public_host(host)
        with imaplib.IMAP4_SSL(host,ssl_context=ssl.create_default_context(),timeout=8) as mail:
            mail.login(os.environ['JARVIS_IMAP_USER'],os.environ['JARVIS_IMAP_PASSWORD'])
            mail.select('INBOX',readonly=True)
            _,rows=mail.uid('search',None,'UNSEEN')
            for uid in rows[0].split()[-5:]:
                _,parts=mail.uid('fetch',uid,'(BODY.PEEK[HEADER.FIELDS (SUBJECT)])')
                header=email.parser.BytesHeaderParser(policy=email.policy.default).parsebytes(parts[0][1])
                if header.get('Subject'):yield str(header['Subject'])
    elif source=='github':
        if not re.fullmatch(r'[\w-]+/[\w.-]+',value):raise ValueError()
        try:rows=json.loads(download('https://api.github.com/repos/'+value+'/issues?state=open&per_page=5'))
        except OSError as ex:
            if getattr(ex,'code',None) not in (403,429):raise
            for entry in titles(download('https://github.com/'+value+'/releases.atom')):
                yield 'GitHub 限流 · 版本发布 '+entry
            return
        for r in rows:
            yield f"#{r['number']} {r['title']} {r['html_url']}"
    elif source=='weather':
        lat,lon=map(float,value.split(','))
        if not (-90<=lat<=90 and -180<=lon<=180):raise ValueError()
        current=json.loads(download('https://api.open-meteo.com/v1/forecast?'+url.urlencode(
            dict(latitude=lat,longitude=lon,current='temperature_2m,precipitation',timezone='Asia/Shanghai'))))['current']
        yield f"{current['time']} 气温 {current['temperature_2m']} °C，降水 {current['precipitation']} mm"
    elif source in ('rss','paper'):
        if source=='paper':value='https://export.arxiv.org/api/query?'+url.urlencode(dict(search_query='all:'+value,max_results=5,sortBy='submittedDate'))
        yield from titles(download(value))

def collect(options):
    events=[]
    errors=[]
    for source in ('mail','github','weather','rss','paper'):
        value=options.get(source)
        if not value:continue
        try:
            for n,text in enumerate(read(source,value)):
                if n>=4:break
                try:body=clean(text,300)
                except ValueError:continue
                events.append(dict(source=source,body=body,uid=hashlib.sha256((source+body).encode()).hexdigest()))
        except Exception:errors.append(source)
    return events,errors
