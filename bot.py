import os, json, requests, hashlib, re, html
from datetime import datetime, timedelta
from bs4 import BeautifulSoup
from urllib.parse import quote, urlparse

NTFY_KONU = os.environ.get("NTFY_KONU", "").strip()
GORULEN_DOSYA = "gorulenler.json"
ILANLAR_DOSYA = "ilanlar.json"
DURUM_DOSYA = "durum.json"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept-Language": "tr-TR,tr;q=0.9"
}

def resmi_gazete_url(offset=0):
    d = datetime.now() - timedelta(days=offset)
    return f"https://www.resmigazete.gov.tr/eskiler/{d.year}/{d.month}/{d.year}{d.month:02d}{d.day:02d}.htm"

# Sadece RESMI ilan portallari ve kurum sayfalari
KAYNAKLAR = [
    ("ilan.gov.tr", "https://www.ilan.gov.tr/ilan/kategori/2/resmi-ilanlar", "ilan.gov.tr"),
    ("Resmi Gazete (Bugun)", resmi_gazete_url(0), "resmigazete.gov.tr"),
    ("Resmi Gazete (Dun)", resmi_gazete_url(1), "resmigazete.gov.tr"),
    ("Kariyer Kapisi", "https://kariyerkapisi.cbiko.gov.tr/", "kariyerkapisi.cbiko.gov.tr"),
    ("Kamu Ilanlari SBB", "https://kamuilan.sbb.gov.tr/", "kamuilan.sbb.gov.tr"),
    ("ISKUR", "https://esube.iskur.gov.tr/", "iskur.gov.tr"),
    ("CSB Yerel Yonetimler", "https://yerelyonetimler.csb.gov.tr/duyurular", "yerelyonetimler.csb.gov.tr"),
    ("MSB Personel Temin", "https://personeltemin.msb.gov.tr/", "msb.gov.tr"),
    ("Jandarma Personel Temin", "https://personeltemin.jandarma.gov.tr/", "jandarma.gov.tr"),
    ("Sahil Guvenlik", "https://www.sg.gov.tr/", "sg.gov.tr"),
]

# Haber/gazete/alakasiz ve ilan olmayan resmi belgeler
YASAKLI = [
    "gazetesi", "gazete", "millet", "kalem", "haber", "manşet", "son dakika",
    "volkswagen", "otomobil", "araba", "ikinci el", "elektrikli araç", "test sürüşü",
    "burç", "hava durumu", "maç", "film", "dizi", "bordro", "maaş", "ek gösterge",
    "teklif", "meclis", "tayin hakkı", "var mı", "emekli", "zam", "vergi",
    "indirim", "kampanya", "fiyat", "model", "şarj",
    "sınav soruları", "soruları", "soru kitapçığı", "cevap anahtarı",
    "sonuç", "sonuçları", "form", "formu", "bildirim formu", "toplu personel bildirim",
    "atama listesi", "yerleştirme sonuçları"
]

ILAN_KELIMELERI = [
    "alım", "alimi", "alımı", "alacak", "alınacak", "alınacaktır",
    "personel", "memur", "sözleşmeli", "tekniker", "teknisyen",
    "kadro", "kontenjan", "başvuru", "ilan", "kamu", "bakanlığı",
    "belediye", "üniversite", "işkur", "kpss", "atama",
    "yerleştirme", "mühendis", "işçi", "duyuru", "temini", "istihdam"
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
    s = html.unescape(s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s

def resmi_linki_mi(link):
    if not link:
        return False
    l = link.lower()
    if any(x in l for x in ["news.google", "gazete", "haber", "millet", "kalem", "sözcü", "hürriyet", "mynet"]):
        return False
    return (".gov.tr" in l) or (".edu.tr" in l) or ("kariyerkapisi" in l) or ("iskur" in l)

def translate_url(u):
    p = urlparse(u)
    host = p.netloc.replace(".", "-") + ".translate.goog"
    q = ("&" + p.query) if p.query else ""
    return f"https://{host}{p.path or '/'}?_x_tr_sl=tr&_x_tr_tl=en&_x_tr_hl=tr{q}"

def icerik_al(url):
    # 1) Dogrudan
    try:
        r = requests.get(url, headers=HEADERS, timeout=15)
        if r.status_code == 200 and len(r.text) > 300:
            return r.text, 200
    except Exception:
        pass
    # 2) Ucretsiz kopruler (CORS / vekil)
    koprular = [
        "https://api.allorigins.win/raw?url=" + quote(url, safe=""),
        "https://corsproxy.io/?" + quote(url, safe=""),
        translate_url(url),
        "https://r.jina.ai/" + url,
    ]
    for k in koprular:
        try:
            r2 = requests.get(k, headers=HEADERS, timeout=25)
            if r2.status_code == 200 and len(r2.text) > 300:
                return r2.text, 200
        except Exception:
            continue
    return "", 403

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

def uygun_mu(baslik, link):
    m = (baslik or "").lower()
    if any(y in m for y in YASAKLI):
        return False
    if not any(k in m for k in ILAN_KELIMELERI):
        return False
    # En az bir alim/basvuru eylemi olmali
    eylem = any(e in m for e in ["alım", "alacak", "alınacak", "alınacaktır", "başvuru", "kontenjan", "kadro", "temini", "istihdam"])
    if not eylem:
        return False
    if not resmi_linki_mi(link):
        return False
    return True

def main():
    mevcut = yukle(ILANLAR_DOSYA, [])
    # Eski haber ve ilan olmayan kayitlari temizle
    ilanlar = []
    gorulen = set()
    for i in mevcut:
        b = i.get("baslik", "")
        l = i.get("link", "")
        if resmi_linki_mi(l) and uygun_mu(b, l):
            ilanlar.append(i)
            gorulen.add(i["id"])

    durumlar = []
    yeni = 0

    for ad, url, alan_adi in KAYNAKLAR:
        try:
            icerik, kod = icerik_al(url)
            if kod != 200 or not icerik:
                durumlar.append({"ad": ad, "durum": "hata", "kod": kod, "sonTarama": datetime.now().isoformat()})
                continue

            soup = BeautifulSoup(icerik, "html.parser")
            durumlar.append({"ad": ad, "durum": "ok", "kod": 200, "sonTarama": datetime.now().isoformat()})
            bulunan = 0

            for a in soup.find_all("a", href=True):
                baslik = temiz_metin(a.get_text(" "))
                href = a["href"].strip()
                if len(baslik) < 18:
                    continue
                if href.startswith("/"):
                    href = url.rstrip("/") + href
                elif not href.startswith("http"):
                    continue
                if not resmi_linki_mi(href):
                    continue
                if not uygun_mu(baslik, href):
                    continue

                ilan_id = hashlib.md5((baslik + href).encode("utf-8")).hexdigest()
                if ilan_id in gorulen:
                    continue
                gorulen.add(ilan_id)
                yeni += 1
                bulunan += 1

                pdf = href if href.lower().endswith(".pdf") else ""
                ilan = {
                    "id": ilan_id,
                    "baslik": baslik[:160],
                    "kurum": ad,
                    "birim": birim_bul(baslik),
                    "kaynak": alan_adi,
                    "link": href,
                    "basvuruUrl": href,
                    "pdfUrl": pdf,
                    "ozet": f"{ad} resmi ilan sayfası. Şartlar ve belge için ilan linkini açın.",
                    "tarih": datetime.now().isoformat()
                }
                ilanlar.insert(0, ilan)
                ntfy_gonder(f"Resmi Ilan: {ad}", f"{baslik[:120]}\n{href}")

            print(f"{ad}: {bulunan} uygun resmi ilan")

        except Exception as e:
            durumlar.append({"ad": ad, "durum": "hata", "kod": str(e), "sonTarama": datetime.now().isoformat()})

    kaydet(GORULEN_DOSYA, list(gorulen))
    kaydet(ILANLAR_DOSYA, ilanlar[:120])
    kaydet(DURUM_DOSYA, durumlar)

    # Sadece yeni ilan varsa bildirim gonder (gereksiz bildirim yok)
    if yeni > 0:
        ntfy_gonder("KamuEsle Robot", f"Resmi ilan taramasi bitti. Yeni uygun ilan: {yeni}.")

if __name__ == "__main__":
    main()
