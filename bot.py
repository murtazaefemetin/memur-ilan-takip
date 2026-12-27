import os, json, requests, feedparser, hashlib
from datetime import datetime

NTFY_KONU = os.environ.get("NTFY_KONU", "").strip()
GORULEN_DOSYA = "gorulenler.json"
ILANLAR_DOSYA = "ilanlar.json"
DURUM_DOSYA = "durum.json"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.8"
}

# (Ad, URL, tip: rss veya web)
KAYNAKLAR = [
    ("Kariyer Kapisi", "https://kariyerkapisi.cbiko.gov.tr/", "web"),
    ("Kamu Ilanlari SBB", "https://kamuilan.sbb.gov.tr/", "web"),
    ("ISKUR Duyurular", "https://www.iskur.gov.tr/is-arayan/isarayan-duyurulari/", "web"),
    ("CSB Yerel Yonetimler", "https://yerelyonetimler.csb.gov.tr/duyurular", "web"),
    ("ilan.gov.tr", "https://www.ilan.gov.tr/", "web"),
    ("Kamu Personel Alimi", "https://www.kamupersonelialimi.com/feed/", "rss"),
    ("Isin Olsa", "https://www.isinolsa.com/rss/", "rss"),
]

YASAKLI = [
    "volkswagen", "otomobil", "araba", "araç", "model", "fiyat", "indirim",
    "kampanya", "test sürüşü", "ikinci el", "elektrikli araç", "şarj",
    "zam", "vergi", "maaş zammı", "emekli", "burç", "hava durumu", "maç", "film"
]

ILAN_KELIMELERI = [
    "alım", "alimi", "alımı", "personel", "memur", "sözleşmeli", "tekniker",
    "teknisyen", "kadro", "başvuru", "ilan", "kamu", "bakanlığı", "belediye",
    "üniversite", "işkur", "kpss", "atama", "yerleştirme", "mühendis", "işçi"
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

def icerik_al(url):
    # Önce doğrudan dene
    try:
        r = requests.get(url, headers=HEADERS, timeout=15)
        if r.status_code == 200 and len(r.text) > 200:
            return r.text, 200
    except Exception:
        pass
    # Engel (403/406) varsa r.jina.ai köprüsüyle dene
    try:
        jina = "https://r.jina.ai/" + url
        r2 = requests.get(jina, headers=HEADERS, timeout=25)
        if r2.status_code == 200 and len(r2.text) > 100:
            return r2.text, 200
        return "", r2.status_code
    except Exception as e:
        return "", str(e)

def birim_bul(metin):
    m = metin.lower()
    if "işkur" in m or "iskur" in m or "4/c" in m or "sürekli işçi" in m:
        return "İŞKUR / Kamu İşçi Alımları"
    if "belediye" in m or "yerel yönetim" in m or "il özel idaresi" in m:
        return "Belediyeler ve Yerel Yönetimler"
    if "üniversite" in m or "rektörlük" in m or "akademik" in m:
        return "Üniversiteler"
    if "msb" in m or "jandarma" in m or "sahil güvenlik" in m or "emniyet" in m or "askeri" in m:
        return "Askeri ve Güvenlik"
    if "sağlık" in m or "hastane" in m or "hemşire" in m:
        return "Sağlık Kuruluşları"
    if "kit" in m or "tcdd" in m or "botaş" in m or "tubitak" in m:
        return "KİT ve Bağlı Ortaklıklar"
    return "Bakanlık ve Kamu Kurumları"

def uygun_mu(metin):
    m = metin.lower()
    if any(y in m for y in YASAKLI):
        return False
    if not any(k in m for k in ILAN_KELIMELERI):
        return False
    return any(p in m for p in ["elektrik", "tekniker", "teknisyen", "memur", "personel", "kamu", "belediye", "üniversite", "bakanlığı"])

def main():
    gorulen = set(yukle(GORULEN_DOSYA, []))
    ilanlar = yukle(ILANLAR_DOSYA, [])
    durumlar = []
    yeni = 0

    for ad, url, tip in KAYNAKLAR:
        metin, kod = icerik_al(url)
        if kod != 200 or not metin:
            durumlar.append({"ad": ad, "durum": "hata", "kod": kod, "sonTarama": datetime.now().isoformat()})
            continue

        durumlar.append({"ad": ad, "durum": "ok", "kod": 200, "sonTarama": datetime.now().isoformat()})
        adaylar = []

        if tip == "rss":
            feed = feedparser.parse(metin)
            for g in feed.entries[:40]:
                adaylar.append((g.get("title", ""), g.get("link", ""), g.get("summary", "")))
        else:
            for satir in metin.splitlines():
                s = satir.strip(" -*•\t#")
                if 25 <= len(s) <= 220 and uygun_mu(s):
                    adaylar.append((s[:120], url, s))

        for baslik, link, ozet in adaylar[:15]:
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
                "ozet": ozet[:300],
                "tarih": datetime.now().isoformat()
            }
            ilanlar.insert(0, ilan)
            ntfy_gonder(f"Yeni Ilan: {ad}", f"{baslik}\n{link}")

    kaydet(GORULEN_DOSYA, list(gorulen))
    kaydet(ILANLAR_DOSYA, ilanlar[:200])
    kaydet(DURUM_DOSYA, durumlar)
    ntfy_gonder("KamuEsle Robot", f"Tarama tamamlandi. Yeni uygun ilan: {yeni}. Sistem aktif.")

if __name__ == "__main__":
    main()
