import os, json, requests, feedparser, hashlib, re, html
from datetime import datetime

NTFY_KONU = os.environ.get("NTFY_KONU", "").strip()
GORULEN_DOSYA = "gorulenler.json"
ILANLAR_DOSYA = "ilanlar.json"
DURUM_DOSYA = "durum.json"

HEADERS = {"User-Agent": "Mozilla/5.0"}

KAYNAKLAR = [
    ("Kariyer Kapisi / Memurlar", "https://news.google.com/rss/search?q=site:memurlar.net+(memur+al%C4%B1m%C4%B1+OR+personel+al%C4%B1m%C4%B1+OR+kamu+al%C4%B1m%C4%B1)&hl=tr&gl=TR&ceid=TR:tr"),
    ("Kamu Ilanlari SBB", "https://news.google.com/rss/search?q=(kamu+ilanlar%C4%B1+OR+kamuilan.sbb.gov.tr+OR+memur+al%C4%B1m%C4%B1)+KPSS&hl=tr&gl=TR&ceid=TR:tr"),
    ("ISKUR / Kamu Iscisi", "https://news.google.com/rss/search?q=(iskur+al%C4%B1m%C4%B1+OR+s%C3%BCrekli+i%C5%9F%C3%A7i+al%C4%B1m%C4%B1+OR+4%2FC+al%C4%B1m)&hl=tr&gl=TR&ceid=TR:tr"),
    ("Belediye ve Yerel Yonetim", "https://news.google.com/rss/search?q=(belediye+personel+al%C4%B1m%C4%B1+OR+zab%C4%B1ta+al%C4%B1m%C4%B1+OR+itfaiye+al%C4%B1m%C4%B1)&hl=tr&gl=TR&ceid=TR:tr"),
    ("Universite Alimlari", "https://news.google.com/rss/search?q=(%C3%BCniversite+personel+al%C4%B1m%C4%B1+OR+rekt%C3%B6rl%C3%BCk+personel+al%C4%B1m%C4%B1)&hl=tr&gl=TR&ceid=TR:tr"),
    ("Elektrik Tekniker Alimi", "https://news.google.com/rss/search?q=(%22elektrik+teknikeri%22+OR+%22elektrik+teknisyeni%22+OR+elektrik+al%C4%B1m%C4%B1)+personel&hl=tr&gl=TR&ceid=TR:tr"),
]

YASAKLI = [
    "volkswagen", "otomobil", "araba", "ikinci el", "elektrikli araç", "test sürüşü",
    "burç", "hava durumu", "maç", "film", "dizi", "bordro", "maaş", "ek gösterge",
    "teklif", "meclis", "tayin hakkı", "var mı", "emekli", "zam", "vergi",
    "indirim", "kampanya", "fiyat", "model", "şarj", "haberleri", "son dakika"
]

ILAN_KELIMELERI = [
    "alım", "alimi", "alımı", "alacak", "alınacak", "personel", "memur",
    "sözleşmeli", "tekniker", "teknisyen", "kadro", "kontenjan", "başvuru",
    "ilan", "kamu", "bakanlığı", "belediye", "üniversite", "işkur", "kpss",
    "atama", "yerleştirme", "mühendis", "işçi"
]

def yukle(dosya, varsayilan):
    if os.path.exists(dosya):
        try:
            with open(dosya, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return varsayilan
    return varsayilan

def kaydet(dosya, veri):
    with open(dosya, "w", encoding="utf-8") as f:
        json.dump(veri, f, ensure_ascii=False, indent=2)

def ntfy_gonder(baslik, mesaj):
    if not NTFY_KONU:
        return
    try:
        requests.post(f"https://ntfy.sh/{NTFY_KONU}", data=(baslik + "\n\n" + mesaj).encode("utf-8"), timeout=10)
    except Exception as e:
        print("ntfy hata:", e)

def temiz_metin(s):
    if not s:
        return ""
    s = html.unescape(s)              # &lt;a href...&gt; -> <a href...>
    s = re.sub(r"<[^>]+>", " ", s)    # HTML etiketlerini sil
    s = re.sub(r"\s+", " ", s).strip()
    return s

def temiz_baslik(b):
    b = temiz_metin(b)
    for ayrac in [" - ", " – ", " — "]:
        if ayrac in b:
            parca = b.rsplit(ayrac, 1)
            if len(parca[1]) <= 25:
                b = parca[0]
    return b.lstrip("#").strip()

def birim_bul(metin):
    m = metin.lower()
    if "işkur" in m or "iskur" in m or "4/c" in m or "sürekli işçi" in m:
        return "İŞKUR / Kamu İşçi Alımları"
    if "belediye" in m or "zabıta" in m or "itfaiye" in m or "yerel yönetim" in m:
        return "Belediyeler ve Yerel Yönetimler"
    if "üniversite" in m or "rektörlük" in m or "akademik" in m:
        return "Üniversiteler"
    if "msb" in m or "jandarma" in m or "sahil güvenlik" in m or "emniyet" in m or "askeri" in m or "subay" in m or "astsubay" in m:
        return "Askeri ve Güvenlik"
    if "sağlık" in m or "hastane" in m or "hemşire" in m or "tabip" in m:
        return "Sağlık Kuruluşları"
    if "kit" in m or "tcdd" in m or "botaş" in m or "tubitak" in m or "eüaş" in m or "ttk" in m or "dhmı" in m:
        return "KİT ve Bağlı Ortaklıklar"
    return "Bakanlık ve Kamu Kurumları"

def uygun_mu(metin):
    m = metin.lower()
    if any(y in m for y in YASAKLI):
        return False
    if not any(k in m for k in ILAN_KELIMELERI):
        return False
    eylem = any(e in m for e in ["alım", "alacak", "alınacak", "başvuru", "kontenjan", "ilanı", "atama", "yerleştirme"])
    if not eylem:
        return False
    return any(p in m for p in ["elektrik", "tekniker", "teknisyen", "memur", "personel", "kamu", "belediye", "üniversite", "bakanlığı", "işkur", "kpss", "işçi", "mühendis"])

def main():
    gorulen = set(yukle(GORULEN_DOSYA, []))
    mevcut = yukle(ILANLAR_DOSYA, [])
    ilanlar = []
    for i in mevcut:
        b = temiz_baslik(i.get("baslik", ""))
        o = temiz_metin(i.get("ozet", ""))
        if uygun_mu(b + " " + o):
            i["baslik"] = b
            i["ozet"] = o[:250]
            ilanlar.append(i)

    durumlar = []
    yeni = 0

    for ad, url in KAYNAKLAR:
        try:
            r = requests.get(url, headers=HEADERS, timeout=15)
            if r.status_code != 200:
                durumlar.append({"ad": ad, "durum": "hata", "kod": r.status_code, "sonTarama": datetime.now().isoformat()})
                continue
            feed = feedparser.parse(r.content)
            durumlar.append({"ad": ad, "durum": "ok", "kod": 200, "sonTarama": datetime.now().isoformat()})
            for g in feed.entries[:25]:
                baslik = temiz_baslik(g.get("title", ""))
                link = g.get("link", "")
                ozet = temiz_metin(g.get("summary", ""))
                birlesik = baslik + " " + ozet
                if not uygun_mu(birlesik):
                    continue
                ilan_id = hashlib.md5((baslik + link).encode("utf-8")).hexdigest()
                if ilan_id in gorulen:
                    continue
                gorulen.add(ilan_id)
                yeni += 1
                ilan = {
                    "id": ilan_id,
                    "baslik": baslik,
                    "kurum": ad,
                    "birim": birim_bul(birlesik),
                    "kaynak": ad,
                    "link": link,
                    "ozet": ozet[:250],
                    "tarih": datetime.now().isoformat()
                }
                ilanlar.insert(0, ilan)
                ntfy_gonder(f"Yeni Ilan: {ad}", f"{baslik}\n{link}")
        except Exception as e:
            durumlar.append({"ad": ad, "durum": "hata", "kod": str(e), "sonTarama": datetime.now().isoformat()})

    kaydet(GORULEN_DOSYA, list(gorulen))
    kaydet(ILANLAR_DOSYA, ilanlar[:120])
    kaydet(DURUM_DOSYA, durumlar)
    ntfy_gonder("KamuEsle Robot", f"Tarama tamamlandi. Yeni uygun ilan: {yeni}. Sistem aktif.")

if __name__ == "__main__":
    main()
