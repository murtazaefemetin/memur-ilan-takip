import os, json, requests, hashlib, re, html
from datetime import datetime, timedelta
from urllib.parse import quote, urlparse

NTFY_KONU = os.environ.get("NTFY_KONU", "").strip()
GORULEN_DOSYA = "gorulenler.json"
ILANLAR_DOSYA = "ilanlar.json"
DURUM_DOSYA = "durum.json"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept-Language": "tr-TR,tr;q=0.9"
}

def rg_url(offset=0):
    d = datetime.now() - timedelta(days=offset)
    return f"https://www.resmigazete.gov.tr/eskiler/{d.year}/{d.month}/{d.year}{d.month:02d}{d.day:02d}.htm"

KAYNAKLAR = [
    ("ilan.gov.tr", "https://www.ilan.gov.tr/ilan/kategori/2/resmi-ilanlar", "ilan.gov.tr", True),
    ("Resmi Gazete (Bugun)", rg_url(0), "resmigazete.gov.tr", False),
    ("Resmi Gazete (Dun)", rg_url(1), "resmigazete.gov.tr", False),
    ("ISKUR Duyurular", "https://www.iskur.gov.tr/is-arayan/isarayan-duyurulari/", "iskur.gov.tr", True),
    ("MSB Personel Temin", "https://personeltemin.msb.gov.tr/", "msb.gov.tr", True),
    ("Sahil Guvenlik", "https://www.sg.gov.tr/", "sg.gov.tr", False),
    ("Kariyer Kapisi", "https://kariyerkapisi.cbiko.gov.tr/", "kariyerkapisi.cbiko.gov.tr", False),
    ("Kamu Ilanlari SBB", "https://kamuilan.sbb.gov.tr/", "kamuilan.sbb.gov.tr", False),
    ("CSB Yerel Yonetimler", "https://yerelyonetimler.csb.gov.tr/duyurular", "yerelyonetimler.csb.gov.tr", False),
    ("Jandarma Personel Temin", "https://personeltemin.jandarma.gov.tr/", "jandarma.gov.tr", False),
]

YASAKLI = [
    "gazetesi", "gazete", "millet", "kalem", "haber", "manşet", "son dakika",
    "volkswagen", "otomobil", "araba", "ikinci el", "elektrikli araç", "test sürüşü",
    "burç", "hava durumu", "maç", "film", "dizi", "bordro", "maaş", "ek gösterge",
    "teklif", "meclis", "tayin hakkı", "emekli", "zam", "vergi",
    "indirim", "kampanya", "fiyat", "model", "şarj",
    "sınav soruları", "soru kitapçığı", "cevap anahtarı",
    "sonuçları", "bildirim formu", "toplu personel bildirim", "atama listesi"
]

ILAN_KELIMELERI = [
    "alım", "alimi", "alımı", "alacak", "alınacak", "alınacaktır",
    "personel", "memur", "sözleşmeli", "tekniker", "teknisyen",
    "kadro", "kontenjan", "başvuru", "ilan", "kamu", "bakanlığı",
    "belediye", "üniversite", "işkur", "kpss", "atama",
    "yerleştirme", "mühendis", "işçi", "duyuru", "temini", "istihdam", "kılavuz"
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

def icerik_al(url, js_once=False):
    def jina(u):
        try:
            r = requests.get("https://r.jina.ai/" + u, headers=HEADERS, timeout=25)
            if r.status_code == 200 and len(r.text) > 200:
                return r.text, 200
        except Exception:
            pass
        return "", 403

    if js_once:
        txt, kod = jina(url)
        if kod == 200:
            return txt, 200

    try:
        r = requests.get(url, headers=HEADERS, timeout=15)
        if r.status_code == 200 and len(r.text) > 300:
            return r.text, 200
    except Exception:
        pass

    txt, kod = jina(url)
    if kod == 200:
        return txt, 200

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
    eylem = any(e in m for e in ["alım", "alacak", "alınacak", "alınacaktır", "başvuru", "kontenjan", "kadro", "temini", "istihdam", "kılavuz"])
    if not eylem:
        return False
    return resmi_linki_mi(link)

def linkleri_cikar(icerik, base_url):
    sonuc = []
    # Markdown linkleri (r.jina.ai çıktısı)
    for m in re.finditer(r"\[([^\]]{5,200})\]\((https?://[^\s\)]+)\)", icerik):
        baslik = temiz_metin(m.group(1))
        href = m.group(2).strip()
        if resmi_linki_mi(href):
            sonuc.append((baslik, href))
    # HTML linkleri
    for m in re.finditer(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', icerik, re.I | re.S):
        href = m.group(1).strip()
        baslik = temiz_metin(m.group(2))
        if href.startswith("/"):
            href = base_url.rstrip("/") + href
        elif not href.startswith("http"):
            continue
        if resmi_linki_mi(href):
            sonuc.append((baslik, href))
    return sonuc

def main():
    mevcut = yukle(ILANLAR_DOSYA, [])
    ilanlar, gorulen_link = [], set()
    for i in mevcut:
        l = i.get("link", "")
        if resmi_linki_mi(l) and uygun_mu(i.get("baslik", ""), l) and l not in gorulen_link:
            ilanlar.append(i)
            gorulen_link.add(l)

    durumlar, yeni = [], 0

    for ad, url, alan_adi, js_once in KAYNAKLAR:
        try:
            icerik, kod = icerik_al(url, js_once)
            if kod != 200 or not icerik:
                durumlar.append({"ad": ad, "durum": "hata", "kod": kod, "sonTarama": datetime.now().isoformat()})
                continue

            durumlar.append({"ad": ad, "durum": "ok", "kod": 200, "sonTarama": datetime.now().isoformat()})
            bulunan = 0
            adaylar = linkleri_cikar(icerik, url)

            # Resmî Gazete günlük sayfasındaki alt ilan sayfalarını da tara
            if "resmigazete.gov.tr" in alan_adi:
                alt_linkler = [h for b, h in adaylar if "eskiler" in h and (h.endswith(".htm") or h.endswith(".pdf"))][:6]
                for alt in alt_linkler:
                    alt_icerik, alt_kod = icerik_al(alt, False)
                    if alt_kod == 200 and alt_icerik:
                        adaylar.extend(linkleri_cikar(alt_icerik, alt))

            for baslik, href in adaylar:
                if href in gorulen_link:
                    continue
                # PDF veya kısa başlıklı resmi ilan linklerini kabul et
                if len(baslik) < 18:
                    if href.lower().endswith(".pdf") or "ilan" in href.lower():
                        baslik = f"{ad} Resmi Ilan Belgesi"
                    else:
                        continue
                if not uygun_mu(baslik, href):
                    continue

                gorulen_link.add(href)
                yeni += 1
                bulunan += 1
                ilan_id = hashlib.md5(href.encode("utf-8")).hexdigest()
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

    kaydet(GORULEN_DOSYA, list(gorulen_link))
    kaydet(ILANLAR_DOSYA, ilanlar[:120])
    kaydet(DURUM_DOSYA, durumlar)

    if yeni > 0:
        ntfy_gonder("KamuEsle Robot", f"Resmi ilan taramasi bitti. Yeni uygun ilan: {yeni}.")

if __name__ == "__main__":
    main()
